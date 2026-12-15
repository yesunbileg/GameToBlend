use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    collections::HashSet,
    fs::{self, File},
    io::BufReader,
    path::Path,
    process::Command,
};
pub fn decode(root: &Path, output: &Path, decoder: &Path, expected_sha: &str) -> Result<Value> {
    let root = root.canonicalize()?;
    let decoder = decoder.canonicalize()?;
    ensure!(
        gda_core::valid_sha(expected_sha) && gda_core::sha256_file(&decoder)? == expected_sha,
        "decoder hash mismatch"
    );
    let manifest: Value = serde_json::from_reader(BufReader::new(File::open(
        root.join("audio-manifest.json"),
    )?))?;
    gda_core::verify_audio_manifest(&root, &manifest)?;
    let output_parent = output.parent().context("output parent")?.canonicalize()?;
    let output = output_parent.join(output.file_name().context("output name")?);
    ensure!(!output.starts_with(&root), "output inside raw source");
    fs::create_dir(&output)?;
    let mut rows = Vec::new();
    let mut ids = HashSet::new();
    for r in manifest["media"].as_array().context("media rows")? {
        let id = r["id"].as_u64().context("media ID")?;
        ensure!(ids.insert(id), "duplicate media ID");
        let rel = r["file"].as_str().context("media file")?;
        let input = root.join(rel).canonicalize()?;
        ensure!(input.starts_with(&root), "input escape");
        let filename = format!("{id}.wav");
        let dst = output.join(&filename);
        ensure!(!dst.exists(), "existing output");
        let result = Command::new(&decoder)
            .arg("-i")
            .arg("-o")
            .arg(&dst)
            .arg(input)
            .output()?;
        ensure!(result.status.success(), "vgmstream failed for {id}");
        let data = fs::read(&dst)?;
        let info = gda_audio::wav::inspect(&data)?;
        rows.push(json!({"id":id,"file":filename,"sha256":gda_core::sha256_bytes(&data),"source_wem_sha256":r["sha256"],"source_bank_sha256":r["bank_sha256"],"frames":info.frames,"rate":info.rate,"channels":info.channels,"sample_width":info.bits/8,"status":"verified","decoder_sha256":expected_sha}));
    }
    let manifest = Value::Array(rows);
    gda_audio::verify_wav::verify(&output, &manifest)?;
    gda_unity::raw::write_new(
        &output.join("manifest.json"),
        &serde_json::to_vec_pretty(&manifest)?,
    )?;
    Ok(
        json!({"wav_files":ids.len(),"decoder_sha256":expected_sha,"loop_policy":"one complete stream (-i)","status":"PCM_VERIFIED"}),
    )
}
