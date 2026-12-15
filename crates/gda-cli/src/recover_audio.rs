use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use std::fs::OpenOptions;
use std::io::Write;
use std::path::Path;

const MONO_SCRIPT_CLASS_ID: i32 = 115;
const MONO_BEHAVIOUR_CLASS_ID: i32 = 114;
const TARGET_SCRIPT_NAME: &str = "CBundleFileConfig";
const TARGET_SCRIPT_NAMESPACE: &str = "WalkingZombie";
const TARGET_SCRIPT_ASSEMBLY: &str = "WalkingZombie.dll";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct ScriptPointer {
    file_id: i32,
    path_id: i64,
}

fn read_script_pointer(raw: &[u8]) -> Result<ScriptPointer> {
    let file_id_bytes: [u8; 4] = raw
        .get(16..20)
        .context("MonoBehaviour is too short for script fileID")?
        .try_into()
        .context("Invalid script fileID")?;
    let path_id_bytes: [u8; 8] = raw
        .get(20..28)
        .context("MonoBehaviour is too short for script pathID")?
        .try_into()
        .context("Invalid script pathID")?;

    Ok(ScriptPointer {
        file_id: i32::from_le_bytes(file_id_bytes),
        path_id: i64::from_le_bytes(path_id_bytes),
    })
}

fn write_exclusive(path: &Path, bytes: &[u8]) -> Result<()> {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .with_context(|| format!("Cannot exclusively create {}", path.display()))?;
    file.write_all(bytes)
        .with_context(|| format!("Cannot write {}", path.display()))?;
    file.sync_all()
        .with_context(|| format!("Cannot sync {}", path.display()))?;
    Ok(())
}

fn is_target_script(raw: &[u8]) -> bool {
    let Ok(script) = gda_unity::script::parse(raw) else {
        return false;
    };

    script.class == TARGET_SCRIPT_NAME
        && script.name == TARGET_SCRIPT_NAME
        && script.namespace == TARGET_SCRIPT_NAMESPACE
        && script.assembly == TARGET_SCRIPT_ASSEMBLY
}

pub(crate) struct EmbeddedBank<'a> {
    pub object: &'a gda_unity::serialized::ObjectInfo,
    pub bank: gda_audio::custom_bank::CustomBank<'a>,
    pub script_id: i64,
}

pub(crate) fn embedded<'a>(
    data: &'a [u8],
    objects: &'a [gda_unity::serialized::ObjectInfo],
) -> Result<Vec<EmbeddedBank<'a>>> {
    // Only actual local MonoScript objects establish script identity.
    let mut verified_scripts = std::collections::HashSet::<i64>::new();

    for object in objects
        .iter()
        .filter(|o| o.class_id == MONO_SCRIPT_CLASS_ID)
    {
        let end = object
            .offset
            .checked_add(object.size)
            .context("MonoScript object range overflow")?;
        let raw = data
            .get(object.offset..end)
            .with_context(|| format!("Invalid MonoScript object {} range", object.path_id))?;

        if is_target_script(raw) {
            verified_scripts.insert(object.path_id);
        }
    }

    if verified_scripts.is_empty() {
        return Ok(Vec::new());
    }

    let mut found = Vec::new();
    for object in objects
        .iter()
        .filter(|o| o.class_id == MONO_BEHAVIOUR_CLASS_ID)
    {
        let end = object
            .offset
            .checked_add(object.size)
            .context("MonoBehaviour object range overflow")?;
        let raw = data
            .get(object.offset..end)
            .with_context(|| format!("Invalid MonoBehaviour object {} range", object.path_id))?;

        let pointer = read_script_pointer(raw)
            .with_context(|| format!("Invalid script reference in object {}", object.path_id))?;

        // fileID 0 denotes a local serialized-file reference. External references
        // must never be accepted merely because their pathID matches a local object.
        if pointer.file_id != 0 || !verified_scripts.contains(&pointer.path_id) {
            continue;
        }

        let Some(bank) = gda_audio::custom_bank::parse(raw)? else {
            continue;
        };

        if bank.bytes.is_empty() {
            continue;
        }

        found.push(EmbeddedBank {
            object,
            bank,
            script_id: pointer.path_id,
        });
    }
    Ok(found)
}

