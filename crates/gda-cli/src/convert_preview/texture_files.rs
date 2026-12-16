//! Native preview policy and the gdatb.texture.v1 exchange descriptor.
//! DDS is an archive, not an auto-selected Blender format until its material,
//! pixel and timing gates all pass for an exact Blender build and color space.
use super::*;
use crate::backend::{asset_id, GAME};
use gda_core::{sha256_bytes, AssetKey};
use gda_unity::{exr, texture::Texture};
use std::borrow::Cow;

pub(super) fn path_id(row: &Value) -> Result<i64> {
    let id = match &row["path_id"] {
        Value::String(s) => {
            let id = s.parse::<i64>()?;
            ensure!(s == &id.to_string(), "noncanonical path ID");
            id
        }
        n => n.as_i64().context("expected signed path ID")?,
    };
    ensure!(id != 0, "null path ID");
    Ok(id)
}

impl Resources {
    pub(super) fn key(&self, row: &Value) -> Result<AssetKey> {
        let source = field(row, "source")?;
        let member = field(row, "container")?;
        let sha = field(row, "source_sha256")?;
        ensure!(
            self.sources.get(source).is_some_and(|s| s == sha),
            "wrong texture source"
        );
        let folder = self
            .serialized
            .get(&(source.into(), member.into()))
            .context("unknown texture member")?;
        let path = field(
            row,
            if row.get("raw_file").is_some() {
                "raw_file"
            } else {
                "file"
            },
        )?;
        let id = path_id(row)?;
        ensure!(
            Path::new(path) == folder.join("texture").join(format!("{id}.bin")),
            "wrong texture folder or path ID"
        );
        AssetKey::new(GAME, &self.build, sha, member, id)
    }

    pub(super) fn payload<'a>(&mut self, row: &Value, t: &Texture<'a>) -> Result<Cow<'a, [u8]>> {
        ensure!(t.width > 0 && t.height > 0, "empty texture");
        ensure!(
            t.dimension == 2 && t.image_count == 1,
            "unsupported texture dimension or array"
        );
        ensure!(
            matches!(t.color_space, 0 | 1),
            "unknown texture color space"
        );
        let payload = if t.stream_size > 0 {
            Cow::Owned(self.get(
                field(row, "source")?,
                field(row, "container")?,
                t.stream_path,
                t.stream_offset,
                t.stream_size,
            )?)
        } else {
            ensure!(
                t.stream_path.is_empty() && t.stream_offset == 0,
                "invalid inline texture"
            );
            Cow::Borrowed(t.inline)
        };
        ensure!(
            t.complete_image_size as usize == payload.len(),
            "completeImageSize mismatch"
        );
        Ok(payload)
    }
}

pub(crate) fn descriptor(
    key: &AssetKey,
    t: &Texture<'_>,
    data: &[u8],
    encoding: &str,
    bytes: &[u8],
) -> Value {
    let id = asset_id(key, None);
    let file = format!("{id}.{}", encoding.to_ascii_lowercase());
    // Output PNGs are always RGBA. These are the *source* channels: in
    // particular, expanded Alpha8 RGB is not authored color information.
    let channels = match t.format {
        1 => "A",
        3 | 24 => "RGB",
        26 => "R",
        27 => "RG",
        _ => "RGBA",
    };
    json!({"schema":"gdatb.texture.v1","source_channels":channels,"game_id":key.game(),"build_id":key.build(),
        "source":{"game_id":key.game(),"build_id":key.build(),"source_sha256":key.sha(),
                "member":key.file(),"path_id":key.id().to_string()},
        "texture_id":id,"payload_sha256":sha256_bytes(data),"width":t.width,"height":t.height,
        "mip_count":t.mips,"file_mip_count":if encoding=="DDS"{t.mips}else{1},
        "source_format":t.format,"encoding":encoding,"color_space":if t.color_space==1{"sRGB"}else{"Non-Color"},
        "alpha":"STRAIGHT","orientation":if encoding=="DDS"{"flip_v"}else{"identity"},
        "file":file,"sha256":sha256_bytes(bytes)})
}

