//! Pinned source -> bounded, path-independent texture evidence. No player or network.
//! A trusted Python coordinator may supply proof-checked Crunch blocks at one
//! explicit pipe barrier. Native code never executes or loads the foreign codec.
use super::*;
use crate::convert_preview::texture_files::{crunch_proof, preview};
use gda_unity::{decode, texture};
use std::{
    io::{Read, Write},
    path::PathBuf,
    sync::OnceLock,
};

// SHA256 of sorted compact {texture_id: [original payload SHA, encoded SHA]}.
// This pins reusable native bytes, not mutable color/role metadata.
const PNG_INDEX: &str = "988e1c47417c73a4da66e921e6a0bca896661ed2e5d757d713071d435d8a9653";
const RECIPE: &str = "native-base-v2";
const LIMIT: usize = 1 << 20;
type Index = BTreeMap<String, [String; 2]>;

fn checked_bytes(file: &Path, expected: &str) -> Option<Vec<u8>> {
    let meta = file.symlink_metadata().ok()?;
    if !meta.is_file() || meta.len() > LIMIT as u64 {
        return None;
    }
    let mut bytes = Vec::with_capacity(meta.len() as usize);
    fs::File::open(file)
        .ok()?
        .take((LIMIT + 1) as u64)
        .read_to_end(&mut bytes)
        .ok()?;
    (bytes.len() <= LIMIT && sha256_bytes(&bytes) == expected).then_some(bytes)
}

fn load_index() -> Option<(PathBuf, Index)> {
    let dir = PathBuf::from(std::env::var_os("GDATB_TEXTURE_CACHE")?).join("textures-v2");
    if !dir.symlink_metadata().ok()?.is_dir() {
        return None;
    }
    let bytes = checked_bytes(&dir.join("png-index.json"), PNG_INDEX)?;
    Some((dir, serde_json::from_slice(&bytes).ok()?))
}

/// Optional read-only accelerator. Any miss (including corruption) uses the
/// native decoder, never a sibling filename, stale hash or white substitute.
pub(super) fn cached_png(id: &str, payload: &str) -> Option<Vec<u8>> {
    static CACHE: OnceLock<Option<(PathBuf, Index)>> = OnceLock::new();
    let (root, index) = CACHE.get_or_init(load_index).as_ref()?;
    let [input, output] = index.get(id)?;
    if input != payload || !root.join("png").symlink_metadata().ok()?.is_dir() {
        return None;
    }
    checked_bytes(&root.join("png").join(format!("{id}.png")), output)
}

fn create_private(path: &Path) -> Result<()> {
    let mut builder = fs::DirBuilder::new();
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(path)?;
    Ok(())
}

fn stage_crunch(lib: &Library, work: &Path) -> Result<Option<PathBuf>> {
    let dir = work.join("Crunch");
    create_private(&dir)?;
    let mut count = 0;
    for a in lib.assets.values().filter(|a| a.category == "texture") {
        let t = texture::parse(lib.raw(a)?)?;
        if matches!(t.format, 28 | 29) {
            let bytes = lib.payload(a)?;
            crunch_proof(&a.key, &t, bytes)?;
            raw::write_new(&dir.join(format!("{}.crn", a.id)), bytes)?;
            count += 1;
        }
    }
    ensure!(count == 8, "unexpected Crunch fixture set");
    if std::env::var("GDATB_TEXTURE_PIPE").as_deref() == Ok("1") {
        println!("CRUNCH_INPUTS_VERIFIED");
        std::io::stdout().flush()?;
        let mut reply = String::new();
        std::io::stdin().take(32).read_to_string(&mut reply)?;
        return match reply.as_str() {
            "blocks\n" => Ok(Some(work.join("blocks"))),
            "unavailable\n" => Ok(None),
            _ => anyhow::bail!("Crunch handshake failed"),
        };
    }
    Ok(std::env::var_os("GDATB_TEXTURE_BLOCKS").map(PathBuf::from))
}

fn material_links(lib: &Library) -> Result<BTreeMap<String, Vec<Value>>> {
    let mut links = BTreeMap::<String, Vec<Value>>::new();
    for a in lib.assets.values().filter(|a| a.category == "material") {
        let selection = lib.selection(a)?;
        ensure!(selection["truncated"] == false, "truncated material graph");
        for edge in selection["links"].as_array().context("material links")? {
            if edge["from"] == a.id
                && edge["relation"]
                    .as_str()
                    .is_some_and(|s| s.starts_with("textures["))
            {
                let id = edge["to"].as_str().context("material texture ID")?;
                links.entry(id.to_owned()).or_default().push(edge.clone());
            }
        }
    }
    Ok(links)
}

