use gda_core::{inspect_bank, sha256_bytes, AssetKey};
fn chunk(tag: &[u8; 4], data: &[u8]) -> Vec<u8> {
    let mut out = tag.to_vec();
    out.extend((data.len() as u32).to_le_bytes());
    out.extend(data);
    out
}
fn bank() -> Vec<u8> {
    let mut b = chunk(b"BKHD", &135u32.to_le_bytes());
    let mut idx = Vec::new();
    for v in [25u32, 0, 4] {
        idx.extend(v.to_le_bytes());
    }
    b.extend(chunk(b"DIDX", &idx));
    b.extend(chunk(b"DATA", b"test"));
    b
}
#[test]
fn exact_identity() {
    let k = AssetKey::new("g", "b", &"a".repeat(64), "file1", -1).unwrap();
    let j = AssetKey::new("g", "b", &"a".repeat(64), "file2", -1).unwrap();
    assert_ne!(k, j);
    assert!(AssetKey::new("g", "b", "invalid", "file1", 1).is_err());
}
#[test]
fn bank_media_bounds() {
    let b = bank();
    let r = inspect_bank(&b).unwrap();
    assert_eq!(r.media.len(), 1);
    assert_eq!(r.media[0].id, 25);
    assert_eq!(
        &b[r.media[0].offset..r.media[0].offset + r.media[0].length],
        b"test"
    );
    assert!(inspect_bank(&b[..b.len() - 1]).is_err());
}
#[test]
fn bank_no_media() {
    assert!(inspect_bank(&chunk(b"BKHD", &135u32.to_le_bytes()))
        .unwrap()
        .media
        .is_empty());
}
#[test]
fn sha256_known_vector() {
    assert_eq!(
        sha256_bytes(b"abc"),
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    );
}

#[test]
fn verifies_bank_media_from_manifest_and_rejects_corruption() {
    use gda_core::verify_audio_manifest;
    use serde_json::json;
    use std::fs;
    let dir = std::env::temp_dir().join(format!("gda-audio-test-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let b = bank();
    let bh = sha256_bytes(&b);
    let mh = sha256_bytes(b"test");
    let offset = inspect_bank(&b).unwrap().media[0].offset;
    fs::write(dir.join("a.bnk"), &b).unwrap();
    fs::write(dir.join("a.wem"), b"test").unwrap();
    let m = json!({"banks":[{"file":"a.bnk","sha256":bh,"media_count":1}],"media":[{"file":"a.wem","sha256":mh,"id":25,"offset":offset,"length":4,"bank_sha256":bh}]});
    assert_eq!(verify_audio_manifest(&dir, &m).unwrap().media, 1);
    fs::write(dir.join("a.wem"), b"fake").unwrap();
    assert!(verify_audio_manifest(&dir, &m).is_err());
    fs::remove_dir_all(dir).unwrap();
}
