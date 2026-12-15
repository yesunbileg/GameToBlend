use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{collections::HashSet, fs::File, io::Read, path::Path};

#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AssetKey {
    game_id: String,
    build_id: String,
    source_sha256: String,
    serialized_file: String,
    path_id: i64,
}

impl AssetKey {
    pub fn new(game: &str, build: &str, sha: &str, file: &str, id: i64) -> Result<Self> {
        ensure!(
            !game.is_empty() && !build.is_empty() && !file.is_empty(),
            "empty identity"
        );
        ensure!(valid_sha(sha), "invalid SHA-256");
        Ok(Self {
            game_id: game.into(),
            build_id: build.into(),
            source_sha256: sha.into(),
            serialized_file: file.into(),
            path_id: id,
        })
    }
    pub fn game(&self) -> &str {
        &self.game_id
    }
    pub fn build(&self) -> &str {
        &self.build_id
    }
    pub fn sha(&self) -> &str {
        &self.source_sha256
    }
    pub fn file(&self) -> &str {
        &self.serialized_file
    }
    pub fn id(&self) -> i64 {
        self.path_id
    }
    pub fn validate(&self) -> Result<()> {
        Self::new(
            self.game(),
            self.build(),
            self.sha(),
            self.file(),
            self.id(),
        )
        .map(|_| ())
    }
}
pub fn valid_sha(s: &str) -> bool {
    s.len() == 64
        && s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
pub fn sha256_bytes(data: &[u8]) -> String {
    format!("{:x}", Sha256::digest(data))
}
pub fn sha256_file(path: &Path) -> Result<String> {
    let mut file = File::open(path).with_context(|| format!("open {}", path.display()))?;
    let mut h = Sha256::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(format!("{:x}", h.finalize()))
}
#[derive(Debug, Serialize)]
pub struct Media {
    pub id: u32,
    pub offset: usize,
    pub length: usize,
}
#[derive(Debug, Serialize)]
pub struct Bank {
    pub version: u32,
    pub media: Vec<Media>,
}
fn u32_at(data: &[u8], p: usize) -> Result<u32> {
    Ok(u32::from_le_bytes(
        data.get(p..p.checked_add(4).context("offset overflow")?)
            .context("truncated integer")?
            .try_into()?,
    ))
}
pub fn inspect_bank(data: &[u8]) -> Result<Bank> {
    ensure!(data.starts_with(b"BKHD"), "missing BKHD");
    let mut p = 0usize;
    let mut tags = HashSet::new();
    let (mut version, mut didx, mut media_data) = (None, None, None);
    while p < data.len() {
        let header = data
            .get(p..p.checked_add(8).context("header overflow")?)
            .context("truncated chunk header")?;
        let tag: [u8; 4] = header[..4].try_into()?;
        ensure!(tags.insert(tag), "duplicate chunk");
        let n = u32::from_le_bytes(header[4..].try_into()?) as usize;
        let start = p + 8;
        let end = start.checked_add(n).context("chunk overflow")?;
        ensure!(end <= data.len(), "truncated chunk");
        match &tag {
            b"BKHD" => {
                ensure!(n >= 4, "short BKHD");
                version = Some(u32_at(data, start)?);
            }
            b"DIDX" => didx = Some((start, end)),
            b"DATA" => media_data = Some((start, end)),
            _ => {}
        }
        p = end;
    }
    let version = version.context("missing version")?;
    let mut media = Vec::new();
    match (didx, media_data) {
        (None, None) => {}
        (Some((start, end)), Some((base, limit))) => {
            ensure!((end - start) % 12 == 0, "invalid DIDX length");
            let mut ids = HashSet::new();
            for i in (start..end).step_by(12) {
                let id = u32_at(data, i)?;
                let relative = u32_at(data, i + 4)? as usize;
                let length = u32_at(data, i + 8)? as usize;
                ensure!(ids.insert(id), "duplicate media id");
                let offset = base
                    .checked_add(relative)
                    .context("media offset overflow")?;
                ensure!(
                    length > 0 && offset.checked_add(length).context("media overflow")? <= limit,
                    "invalid media range"
                );
                media.push(Media { id, offset, length });
            }
            let mut ranges: Vec<_> = media
                .iter()
                .map(|m| (m.offset, m.offset + m.length))
                .collect();
            ranges.sort_unstable();
            ensure!(
                ranges.windows(2).all(|w| w[0].1 <= w[1].0),
                "overlapping media ranges"
            );
        }
        _ => anyhow::bail!("DIDX/DATA mismatch"),
    }
    Ok(Bank { version, media })
}

#[derive(Debug, Serialize)]
pub struct AudioVerification {
    pub banks: usize,
    pub media: usize,
    pub files_verified: usize,
}
fn verified_path(root: &Path, rel: &str) -> Result<std::path::PathBuf> {
    use std::path::Component;
    let mut path = root.to_path_buf();
    ensure!(
        !rel.is_empty() && !rel.contains('\\') && !rel.contains(':'),
        "invalid relative path"
    );
    for component in Path::new(rel).components() {
        match component {
            Component::Normal(name) => path.push(name),
            _ => anyhow::bail!("unsafe relative path"),
        }
        ensure!(
            !path.symlink_metadata()?.file_type().is_symlink(),
            "symlink rejected"
        );
    }
    ensure!(path.is_file(), "not a regular file");
    Ok(path)
}
pub fn verify_audio_manifest(
    root: &Path,
    manifest: &serde_json::Value,
) -> Result<AudioVerification> {
    use std::collections::HashMap;
    let mut banks = HashMap::new();
    let mut expected = HashMap::new();
    let mut paths = HashSet::new();
    for row in manifest["banks"].as_array().context("missing banks")? {
        let file = row["file"].as_str().context("bank file")?;
        let hash = row["sha256"].as_str().context("bank hash")?;
        ensure!(paths.insert(file), "duplicate bank path");
        let data = std::fs::read(verified_path(root, file)?)?;
        ensure!(sha256_bytes(&data) == hash, "bank hash mismatch");
        let report = inspect_bank(&data)?;
        ensure!(
            report.media.len() as u64 == row["media_count"].as_u64().context("bank count")?,
            "bank count mismatch"
        );
        for m in report.media {
            ensure!(
                expected
                    .insert((hash, m.id), (m.offset, m.length))
                    .is_none(),
                "duplicate bank media identity"
            );
        }
        ensure!(banks.insert(hash, data).is_none(), "duplicate bank hash");
    }
    let mut count = 0;
    for row in manifest["media"].as_array().context("missing media")? {
        let hash = row["bank_sha256"].as_str().context("media bank hash")?;
        let id = u32::try_from(row["id"].as_u64().context("media id")?)?;
        let (offset, length) = expected
            .remove(&(hash, id))
            .context("unknown or duplicate media identity")?;
        ensure!(
            row["offset"].as_u64() == Some(offset as u64)
                && row["length"].as_u64() == Some(length as u64),
            "media range mismatch"
        );
        let path = row["file"].as_str().context("media file")?;
        ensure!(paths.insert(path), "duplicate media path");
        let data = std::fs::read(verified_path(root, path)?)?;
        let bank = banks.get(hash).context("missing bank")?;
        ensure!(
            data == bank[offset..offset + length],
            "media bytes differ from original bank"
        );
        ensure!(
            Some(sha256_bytes(&data).as_str()) == row["sha256"].as_str(),
            "media hash mismatch"
        );
        count += 1;
    }
    ensure!(expected.is_empty(), "missing media rows");
    Ok(AudioVerification {
        banks: banks.len(),
        media: count,
        files_verified: banks.len() + count,
    })
}