// A sidecar is not evidence by itself. Accept only known input/output pairs
// verified against the original CRN and all its mip levels, not just level 0.
// The Rust process neither executes codecs nor loads shared libraries.
pub(crate) fn crunch_proof(key: &AssetKey, t: &Texture<'_>, data: &[u8]) -> Result<Value> {
    let known: Value =
        serde_json::from_str(include_str!("../../../../docs/texture-crunch-v1.json"))?;
    let hash = sha256_bytes(data);
    let proof = known
        .get(&hash)
        .context("unverified Unity Crunch payload")?;
    ensure!(
        proof["filename"] == format!("{}.crn", asset_id(key, None))
            && proof["format"] == t.format
            && proof["width"] == t.width
            && proof["height"] == t.height
            && proof["mip_count"] == t.mips,
        "Unity Crunch identity or layout mismatch"
    );
    Ok(proof.clone())
}

fn expanded_blocks(
    key: &AssetKey,
    t: &Texture<'_>,
    data: &[u8],
    dir: Option<&Path>,
) -> Result<Vec<u8>> {
    let proof = crunch_proof(key, t, data)?;
    let hash = sha256_bytes(data);
    let dir = dir.context("Unity Crunch requires verified block sidecars")?;
    let p = checked_path(dir, &format!("{hash}.blocks")).context("Unity Crunch blocks missing")?;
    ensure!(
        p.is_file() && p.metadata()?.len() <= 4 << 20,
        "invalid Unity Crunch blocks"
    );
    let bytes = fs::read(p)?;
    ensure!(
        proof["blocks_sha256"] == sha256_bytes(&bytes),
        "Unity Crunch block hash mismatch"
    );
    Ok(bytes)
}

pub(crate) fn preview(
    key: &AssetKey,
    t: &Texture<'_>,
    data: &[u8],
    dir: Option<&Path>,
) -> Result<(Value, Vec<u8>)> {
    ensure!(
        matches!(t.color_space, 0 | 1),
        "unknown texture color space"
    );
    let mut blocks_hash = None;
    let (encoding, bytes) = match t.format {
        17 | 24 => ("EXR", exr::texture_exr(t, data)?),
        28 | 29 => {
            let blocks = expanded_blocks(key, t, data, dir)?;
            blocks_hash = Some(sha256_bytes(&blocks));
            let expanded = Texture {
                format: if t.format == 28 { 10 } else { 12 },
                inline: &blocks,
                complete_image_size: u32::try_from(blocks.len())?,
                stream_path: "",
                stream_size: 0,
                stream_offset: 0,
                ..t.clone()
            };
            (
                "PNG",
                png_bytes(t.width, t.height, decode::texture_rgba(&expanded, &blocks)?)?,
            )
        }
        _ => (
            "PNG",
            png_bytes(t.width, t.height, decode::texture_rgba(t, data)?)?,
        ),
    };
    let mut desc = descriptor(key, t, data, encoding, &bytes);
    if let Some(hash) = blocks_hash {
        desc["blocks_sha256"] = json!(hash);
    }
    Ok((desc, bytes))
}

pub(crate) fn save(
    out: &Path,
    key: &AssetKey,
    t: &Texture<'_>,
    payload: &[u8],
    dir: Option<&Path>,
) -> Result<Value> {
    if dir.is_none() && matches!(t.format, 28 | 29) {
        // The explicitly separate offline helper needs the original .crn,
        // never an invented image from an undecoded texture. Don't expose
        // unknown compressed data to the codec or the image manifest.
        crunch_proof(key, t, payload)?;
        let path = out.join("Crunch");
        let mut builder = fs::DirBuilder::new();
        #[cfg(unix)]
        std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
        match builder.create(&path) {
            Ok(()) => (),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {
                ensure!(
                    path.symlink_metadata()?.is_dir(),
                    "invalid Crunch directory"
                );
            }
            Err(e) => return Err(e.into()),
        }
        let file = path.join(format!("{}.crn", asset_id(key, None)));
        gda_unity::raw::write_new(&file, payload)?;
        ensure!(
            gda_core::sha256_file(&file)? == sha256_bytes(payload),
            "Crunch sample mismatch"
        );
        bail!("Unity Crunch requires verified block sidecars");
    }
    let (descriptor, bytes) = preview(key, t, payload, dir)?;
    let rel = format!("Textures/{}", field(&descriptor, "file")?);
    gda_unity::raw::write_new(&out.join(&rel), &bytes)?;
    Ok(
        json!({"file":rel,"sha256":descriptor["sha256"],"width":t.width,"height":t.height,
        "format":t.format,"mips":t.mips,"color_space":t.color_space,
        "status":format!("BASE_MIP_{}",field(&descriptor,"encoding")?),
        "source_payload_sha256":descriptor["payload_sha256"],"descriptor":descriptor}),
    )
}