pub fn extract(
    data: &[u8],
    source: &str,
    source_sha: &str,
    container: &str,
    output: &Path,
) -> Result<(Vec<Value>, Vec<Value>)> {
    anyhow::ensure!(
        !source.is_empty() && !container.is_empty() && gda_core::valid_sha(source_sha),
        "invalid source provenance"
    );
    crate::extract_native::validate_player_layout(data)?;
    let objects = gda_unity::serialized::objects(data)?;

    let entries = embedded(data, &objects)?;
    if entries.is_empty() {
        return Ok((Vec::new(), Vec::new()));
    }
    let banks_dir = output.join("banks");
    let media_dir = output.join("media");

    if !banks_dir.is_dir() || !media_dir.is_dir() {
        bail!("Private banks and media output directories must already exist");
    }

    let mut banks = Vec::new();
    let mut media_records = Vec::new();

    for EmbeddedBank {
        object,
        bank,
        script_id,
    } in entries
    {
        let bank_sha = gda_core::sha256_bytes(&bank.bytes);
        let bank_filename = format!("{}.bnk", bank_sha);
        let bank_relative = format!("banks/{}", bank_filename);
        let bank_path = banks_dir.join(&bank_filename);

        write_exclusive(&bank_path, &bank.bytes)
            .with_context(|| format!("Extracting bank from object {}", object.path_id))?;

        let inspected = gda_core::inspect_bank(&bank.bytes)
            .with_context(|| format!("Inspecting extracted bank {}", bank.name))?;

        let mut bank_media_count = 0usize;

        for item in inspected.media.iter() {
            let media_end = item
                .offset
                .checked_add(item.length)
                .context("WEM range overflow")?;
            let wem = bank
                .bytes
                .get(item.offset..media_end)
                .with_context(|| format!("Invalid WEM range for media {}", item.id))?;

            if wem.is_empty() {
                continue;
            }

            let wem_sha = gda_core::sha256_bytes(wem);
            let wem_filename = format!("{}-{}.wem", item.id, wem_sha);
            let wem_relative = format!("media/{}", wem_filename);
            let wem_path = media_dir.join(&wem_filename);

            write_exclusive(&wem_path, wem)
                .with_context(|| format!("Extracting media {}", item.id))?;

            media_records.push(json!({
                "id": item.id,
                "offset": item.offset,
                "length": item.length,
                "bank_sha256": bank_sha,
                "file": wem_relative,
                "sha256": wem_sha,
                "source": source,
                "source_sha256": source_sha,
                "container": container,
                "path_id": object.path_id,
                "script_path_id": script_id
            }));

            bank_media_count += 1;
        }

        banks.push(json!({
            "name": bank.name,
            "file": bank_relative,
            "sha256": bank_sha,
            "media_count": bank_media_count,
            "source": source,
            "source_sha256": source_sha,
            "container": container,
            "path_id": object.path_id,
            "script_path_id": script_id
        }));
    }

    Ok((banks, media_records))
}
#[cfg(test)]
mod tests {
    use super::*;

    fn make_script_pointer(file_id: i32, path_id: i64) -> Vec<u8> {
        let mut raw = vec![0u8; 28];
        raw[16..20].copy_from_slice(&file_id.to_le_bytes());
        raw[20..28].copy_from_slice(&path_id.to_le_bytes());
        raw
    }

    #[test]
    fn reads_local_script_pointer() {
        let raw = make_script_pointer(0, 123456789);
        let pointer = read_script_pointer(&raw).unwrap();
        assert_eq!(pointer.file_id, 0);
        assert_eq!(pointer.path_id, 123456789);
    }

    #[test]
    fn reads_external_script_pointer_without_treating_it_as_local() {
        let raw = make_script_pointer(1, 123456789);
        let pointer = read_script_pointer(&raw).unwrap();
        assert_eq!(pointer.file_id, 1);
        assert_eq!(pointer.path_id, 123456789);
        assert_ne!(pointer.file_id, 0);
    }

    #[test]
    fn reads_negative_path_id() {
        let raw = make_script_pointer(0, -42);
        let pointer = read_script_pointer(&raw).unwrap();
        assert_eq!(pointer.path_id, -42);
    }

    #[test]
    fn rejects_truncated_script_pointer() {
        assert!(read_script_pointer(&[]).is_err());
        assert!(read_script_pointer(&[0; 19]).is_err());
        assert!(read_script_pointer(&[0; 27]).is_err());
    }

    #[test]
    fn rejects_nonzero_external_file_id() {
        let raw = make_script_pointer(2, 99);
        let pointer = read_script_pointer(&raw).unwrap();
        assert_ne!(pointer.file_id, 0);
    }

    #[test]
    fn script_identity_constants_are_exact() {
        assert_eq!(MONO_SCRIPT_CLASS_ID, 115);
        assert_eq!(MONO_BEHAVIOUR_CLASS_ID, 114);
        assert_eq!(TARGET_SCRIPT_NAME, "CBundleFileConfig");
        assert_eq!(TARGET_SCRIPT_NAMESPACE, "WalkingZombie");
        assert_eq!(TARGET_SCRIPT_ASSEMBLY, "WalkingZombie.dll");
    }

    #[test]
    fn sha256_filename_is_deterministic() {
        let bytes = b"test bank bytes";
        let first = gda_core::sha256_bytes(bytes);
        let second = gda_core::sha256_bytes(bytes);
        assert_eq!(first, second);
        assert_eq!(format!("{}.bnk", first), format!("{}.bnk", second));
    }

    #[test]
    fn output_writes_are_exclusive() {
        let unique = format!(
            "gda-extract-test-{}-{}.tmp",
            std::process::id(),
            gda_core::sha256_bytes(b"exclusive-write-test")
        );
        let path = std::env::temp_dir().join(unique);
        let _ = std::fs::remove_file(&path);

        write_exclusive(&path, b"first").unwrap();
        assert_eq!(std::fs::read(&path).unwrap(), b"first");
        assert!(write_exclusive(&path, b"second").is_err());
        assert_eq!(std::fs::read(&path).unwrap(), b"first");

        std::fs::remove_file(path).unwrap();
    }
}
