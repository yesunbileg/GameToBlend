//! Opt-in source census and bounded-disk hand-off to the independent oracle.
//! No game data, texture names or platform paths belong in the repository.
use super::*;
use crate::convert_preview::texture_files::{descriptor, preview, save};
use gda_unity::{dds, decode, texture};
use std::{collections::BTreeSet, io::Write, path::PathBuf, time::Instant};

const BUILD: &str = "938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549";

fn private_output(root: &Path) -> Result<Option<PathBuf>> {
    let Some(dir) = std::env::var_os("GDATB_TEXTURE_SAMPLE").map(PathBuf::from) else {
        return Ok(None);
    };
    let parent = dir
        .parent()
        .context("missing output parent")?
        .canonicalize()?;
    let repo = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .canonicalize()?;
    ensure!(
        !parent.starts_with(root.canonicalize()?) && !parent.starts_with(repo),
        "keep the sample outside Source and the repository"
    );
    let mut builder = fs::DirBuilder::new();
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(&dir)?;
    Ok(Some(dir))
}

// Invoked only by examples/texture_engine/verify.py. Let the oracle see at most
// one base image and one archive at a time rather than requiring 10 GB of disk.
fn handoff(
    dir: &Path,
    record: &Value,
    preview_bytes: &[u8],
    dds_bytes: Option<&[u8]>,
    direct: Option<&[u8]>,
) -> Result<()> {
    let mut files = Vec::new();
    for (name, bytes) in [("descriptor", Some(preview_bytes)), ("dds", dds_bytes)] {
        if let Some(bytes) = bytes {
            let file = dir.join(
                record[name]["file"]
                    .as_str()
                    .context("missing preview name")?,
            );
            raw::write_new(&file, bytes)?;
            files.push(file);
        }
    }
    if let Some(bytes) = direct {
        let file = dir.join("source.bin");
        raw::write_new(&file, bytes)?;
        files.push(file);
    }
    println!("\nGDA_TEXTURE {record}");
    std::io::stdout().flush()?;
    let mut reply = String::new();
    std::io::stdin().read_line(&mut reply)?;
    ensure!(
        Some(reply.trim()) == record["asset"]["id"].as_str(),
        "oracle did not confirm texture"
    );
    for file in files {
        fs::remove_file(file)?;
    }
    Ok(())
}

