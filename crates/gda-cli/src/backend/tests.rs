use super::graph::follow;
use super::scene::is_scene;
use super::*;

#[test]
fn scene_members_are_not_shared_asset_libraries() {
    assert!(is_scene("level0"));
    assert!(is_scene("BuildPlayer-Town"));
    assert!(!is_scene("BuildPlayer-Town.sharedAssets"));
    assert!(!is_scene("level0.assets"));
}

#[test]
fn no_payload_is_not_a_successful_download() {
    assert_eq!(http::binary(&[], None).code, 422);
    assert_eq!(http::binary(b"x", Some("wrong")).code, 409);
    assert_eq!(http::binary(b"x", Some(&sha256_bytes(b"x"))).code, 200);
}

#[test]
fn digest_mismatch_and_missing_source_hold() {
    let root = std::env::temp_dir().join(format!("gda-index-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let path = root.join("file");
    fs::write(&path, b"good").unwrap();
    let sha = sha256_bytes(b"good");
    assert_eq!(verified(&root, "file", 4, &sha).unwrap(), b"good");
    fs::write(&path, b"evil").unwrap();
    assert!(verified(&root, "file", 4, &sha).is_err());
    assert!(verified(&root, "file", 3, &sha).is_err());
    assert!(verified(&root, "missing", 4, &sha).is_err());
    assert!(verified(&root, "../file", 4, &sha).is_err());
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn stable_ids_distinguish_signed_paths_members_and_media() {
    let hash = "b".repeat(64);
    let a = AssetKey::new(GAME, "v1", &hash, "member", -8).unwrap();
    let b = AssetKey::new(GAME, "v1", &hash, "member", 8).unwrap();
    let c = AssetKey::new(GAME, "v1", &hash, "other", -8).unwrap();
    let d = AssetKey::new(GAME, "v2", &hash, "member", -8).unwrap();
    let id = asset_id(&a, None);
    assert_eq!(id, asset_id(&a, None));
    for k in [b, c, d] {
        assert_ne!(id, asset_id(&k, None));
    }
    assert_ne!(id, asset_id(&a, Some(1)));
    assert_ne!(asset_id(&a, Some(1)), asset_id(&a, Some(2)));
}

#[test]
fn dependency_walk_stays_in_subtree() {
    assert!(follow(4, "game_object"));
    assert!(follow(4, "children[1]"));
    assert!(follow(1, "m_Component"));
    assert!(follow(21, "textures[0].texture"));
    assert!(follow(23, "materials[0]"));
    assert!(!follow(4, "father"));
    assert!(!follow(23, "game_object"));
    assert!(!follow(114, "m_GameObject"));
    assert!(!follow(137, "root_bone"));
}

#[test]
fn streamed_bytes_require_the_exact_source_and_range() {
    let mut lib = Library::default();
    let file = resolver::FileIdentity {
        source: "assets/base".into(),
        container: "CAB-a".into(),
    };
    lib.resources
        .insert(("assets/base".into(), "a.resS".into()), b"0102".to_vec());
    assert_eq!(
        lib.resource(&file, "archive:/CAB-a/a.resS", 1, 2).unwrap(),
        b"10"
    );
    assert!(lib.resource(&file, "archive:/CAB-b/a.resS", 1, 2).is_err());
    assert!(lib.resource(&file, "archive:/CAB-a/a.resS", 3, 2).is_err());
    assert!(lib.resource(&file, "../a.resS", 0, 2).is_err());
    assert!(lib.resource(&file, "a.resS", 0, 2).is_err());
}

#[test]
fn browser_origin_or_nonlocal_host_rejected() {
    assert!(http::local_request(
        "127.0.0.1:8900",
        ["127.0.0.1:8900"],
        false
    ));
    assert!(!http::local_request(
        "127.0.0.1:8900",
        ["localhost:8900"],
        false
    ));
    assert!(!http::local_request(
        "127.0.0.1:8900",
        ["127.0.0.1:8900"],
        true
    ));
    assert!(!http::local_request(
        "127.0.0.1:8900",
        ["127.0.0.1:8900", "other"],
        false
    ));
}

#[test]
#[ignore = "requires the pinned local Source files in GDATB_TEST_SOURCE"]
fn pinned_bc7_texels_match_independent_decoder() -> Result<()> {
    let root = std::env::var_os("GDATB_TEST_SOURCE").context("set GDATB_TEST_SOURCE")?;
    let lib = Library::open(Path::new(&root))?;
    let mut pairs = Vec::new();
    for asset in lib.assets.values().filter(|a| a.category == "texture") {
        let t = gda_unity::texture::parse(lib.raw(asset)?)?;
        if t.format == 25 {
            let payload = lib.payload(asset)?;
            let rgba = gda_unity::decode::texture_rgba(&t, payload)?;
            pairs.push(sha256_bytes(payload) + &sha256_bytes(&rgba));
        }
    }
    // Reference: Pillow BCN 7 on the top mip in stored row order. Bind each
    // RGBA digest to its original full payload, including lower mip levels.
    pairs.sort_unstable();
    assert_eq!(pairs.len(), 48);
    assert_eq!(
        sha256_bytes(pairs.concat().as_bytes()),
        "ea98e0804cf62e38d5010d89674bb79eb39d246b2519a3352abe788f063088ea"
    );
    Ok(())
}

#[test]
#[ignore = "requires the pinned local Source files in GDATB_TEST_SOURCE"]
fn pinned_scene_selections() -> Result<()> {
    let root = std::env::var_os("GDATB_TEST_SOURCE").context("set GDATB_TEST_SOURCE")?;
    let lib = Library::open(Path::new(&root))?;
    assert_eq!((lib.scenes.len(), lib.instances.len()), (50, 117268));
    assert_eq!(
        (
            lib.counts["prefab"],
            lib.counts["model"],
            lib.counts["audio"]
        ),
        (2655, 2661, 465)
    );
    let mut unresolved = BTreeMap::new();
    let mut truncated = 0;
    let mut placements = 0;
    let mut active = 0;
    let mut linked_raw = std::collections::HashSet::new();
    for material in lib.assets.values().filter(|a| a.category == "material") {
        let selection = lib.selection(material)?;
        for node in selection["objects"].as_array().unwrap() {
            if !matches!(node["class_id"].as_i64(), Some(48 | 89)) {
                continue;
            }
            let id = node["id"].as_str().unwrap();
            let asset = lib
                .asset(id)
                .context("material dependency has no raw entry")?;
            assert!(selection["linked"]
                .as_array()
                .unwrap()
                .iter()
                .any(|a| a["id"] == id));
            if linked_raw.insert(id.to_owned()) {
                assert_eq!(sha256_bytes(lib.raw(asset)?), asset.sha256);
            }
        }
    }
    eprintln!(
        "{} distinct material shader and cubemap byte ranges",
        linked_raw.len()
    );
    for asset in lib.instances.values() {
        let selection = lib.selection(asset)?;
        if selection["truncated"] == true {
            truncated += 1;
        }
        for item in selection["unresolved"].as_array().unwrap() {
            *unresolved
                .entry(item["reason"].to_string())
                .or_insert(0usize) += 1;
        }
        for obj in selection["objects"].as_array().unwrap() {
            if let Some(v) = obj["initial_hierarchy"]["active_in_hierarchy"].as_bool() {
                placements += 1;
                active += usize::from(v);
            }
        }
    }
    eprintln!("{} renderer owners, {placements} transform chains, {active} active, {truncated} truncated, unresolved {unresolved:?}",lib.instances.len());
    assert_eq!(truncated, 0);
    assert_eq!(placements, lib.instances.len());
    assert!(unresolved.is_empty());
    Ok(())
}