pub(super) fn package(
    row: &Value,
    root: &Path,
    converted: &Path,
    out: &Path,
    resources: &mut Resources,
) -> Result<Option<Value>> {
    let key = resources.key(row)?;
    let id = asset_id(&key, None);
    let raw_path = checked_path(root, field(row, "raw_file")?)?;
    ensure!(
        raw_path.is_file() && raw_path.metadata()?.len() <= 512 << 20,
        "invalid raw file"
    );
    let raw = fs::read(raw_path)?;
    ensure!(
        sha256_bytes(&raw) == field(row, "raw_sha256")?,
        "raw hash mismatch"
    );
    let t = texture::parse(&raw)?;
    let payload = resources.payload(row, &t)?;
    let digest = sha256_bytes(&payload);
    let r = &row["result"];
    let scoped = row.get("texture_id").is_some()
        || row.get("build_id").is_some()
        || r.get("descriptor").is_some();
    if scoped {
        ensure!(
            row["texture_id"] == id && row["build_id"] == key.build(),
            "wrong texture scope"
        );
    }
    if r["status"] == "HOLD" {
        // Old previews did not support HDR. Only the archival path is new.
        ensure!(
            !scoped && row["path_id"].is_number() && matches!(t.format, 17 | 24),
            "preview is held"
        );
    } else {
        let encoding = if matches!(t.format, 17 | 24) {
            "EXR"
        } else {
            "PNG"
        };
        ensure!(
            r["status"] == format!("BASE_MIP_{encoding}")
                && r["format"] == t.format
                && r["width"] == t.width
                && r["height"] == t.height
                && r["mips"] == t.mips
                && r["color_space"] == t.color_space
                && r["source_payload_sha256"] == digest,
            "texture does not match preview"
        );
        let p = checked_path(converted, field(r, "file")?)?;
        ensure!(
            p.is_file() && p.metadata()?.len() <= 300 << 20,
            "bad preview file"
        );
        let bytes = fs::read(&p)?;
        ensure!(
            sha256_bytes(&bytes) == field(r, "sha256")?,
            "preview hash mismatch"
        );
        if scoped {
            let mut expected = descriptor(&key, &t, &payload, encoding, &bytes);
            if matches!(t.format, 28 | 29) {
                expected["blocks_sha256"] =
                    crunch_proof(&key, &t, &payload)?["blocks_sha256"].clone();
            }
            ensure!(
                expected == r["descriptor"]
                    && field(r, "file")? == format!("Textures/{}", field(&expected, "file")?),
                "preview descriptor mismatch"
            );
        } else {
            let legacy = sha256_bytes(&serde_json::to_vec(&json!([
                row["source_sha256"],
                row["container"],
                row["path_id"]
            ]))?);
            ensure!(
                row["path_id"].is_number()
                    && encoding == "PNG"
                    && field(r, "file")? == format!("Textures/{legacy}.png"),
                "wrong legacy preview"
            );
        }
    }
    // Classify only after checking the actual source and converted bytes;
    // a stale preview.format cannot silently hide a BC asset.
    if matches!(t.format, 1 | 3 | 4 | 26 | 27 | 28 | 29) {
        return Ok(None);
    }
    let d = gda_unity::dds::package(t.width, t.height, t.mips, t.format, &payload)?;
    let desc = descriptor(&key, &t, &payload, "DDS", &d.bytes);
    let file = field(&desc, "file")?;
    gda_unity::raw::write_new(&out.join(file), &d.bytes)?;
    ensure!(
        gda_core::sha256_file(&out.join(file))? == field(&desc, "sha256")?
            && &d.bytes[148..] == payload.as_ref(),
        "DDS payload differs"
    );
    Ok(Some(
        json!({"file":file,"sha256":desc["sha256"],"payload_sha256":digest,"width":t.width,
        "height":t.height,"mips":t.mips,"dxgi":d.dxgi,"source_format":t.format,
        "source_color_space":t.color_space,"mip_sizes":d.mip_sizes,
        "status":"DDS_SOURCE_PAYLOAD","orientation":"flip_v","descriptor":desc}),
    ))
}