#[test]
#[ignore = "requires the pinned local Source files in GDATB_TEST_SOURCE"]
fn pinned_textures_have_identity_exact_ranges_and_dds() -> Result<()> {
    let root = std::env::var_os("GDATB_TEST_SOURCE").context("set GDATB_TEST_SOURCE")?;
    let root = Path::new(&root);
    let mut lib = Library::open(root)?;
    assert_eq!(lib.build, BUILD);
    let mut links = BTreeMap::<String, Vec<Value>>::new();
    for a in lib.assets.values().filter(|a| a.category == "material") {
        let selection = lib.selection(a)?;
        ensure!(
            selection["truncated"] == false,
            "incomplete material selection"
        );
        for link in selection["links"].as_array().context("material links")? {
            links
                .entry(link["to"].as_str().context("target")?.to_owned())
                .or_default()
                .push(link.clone());
        }
    }
    super::texture_v2::release_graph(&mut lib);
    let mut inventory = Vec::new();
    let mut by_format = BTreeMap::<i32, (usize, usize, usize)>::new();
    let mut dds_counts = BTreeMap::<i32, usize>::new();
    let (mut inline, mut streamed, mut empty, mut crunched) = (0, 0, 0, 0);
    let dump = private_output(root)?;
    let blocks = std::env::var_os("GDATB_TEXTURE_BLOCKS").map(PathBuf::from);
    let oracle = std::env::var("GDATB_TEXTURE_ORACLE").as_deref() == Ok("1");
    ensure!(
        !oracle || dump.is_some(),
        "oracle requires a fresh output directory"
    );
    let after = std::env::var("GDATB_TEXTURE_ORACLE_AFTER").ok();
    if let Some(id) = &after {
        ensure!(
            oracle && lib.assets.contains_key(id),
            "invalid resume point"
        );
    }
    // A paired material run can select exactly 19 independently census-bound
    // IDs without rerunning every base image. No partial mode exists in production.
    let only = std::env::var("GDATB_TEXTURE_ORACLE_ONLY")
        .ok()
        .map(|s| s.split(',').map(str::to_owned).collect::<BTreeSet<_>>());
    if let Some(ids) = &only {
        ensure!(
            oracle && ids.len() == 19 && ids.iter().all(|id| lib.assets.contains_key(id)),
            "invalid paired control identities"
        );
    }
    for a in lib.assets.values().filter(|a| a.category == "texture") {
        let raw = lib.raw(a)?;
        let t = texture::parse(raw)?;
        let data = lib.payload(a)?;
        assert_eq!(sha256_bytes(raw), a.sha256);
        assert_eq!(asset_id(&a.key, None), a.id);
        let entry = by_format.entry(t.format).or_default();
        entry.0 += 1;
        entry.1 += data.len();
        entry.2 += t.width as usize * t.height as usize;
        let mut record = json!({
            "asset":a.info(),"build_id":lib.build, "format": t.format, "width":t.width,"height":t.height,
            "mip_count":t.mips, "declared":t.complete_image_size,"color_space":t.color_space,
            "stream_path":t.stream_path, "offset":t.stream_offset, "stream_size":t.stream_size,
            "inline_len":t.inline.len(), "sha256":sha256_bytes(data),
            "material_links":links.get(&a.id).map(Vec::as_slice).unwrap_or_default()
        });
        if data.is_empty() {
            assert_eq!(
                (
                    t.width,
                    t.height,
                    t.complete_image_size,
                    t.stream_size,
                    t.stream_offset
                ),
                (0, 0, 0, 0, 0)
            );
            assert!(t.stream_path.is_empty() && t.inline.is_empty());
            assert_eq!(links[&a.id].len(), 1);
            record["hold"] = json!("empty texture: no inline bytes or stream");
            empty += 1;
            inventory.push(record);
            continue;
        }
        inline += usize::from(!t.inline.is_empty());
        streamed += usize::from(t.stream_size != 0);
        let crunch = matches!(t.format, 28 | 29);
        if crunch {
            assert!(preview(&a.key, &t, data, None)
                .unwrap_err()
                .to_string()
                .contains("requires verified block sidecars"));
            if let Some(dir) = &dump {
                let err = save(dir, &a.key, &t, data, None).unwrap_err();
                assert!(err.to_string().contains("requires verified block sidecars"));
                let crn = dir.join("Crunch").join(format!("{}.crn", a.id));
                assert_eq!(fs::read(&crn)?, data);
                // An existing sample must not be overwritten on retries.
                assert!(save(dir, &a.key, &t, data, None).is_err());
                assert_eq!(fs::read(crn)?, data);
                // A same-name sidecar is not sufficient proof. Never alter
                // the real sidecars or use a mismatched one as a preview.
                let bad = dir.join(format!("{}.blocks", sha256_bytes(data)));
                raw::write_new(&bad, &[0; 16])?;
                let err = preview(&a.key, &t, data, Some(dir)).unwrap_err();
                assert!(err.to_string().contains("block hash mismatch"));
                fs::remove_file(bad)?;
            }
            if blocks.is_none() {
                record["hold"] = json!("Unity Crunch requires verified block sidecars");
                inventory.push(record);
                continue;
            }
            crunched += 1;
        } else {
            decode::texture_layout(&t, data)?;
        }
        let archive = if matches!(t.format, 10 | 12 | 17 | 24 | 25) {
            let start = Instant::now();
            let d = dds::package(t.width, t.height, t.mips, t.format, data)?;
            assert_eq!(&d.bytes[148..], data);
            assert_eq!(d.mip_sizes.len(), t.mips as usize);
            record["dds"] = descriptor(&a.key, &t, data, "DDS", &d.bytes);
            record["dds_us"] = json!(start.elapsed().as_micros());
            record["dds_bytes"] = json!(d.bytes.len());
            *dds_counts.entry(t.format).or_default() += 1;
            Some(d.bytes)
        } else {
            None
        };
        if (oracle || crunch)
            && after.as_ref().is_none_or(|id| &a.id > id)
            && only.as_ref().is_none_or(|ids| ids.contains(&a.id))
        {
            let start = Instant::now();
            let (desc, bytes) = preview(&a.key, &t, data, blocks.as_deref())?;
            record["preview_us"] = json!(start.elapsed().as_micros());
            record["preview_bytes"] = json!(bytes.len());
            assert_eq!(desc["texture_id"], a.id);
            assert_eq!(desc["payload_sha256"], record["sha256"]);
            assert_eq!(desc["sha256"], sha256_bytes(&bytes));
            record["descriptor"] = desc;
            if oracle {
                handoff(
                    dump.as_deref().context("sample folder")?,
                    &record,
                    &bytes,
                    archive.as_deref(),
                    matches!(t.format, 1 | 3 | 4 | 26).then_some(data),
                )?;
            }
        }
        inventory.push(record);
    }
    eprintln!("per format (count, bytes, texels): {by_format:?}; DDS: {dds_counts:?}");
    assert_eq!(inventory.len(), 674);
    assert_eq!((inline, streamed, empty), (219, 450, 5));
    assert_eq!(crunched, if blocks.is_some() { 8 } else { 0 });
    for (format, count) in [(10, 93), (12, 93), (17, 2), (24, 110), (25, 48)] {
        assert_eq!(dds_counts.get(&format), Some(&count));
        assert_eq!(by_format[&format].0, count);
    }
    if let Some(dir) = &dump {
        raw::write_new(
            &dir.join("inventory.json"),
            &serde_json::to_vec(&inventory)?,
        )?;
    }
    Ok(())
}