/// Release graph state not needed for large image allocations. The live
/// texture members, their raw range keys and resources stay unchanged.
pub(super) fn release_graph(lib: &mut Library) {
    lib.instances = Default::default();
    lib.scenes = Default::default();
    lib.objects = Default::default();
    lib.assets.retain(|_, asset| asset.category == "texture");
    let mut keep = vec![false; lib.files.len()];
    for asset in lib.assets.values() {
        keep[asset.member] = true;
    }
    for (member, keep) in lib.files.iter_mut().zip(keep) {
        member.table = Vec::new();
        member.externals = Vec::new();
        member.targets = Vec::new();
        if !keep {
            member.data = Vec::new();
        }
    }
}

fn check_storage(t: &texture::Texture<'_>, payload: &[u8]) -> Result<&'static str> {
    ensure!(
        t.complete_image_size as usize == payload.len(),
        "declared size mismatch"
    );
    if payload.is_empty() {
        ensure!(
            t.width == 0
                && t.height == 0
                && t.inline.is_empty()
                && t.stream_offset == 0
                && t.stream_size == 0
                && t.stream_path.is_empty(),
            "incomplete empty texture"
        );
        Ok("empty")
    } else if t.stream_size > 0 {
        ensure!(
            !t.stream_path.is_empty()
                && t.inline.is_empty()
                && payload.len() == t.stream_size as usize,
            "invalid stream"
        );
        Ok("stream")
    } else {
        ensure!(
            t.stream_offset == 0 && t.stream_path.is_empty() && payload == t.inline,
            "invalid inline bytes"
        );
        Ok("inline")
    }
}

pub(crate) fn run(root: &Path, work: &Path) -> Result<()> {
    let source = root.canonicalize()?;
    let parent = work.parent().context("missing work parent")?;
    let parent = if parent.as_os_str().is_empty() {
        std::env::current_dir()?
    } else {
        parent.canonicalize()?
    };
    let work = parent.join(work.file_name().context("work directory required")?);
    ensure!(
        !work.starts_with(&source),
        "keep texture output outside Source"
    );
    create_private(&work)?;
    create_private(&work.join("png"))?;
    // Default to lossless references into the separately retained pinned
    // build. Opt in to a private second copy, never a public library payload.
    let keep = std::env::var("GDATB_TEXTURE_KEEP_PAYLOADS").as_deref() == Ok("1");
    if keep {
        create_private(&work.join("payloads"))?;
    }
    let mut lib = Library::open(&source)?;
    let blocks = stage_crunch(&lib, &work)?;
    let mut links = material_links(&lib)?;
    release_graph(&mut lib);
    let mut index = Index::new();
    let mut rows = Vec::new();
    let (mut decoded, mut mips, mut crn, mut crn_mips) = (0, 0, 0, 0);
    for a in lib.assets.values().filter(|a| a.category == "texture") {
        let raw = lib.raw(a)?;
        let t = texture::parse(raw)?;
        let data = lib.payload(a)?;
        let storage = check_storage(&t, data)?;
        let digest = sha256_bytes(data);
        if keep && matches!(t.format, 10 | 12 | 24..=29) && !data.is_empty() {
            let archive = work.join("payloads").join(format!("{}.bin", a.id));
            raw::write_new(&archive, data)?;
            ensure!(
                gda_core::sha256_file(&archive)? == digest,
                "archived payload differs"
            );
        }
        let refs = links.remove(&a.id).unwrap_or_default();
        let crunch = matches!(t.format, 28 | 29);
        let mut row = json!({
            "texture_id":a.id,
            "source":{"game_id":GAME,"build_id":lib.build,"source_sha256":a.key.sha(),
                      "member":a.key.file(),"path_id":a.key.id().to_string()},
            "object_sha256":a.sha256, "payload_sha256":digest, "declared_bytes":data.len(),
            "storage":storage,"inline_bytes":t.inline.len(),"stream_bytes":t.stream_size,
            "stream_offset":t.stream_offset,"stream_path":t.stream_path,
            "width":t.width,"height":t.height,"format":t.format,"color_space":t.color_space,
            "mip_count":t.mips,"material_links":refs,"descriptor":null,
        });
        if storage == "inline" {
            // Relative to the decompressed serialized member.
            let offset = t.inline.as_ptr() as usize - raw.as_ptr() as usize;
            ensure!(raw::slice(raw, offset, data.len())? == data, "inline slice");
            row["inline_offset"] = json!(a.offset + offset);
        }
        if data.is_empty() || (crunch && blocks.is_none()) {
            row["status"] = json!("HOLD");
            row["reason"] = if data.is_empty() {
                json!("zero dimensions and zero payload; neither inline bytes nor a stream")
            } else {
                json!("verified offline Crunch decoder or block chains unavailable")
            };
        } else {
            let (mut desc, bytes) = preview(&a.key, &t, data, blocks.as_deref())?;
            let sha = desc["sha256"].as_str().context("image digest")?;
            ensure!(
                desc["texture_id"] == a.id && desc["payload_sha256"] == digest,
                "identity or source bytes changed"
            );
            if !refs.is_empty() && matches!(t.format, 3 | 4 | 10 | 12 | 25) && bytes.len() <= LIMIT
            {
                raw::write_new(&work.join("png").join(format!("{}.png", a.id)), &bytes)?;
                index.insert(a.id.clone(), [digest, sha.to_owned()]);
            }
            if crunch {
                crn += 1;
                crn_mips += t.mips;
            } else {
                row["mip_bytes"] = json!(decode::texture_layout(&t, data)?);
            }
            desc["recipe_version"] = json!(RECIPE);
            row["descriptor"] = desc;
            row["status"] = json!("DECODED");
            row["reason"] = json!("base image only; not a material or runtime assertion");
            row["encoded_bytes"] = json!(bytes.len());
            decoded += 1;
            mips += t.mips;
        }
        rows.push(row);
    }
    let index_bytes = serde_json::to_vec(&index)?;
    ensure!(
        sha256_bytes(&index_bytes) == PNG_INDEX,
        "PNG census changed; requalify the byte cache"
    );
    raw::write_new(&work.join("png-index.json"), &index_bytes)?;
    let report = json!({
        "schema":"gdatb.texture-census.v2", "game_id":GAME, "build_id":lib.build,
        "runtime_verified":false,"recipe_version":RECIPE,"verified_sources":lib.sources,
        "decoded":decoded,"held":rows.len()-decoded,"mips":mips,
        "crunch":{"textures":crn,"mips":crn_mips},"rows":rows,
    });
    raw::write_new(&work.join("census.json"), &serde_json::to_vec(&report)?)?;
    println!(
        "{}",
        json!({"decoded":decoded,"mips":mips,"cached_png":index.len()})
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reject_incomplete_or_ambiguous_texture_storage() {
        let bytes = &[1, 2, 3, 4];
        let mut t = texture::Texture {
            name: "fixture",
            width: 1,
            height: 1,
            complete_image_size: 4,
            format: 4,
            mips: 1,
            image_count: 1,
            dimension: 2,
            color_space: 1,
            filter_mode: 1,
            wrap_u: 0,
            wrap_v: 0,
            inline: bytes,
            stream_offset: 0,
            stream_size: 0,
            stream_path: "",
        };
        assert_eq!(check_storage(&t, bytes).unwrap(), "inline");
        t.stream_path = "example.resS";
        assert!(check_storage(&t, bytes).is_err());
        t.stream_size = 4;
        assert!(check_storage(&t, bytes).is_err());
        t.inline = &[];
        assert_eq!(check_storage(&t, bytes).unwrap(), "stream");
        assert!(check_storage(&t, &bytes[..3]).is_err());
        t.stream_size = 0;
        t.complete_image_size = 0;
        t.stream_path = "";
        assert!(check_storage(&t, &[]).is_err());
        t.width = 0;
        t.height = 0;
        assert_eq!(check_storage(&t, &[]).unwrap(), "empty");
        t.stream_offset = 1;
        assert!(check_storage(&t, &[]).is_err());
    }

    #[test]
    fn corrupted_or_redirected_png_cannot_hit() -> Result<()> {
        let root = std::env::temp_dir().join(format!("png-cache-test-{}", std::process::id()));
        create_private(&root)?;
        let file = root.join("copy");
        let original = b"reviewed bytes";
        let hash = sha256_bytes(original);
        assert!(checked_bytes(&file, &hash).is_none());
        raw::write_new(&file, original)?;
        assert_eq!(
            checked_bytes(&file, &hash).as_deref(),
            Some(original.as_slice())
        );
        #[cfg(unix)]
        {
            let link = root.join("link");
            std::os::unix::fs::symlink(&file, &link)?;
            assert!(checked_bytes(&link, &hash).is_none());
            fs::remove_file(link)?;
        }
        fs::write(&file, b"reviewed byte!")?;
        assert!(checked_bytes(&file, &hash).is_none());
        fs::remove_file(file)?;
        fs::remove_dir(root)?;
        Ok(())
    }
}
