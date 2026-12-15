pub fn verify(root: &std::path::Path, manifest: &serde_json::Value) -> anyhow::Result<usize> {
    use std::collections::HashSet;
    use std::fs;

    anyhow::ensure!(manifest.is_array(), "manifest must be an array");

    let root_meta = fs::symlink_metadata(root)?;
    anyhow::ensure!(
        root_meta.is_dir(),
        "root must be a real directory, not a symlink"
    );

    let rows = manifest.as_array().unwrap();
    let mut filenames = HashSet::new();
    let mut ids = HashSet::new();

    for (index, row) in rows.iter().enumerate() {
        let context = format!("manifest row {}", index);
        anyhow::ensure!(row.is_object(), "{} must be an object", context);

        let file = row
            .get("file")
            .and_then(serde_json::Value::as_str)
            .ok_or_else(|| anyhow::anyhow!("{}: file must be a string", context))?;

        anyhow::ensure!(
            !file.is_empty()
                && file != "."
                && file != ".."
                && !file.contains('/')
                && !file.contains('\\')
                && !file.contains('\0')
                && std::path::Path::new(file)
                    .components()
                    .all(|c| matches!(c, std::path::Component::Normal(_))),
            "{}: invalid filename",
            context
        );

        anyhow::ensure!(
            filenames.insert(file.to_owned()),
            "{}: duplicate filename {}",
            context,
            file
        );

        let id = row
            .get("id")
            .map(|v| {
                if let Some(n) = v.as_u64() {
                    n.to_string()
                } else {
                    v.as_str().unwrap_or("").to_owned()
                }
            })
            .ok_or_else(|| anyhow::anyhow!("{}: missing id", context))?;
        anyhow::ensure!(!id.is_empty(), "{}: id must not be empty", context);
        anyhow::ensure!(
            ids.insert(id.to_owned()),
            "{}: duplicate id {}",
            context,
            id
        );

        let expected_hash = row
            .get("sha256")
            .and_then(serde_json::Value::as_str)
            .ok_or_else(|| anyhow::anyhow!("{}: sha256 must be a string", context))?;

        let expected_frames = row
            .get("frames")
            .and_then(serde_json::Value::as_u64)
            .ok_or_else(|| anyhow::anyhow!("{}: frames must be a nonnegative integer", context))?;
        let expected_rate = row
            .get("rate")
            .and_then(serde_json::Value::as_u64)
            .ok_or_else(|| anyhow::anyhow!("{}: rate must be a nonnegative integer", context))?;
        let expected_channels = row
            .get("channels")
            .and_then(serde_json::Value::as_u64)
            .ok_or_else(|| {
                anyhow::anyhow!("{}: channels must be a nonnegative integer", context)
            })?;
        let expected_width = row
            .get("sample_width")
            .and_then(serde_json::Value::as_u64)
            .ok_or_else(|| {
                anyhow::anyhow!("{}: sample_width must be a nonnegative integer", context)
            })?;

        let path = root.join(file);
        let metadata = fs::symlink_metadata(&path)
            .map_err(|e| anyhow::anyhow!("{}: cannot inspect {}: {}", context, file, e))?;

        anyhow::ensure!(
            !metadata.file_type().is_symlink(),
            "{}: symbolic links are not allowed",
            context
        );
        anyhow::ensure!(
            metadata.is_file(),
            "{}: {} is not a regular file",
            context,
            file
        );

        let bytes = fs::read(&path)
            .map_err(|e| anyhow::anyhow!("{}: cannot read {}: {}", context, file, e))?;

        let actual_hash = gda_core::sha256_bytes(&bytes);
        anyhow::ensure!(
            actual_hash == expected_hash,
            "{}: SHA-256 mismatch for {}",
            context,
            file
        );

        let info = crate::wav::inspect(&bytes)
            .map_err(|e| anyhow::anyhow!("{}: invalid WAV {}: {}", context, file, e))?;

        anyhow::ensure!(
            info.frames as u64 == expected_frames,
            "{}: frame count mismatch for {}",
            context,
            file
        );
        anyhow::ensure!(
            info.rate as u64 == expected_rate,
            "{}: sample rate mismatch for {}",
            context,
            file
        );
        anyhow::ensure!(
            info.channels as u64 == expected_channels,
            "{}: channel count mismatch for {}",
            context,
            file
        );
        anyhow::ensure!(
            info.bits % 8 == 0 && (info.bits / 8) as u64 == expected_width,
            "{}: sample width mismatch for {}",
            context,
            file
        );
    }

    Ok(rows.len())
}
#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::fs;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicUsize, Ordering};

    static NEXT_DIR: AtomicUsize = AtomicUsize::new(0);

    struct TestDir(PathBuf);

    impl TestDir {
        fn new() -> Self {
            let n = NEXT_DIR.fetch_add(1, Ordering::Relaxed);
            let path = std::env::temp_dir().join(format!(
                "wav_manifest_verify_{}_{}",
                std::process::id(),
                n
            ));
            fs::create_dir_all(&path).unwrap();
            Self(path)
        }
    }

    impl Drop for TestDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn make_wav() -> Vec<u8> {
        // PCM, mono, 8000 Hz, 16-bit, two frames.
        let sample_rate: u32 = 8000;
        let channels: u16 = 1;
        let bits: u16 = 16;
        let data = [0u8, 0, 0, 0];
        let byte_rate = sample_rate * channels as u32 * bits as u32 / 8;
        let block_align = channels * bits / 8;

        let mut wav = Vec::new();
        wav.extend_from_slice(b"RIFF");
        wav.extend_from_slice(&(36u32 + data.len() as u32).to_le_bytes());
        wav.extend_from_slice(b"WAVE");
        wav.extend_from_slice(b"fmt ");
        wav.extend_from_slice(&16u32.to_le_bytes());
        wav.extend_from_slice(&1u16.to_le_bytes());
        wav.extend_from_slice(&channels.to_le_bytes());
        wav.extend_from_slice(&sample_rate.to_le_bytes());
        wav.extend_from_slice(&byte_rate.to_le_bytes());
        wav.extend_from_slice(&block_align.to_le_bytes());
        wav.extend_from_slice(&bits.to_le_bytes());
        wav.extend_from_slice(b"data");
        wav.extend_from_slice(&(data.len() as u32).to_le_bytes());
        wav.extend_from_slice(&data);
        wav
    }

    fn valid_manifest(bytes: &[u8]) -> serde_json::Value {
        json!([{
            "file": "audio.wav",
            "sha256": gda_core::sha256_bytes(bytes),
            "frames": 2,
            "rate": 8000,
            "channels": 1,
            "sample_width": 2,
            "id": "recording-1"
        }])
    }

    #[test]
    fn verifies_valid_manifest() {
        let dir = TestDir::new();
        let bytes = make_wav();
        fs::write(dir.0.join("audio.wav"), &bytes).unwrap();

        let manifest = valid_manifest(&bytes);
        assert_eq!(verify(&dir.0, &manifest).unwrap(), 1);
    }

    #[test]
    fn accepts_empty_manifest() {
        let dir = TestDir::new();
        assert_eq!(verify(&dir.0, &json!([])).unwrap(), 0);
    }

    #[test]
    fn rejects_non_array_manifest() {
        let dir = TestDir::new();
        assert!(verify(&dir.0, &json!({"file": "audio.wav"})).is_err());
    }

    #[test]
    fn rejects_invalid_filename() {
        let dir = TestDir::new();
        let manifest = json!([{
            "file": "../audio.wav",
            "sha256": "unused",
            "frames": 2,
            "rate": 8000,
            "channels": 1,
            "sample_width": 2,
            "id": "one"
        }]);
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_absolute_filename() {
        let dir = TestDir::new();
        let manifest = json!([{
            "file": "/tmp/audio.wav",
            "sha256": "unused",
            "frames": 2,
            "rate": 8000,
            "channels": 1,
            "sample_width": 2,
            "id": "one"
        }]);
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_duplicate_filenames() {
        let dir = TestDir::new();
        let bytes = make_wav();
        fs::write(dir.0.join("audio.wav"), &bytes).unwrap();
        let mut manifest = valid_manifest(&bytes);
        let second = manifest[0].clone();
        manifest.as_array_mut().unwrap().push(second);
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_duplicate_ids() {
        let dir = TestDir::new();
        let bytes = make_wav();
        fs::write(dir.0.join("audio.wav"), &bytes).unwrap();
        fs::write(dir.0.join("other.wav"), &bytes).unwrap();
        let mut manifest = valid_manifest(&bytes);
        let mut second = manifest[0].clone();
        second["file"] = json!("other.wav");
        manifest.as_array_mut().unwrap().push(second);
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_hash_mismatch() {
        let dir = TestDir::new();
        let bytes = make_wav();
        fs::write(dir.0.join("audio.wav"), &bytes).unwrap();
        let mut manifest = valid_manifest(&bytes);
        manifest[0]["sha256"] = json!("incorrect");
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_metadata_mismatch() {
        let dir = TestDir::new();
        let bytes = make_wav();
        fs::write(dir.0.join("audio.wav"), &bytes).unwrap();
        let mut manifest = valid_manifest(&bytes);
        manifest[0]["rate"] = json!(44100);
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_missing_file() {
        let dir = TestDir::new();
        let manifest = valid_manifest(&make_wav());
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_malformed_wav() {
        let dir = TestDir::new();
        let bytes = b"not a WAV file";
        fs::write(dir.0.join("audio.wav"), bytes).unwrap();
        let manifest = json!([{
            "file": "audio.wav",
            "sha256": gda_core::sha256_bytes(bytes),
            "frames": 2,
            "rate": 8000,
            "channels": 1,
            "sample_width": 2,
            "id": "one"
        }]);
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn rejects_symbolic_links() {
        use std::os::unix::fs::symlink;

        let dir = TestDir::new();
        let bytes = make_wav();
        let target = dir.0.join("target.wav");
        fs::write(&target, &bytes).unwrap();
        symlink(&target, dir.0.join("audio.wav")).unwrap();

        let manifest = valid_manifest(&bytes);
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_invalid_numeric_fields() {
        let dir = TestDir::new();
        let mut manifest = valid_manifest(&make_wav());
        manifest[0]["frames"] = json!(-1);
        assert!(verify(&dir.0, &manifest).is_err());
    }

    #[test]
    fn rejects_missing_required_fields() {
        let dir = TestDir::new();
        assert!(verify(&dir.0, &json!([{"file": "audio.wav"}])).is_err());
    }
}
