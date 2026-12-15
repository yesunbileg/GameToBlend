use super::*;
use std::sync::atomic::{AtomicUsize, Ordering};

struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn fixture(format: i32, w: i32, h: i32, levels: i32, payload: &[u8]) -> Result<Temp> {
    static ID: AtomicUsize = AtomicUsize::new(0);
    let root = std::env::temp_dir().join(format!(
        "texture-packet-{}-{}",
        std::process::id(),
        ID.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir(&root)?;
    let temp = Temp(root.clone());
    let raw = root.join("raw");
    let folder = raw.join("sources/test");
    fs::create_dir_all(folder.join("texture"))?;
    let mut data = Vec::<u8>::new();
    for n in [
        0i32,
        0,
        0,
        w,
        h,
        payload.len() as i32,
        format,
        levels,
        0,
        0,
        1,
        2,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        payload.len() as i32,
    ] {
        data.extend(n.to_le_bytes());
    }
    data.extend(payload);
    data.resize(data.len().div_ceil(4) * 4 + 12, 0);
    texture::parse(&data)?;
    let sha = "7".repeat(64);
    fs::write(
        raw.join("report.json"),
        json!({"status":"RAW_EXTRACTED"}).to_string(),
    )?;
    fs::write(folder.join("source.json"),json!({"source":"synthetic.assets","source_sha256":sha,
        "nodes":[{"node":"synthetic.assets","flags":4,"folder":"sources/test","sha256":sha,"size":data.len()}]}).to_string())?;
    fs::write(folder.join("objects.jsonl"),json!({"source":"synthetic.assets","source_sha256":sha,
        "container":"synthetic.assets","path_id":-9007199254740993i64,"category":"texture","name":"texture",
        "size":data.len(),"file":"sources/test/texture/-9007199254740993.bin","sha256":gda_core::sha256_bytes(&data)}).to_string())?;
    fs::write(folder.join("texture/-9007199254740993.bin"), data)?;
    Ok(temp)
}

#[test]
fn preserve_signed_id_and_descriptor_with_png() -> Result<()> {
    let tmp = fixture(4, 1, 1, 1, &[245, 17, 111, 0])?;
    let out = tmp.0.join("converted");
    convert(&tmp.0.join("raw"), &out)?;
    let row = read_json(&out.join("manifest.jsonl"))?;
    assert_eq!(row["result"]["status"], "BASE_MIP_PNG");
    assert_eq!(row["path_id"], "-9007199254740993");
    let d = &row["result"]["descriptor"];
    assert_eq!(d["schema"], "gdatb.texture.v1");
    assert_eq!(d["orientation"], "identity");
    assert_eq!(d["encoding"], "PNG");
    assert_eq!(
        d["payload_sha256"],
        gda_core::sha256_bytes(&[245, 17, 111, 0])
    );
    assert_eq!(
        d["sha256"],
        gda_core::sha256_file(&out.join(field(&row["result"], "file")?))?
    );
    Ok(())
}

#[test]
fn exr_keeps_negative_superwhite_and_alpha_zero_across_rows() -> Result<()> {
    let channels = [0x4200u16, 0xb800, 0x3c00, 0, 0x0010, 0x3c00, 0x4400, 0x4000];
    let bytes: Vec<_> = channels.into_iter().flat_map(u16::to_le_bytes).collect();
    let tmp = fixture(17, 1, 2, 1, &bytes)?;
    let out = tmp.0.join("converted");
    convert(&tmp.0.join("raw"), &out)?;
    let row = read_json(&out.join("manifest.jsonl"))?;
    let r = &row["result"];
    assert_eq!(r["status"], "BASE_MIP_EXR");
    let exr = fs::read(out.join(field(r, "file")?))?;
    assert_eq!(&exr[..8], &[0x76, 0x2f, 0x31, 0x01, 2, 0, 0, 0]);
    // Uncompressed scanlines, top row first. Alphabetic A,B,G,R planes.
    assert_eq!(
        &exr[exr.len() - 24..exr.len() - 16],
        &[0, 0x40, 0, 0x44, 0, 0x3c, 0x10, 0]
    );
    assert_eq!(&exr[exr.len() - 8..], &[0, 0, 0, 0x3c, 0, 0xb8, 0, 0x42]);
    assert_eq!(r["descriptor"]["orientation"], "identity");
    let dds = tmp.0.join("dds");
    package_textures(&tmp.0.join("raw"), &out, &dds)?;
    let rows = read_json(&dds.join("manifest.json"))?;
    assert_eq!(rows[0]["result"]["status"], "DDS_SOURCE_PAYLOAD");
    Ok(())
}

#[test]
fn bc6h_partial_blocks_emit_finite_half_hdr() -> Result<()> {
    let tmp = fixture(24, 5, 3, 3, &[0; 64])?;
    let out = tmp.0.join("converted");
    convert(&tmp.0.join("raw"), &out)?;
    let row = read_json(&out.join("manifest.jsonl"))?;
    assert_eq!(row["result"]["status"], "BASE_MIP_EXR");
    let exr = fs::read(out.join(field(&row["result"], "file")?))?;
    assert_eq!(
        &exr[exr.len() - 40..exr.len() - 30],
        &[0, 60, 0, 60, 0, 60, 0, 60, 0, 60]
    );
    assert_eq!(&exr[exr.len() - 30..], &[0; 30]);
    Ok(())
}

#[test]
fn dxt_dds_bound_to_actual_source_and_preview() -> Result<()> {
    for (format, len) in [(10, 8), (12, 16)] {
        let tmp = fixture(format, 4, 4, 1, &vec![27; len])?;
        let out = tmp.0.join("converted");
        let raw = tmp.0.join("raw");
        convert(&raw, &out)?;
        let dds = tmp.0.join("dds");
        let rep = package_textures(&raw, &out, &dds)?;
        assert_eq!(rep["dds_files"], 1);
        let rows = read_json(&dds.join("manifest.json"))?;
        assert_eq!(rows[0]["result"]["descriptor"]["orientation"], "flip_v");
        let row = read_json(&out.join("manifest.jsonl"))?;
        fs::write(out.join(field(&row["result"], "file")?), b"tampered")?;
        let rep = package_textures(&raw, &out, &tmp.0.join("wrong"))?;
        assert_eq!(rep["dds_files"], 0);
        assert_eq!(rep["held"], 1);
    }
    Ok(())
}

#[test]
fn duplicate_key_in_raw_manifest_is_ambiguous() -> Result<()> {
    let tmp = fixture(4, 1, 1, 1, &[1, 2, 3, 4])?;
    let root = tmp.0.join("raw");
    let rows = root.join("sources/test/objects.jsonl");
    let text = fs::read_to_string(&rows)?.replacen('{', r#"{"source":"evil","#, 1);
    fs::write(rows, text)?;
    assert!(convert(&root, &tmp.0.join("out")).is_err());
    Ok(())
}

#[test]
fn manifest_cannot_reassign_texture_to_different_member() -> Result<()> {
    let tmp = fixture(4, 1, 1, 1, &[1, 2, 3, 4])?;
    let root = tmp.0.join("raw");
    let rows = root.join("sources/test/objects.jsonl");
    let mut row = read_json(&rows)?;
    row["container"] = json!("other.assets");
    fs::write(rows, row.to_string())?;
    let out = tmp.0.join("out");
    let result = convert(&root, &out)?;
    assert_eq!(result["held"], 1);
    assert_eq!(fs::read_dir(out.join("Textures"))?.count(), 0);
    Ok(())
}

#[test]
fn unknown_crunch_payload_stays_hold_with_an_exact_reason() -> Result<()> {
    let tmp = fixture(28, 4, 4, 1, &[0; 74])?;
    let out = tmp.0.join("out");
    convert(&tmp.0.join("raw"), &out)?;
    let row = read_json(&out.join("manifest.jsonl"))?;
    assert_eq!(row["result"]["status"], "HOLD");
    assert!(field(&row["result"], "reason")?.contains("Crunch"));
    assert!(!out.join("Crunch").exists());
    assert!(row["texture_id"].as_str().is_some_and(gda_core::valid_sha));
    Ok(())
}

#[test]
fn invalid_lower_hdr_mip_cannot_be_archived() -> Result<()> {
    let mut p = [0u8; 32];
    p[16] = 0x13;
    let tmp = fixture(24, 4, 4, 2, &p)?;
    let raw = tmp.0.join("raw");
    let out = tmp.0.join("out");
    assert_eq!(convert(&raw, &out)?["held"], 1);
    assert_eq!(package_textures(&raw, &out, &tmp.0.join("dds"))?["held"], 1);
    Ok(())
}

#[test]
fn mismatching_id_does_not_adopt_another_raw_asset() -> Result<()> {
    let tmp = fixture(4, 1, 1, 1, &[255, 255, 255, 255])?;
    let root = tmp.0.join("raw");
    let rows = root.join("sources/test/objects.jsonl");
    let mut row = read_json(&rows)?;
    row["path_id"] = json!(12345);
    fs::write(rows, row.to_string())?;
    let report = convert(&root, &tmp.0.join("out"))?;
    assert_eq!(report["held"], 1);
    Ok(())
}

#[test]
fn wrong_declared_format_cannot_hide_a_dds_candidate() -> Result<()> {
    let tmp = fixture(10, 4, 4, 1, &[0; 8])?;
    let root = tmp.0.join("raw");
    let out = tmp.0.join("preview");
    convert(&root, &out)?;
    let path = out.join("manifest.jsonl");
    let mut row = read_json(&path)?;
    row["result"]["format"] = json!(4);
    fs::write(path, row.to_string())?;
    let report = package_textures(&root, &out, &tmp.0.join("dds"))?;
    assert_eq!(report["held"], 1);
    assert_eq!(report["dds_files"], 0);
    Ok(())
}

#[test]
fn alpha8_descriptor_is_a_mask_not_color_evidence() -> Result<()> {
    let tmp = fixture(1, 2, 1, 1, &[0, 255])?;
    let out = tmp.0.join("preview");
    convert(&tmp.0.join("raw"), &out)?;
    let row = read_json(&out.join("manifest.jsonl"))?;
    assert_eq!(row["result"]["descriptor"]["source_channels"], "A");
    Ok(())
}

#[test]
fn duplicate_typed_folder_or_aliased_folder_is_ambiguous() -> Result<()> {
    let tmp = fixture(4, 1, 1, 1, &[1, 2, 3, 4])?;
    let root = tmp.0.join("raw");
    let path = root.join("sources/test/source.json");
    let mut doc = read_json(&path)?;
    let mut dup = doc["nodes"][0].clone();
    dup["node"] = json!("second.assets");
    doc["nodes"].as_array_mut().unwrap().push(dup);
    fs::write(path, doc.to_string())?;
    assert!(convert(&root, &tmp.0.join("preview")).is_err());
    Ok(())
}

#[test]
fn stale_build_and_changed_orientation_cannot_get_a_dds() -> Result<()> {
    for build in [true, false] {
        let tmp = fixture(25, 4, 4, 1, &[2; 16])?;
        let root = tmp.0.join("raw");
        let out = tmp.0.join("preview");
        convert(&root, &out)?;
        let path = out.join("manifest.jsonl");
        let mut row = read_json(&path)?;
        if build {
            row["build_id"] = json!("9".repeat(64));
        } else {
            row["result"]["descriptor"]["orientation"] = json!("flip_v");
        }
        fs::write(path, row.to_string())?;
        let report = package_textures(&root, &out, &tmp.0.join("dds"))?;
        assert_eq!(report["held"], 1);
        assert_eq!(report["dds_files"], 0);
    }
    Ok(())
}

#[test]
fn legacy_numeric_path_preview_can_still_be_archived() -> Result<()> {
    let tmp = fixture(25, 4, 4, 1, &[2; 16])?;
    let root = tmp.0.join("raw");
    let out = tmp.0.join("preview");
    convert(&root, &out)?;
    let path = out.join("manifest.jsonl");
    let mut row = read_json(&path)?;
    row["path_id"] = json!(-9007199254740993i64);
    let legacy = gda_core::sha256_bytes(&serde_json::to_vec(&json!([
        row["source_sha256"],
        row["container"],
        row["path_id"]
    ]))?);
    row.as_object_mut().unwrap().remove("texture_id");
    row.as_object_mut().unwrap().remove("build_id");
    row["result"].as_object_mut().unwrap().remove("descriptor");
    let old = format!("Textures/{legacy}.png");
    fs::rename(out.join(field(&row["result"], "file")?), out.join(&old))?;
    row["result"]["file"] = json!(old);
    fs::write(path, row.to_string())?;
    let report = package_textures(&root, &out, &tmp.0.join("dds"))?;
    assert_eq!(report["dds_files"], 1);
    assert_eq!(report["held"], 0);
    Ok(())
}
