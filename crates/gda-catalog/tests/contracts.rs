use gda_catalog::Catalog;
use gda_core::AssetKey;
#[test]
fn exact_keys_idempotent() {
    let mut c = Catalog::memory().unwrap();
    let a = AssetKey::new("g", "b", &"a".repeat(64), "file1", 1).unwrap();
    let b = AssetKey::new("g", "b", &"a".repeat(64), "file2", 1).unwrap();
    c.put(&a, "Mesh", Some("same")).unwrap();
    c.put(&b, "Mesh", Some("same")).unwrap();
    c.put(&a, "Mesh", Some("same")).unwrap();
    assert_eq!(c.count().unwrap(), 2);
}
#[test]
fn source_alias_and_revert() {
    let mut c = Catalog::memory().unwrap();
    let a = "a".repeat(64);
    let b = "b".repeat(64);
    let k = AssetKey::new("g", "b", &a, "file1", 1).unwrap();
    c.source("g", "b", "a", &a, 10).unwrap();
    c.source("g", "b", "b", &a, 10).unwrap();
    c.put(&k, "Mesh", None).unwrap();
    c.source("g", "b", "a", &b, 10).unwrap();
    assert!(!c.stale(&k).unwrap());
    c.source("g", "b", "b", &b, 10).unwrap();
    assert!(c.stale(&k).unwrap());
    c.source("g", "b", "a", &a, 10).unwrap();
    assert!(!c.stale(&k).unwrap());
}

#[test]
fn invalid_inventory_rolls_back_whole_batch() {
    use serde_json::json;
    use std::io::Cursor;
    let mut c = Catalog::memory().unwrap();
    let h = "a".repeat(64);
    let m = json!({"files":[{"path":"mognol/base","sha256":h,"size":10}]});
    let rows=b"{\"source\":\"base\",\"container\":\"file\",\"path_id\":-1,\"type\":\"Mesh\",\"name\":null}\nnot json\n";
    assert!(c
        .import_inventory(&m, Cursor::new(rows), "g", "b", "mognol/")
        .is_err());
    assert_eq!(c.count().unwrap(), 0);
}
