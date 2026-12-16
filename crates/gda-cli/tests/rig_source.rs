//! Opt-in player evidence is separate from the synthetic gates.
use serde_json::Value;
use std::{env, process::Command};

#[test]
fn unknown_rig_never_falls_back_to_a_named_neighbor() {
    let out = Command::new(env!("CARGO_BIN_EXE_game-direct-api"))
        .args(["rig-source", "missing-player", "Ruby"])
        .output()
        .unwrap();
    assert!(!out.status.success() && out.stdout.is_empty());
    assert!(String::from_utf8_lossy(&out.stderr).contains("unsupported rig-source profile"));
}

fn run(profile: &str) -> Value {
    let out = Command::new(env!("CARGO_BIN_EXE_game-direct-api"))
        .arg("rig-source")
        .arg(env::var_os("GDATB_TEST_SOURCE").expect("select authorized Source"))
        .arg(profile)
        .output()
        .unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}

#[test]
#[ignore = "requires pinned GDATB_TEST_SOURCE"]
fn four_ordered_rigs_and_two_exact_authored_takes() {
    let result = run("all");
    let rows = result.as_array().unwrap();
    assert_eq!(rows.len(), 4);
    for (i, (owner, rid, n, b, d, m, positions, lanes, times)) in [
        ("2401", "21364", 7367, 25, 2817, 7, vec![8], 294, 84),
        (
            "-750620414108137809",
            "6078151150677369583",
            3315,
            26,
            414,
            7,
            vec![8],
            294,
            84,
        ),
        (
            "1947668777166322497",
            "4288727846603495043",
            5331,
            25,
            0,
            0,
            vec![8],
            294,
            84,
        ),
        (
            "-8860596164607388248",
            "3697294442300071851",
            4217,
            10,
            0,
            0,
            vec![1, 2],
            110,
            31,
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let r = &rows[i];
        assert_eq!(r["schema"], "gdatb.rig.v1");
        assert_eq!(r["root"]["path_id"], owner);
        assert_eq!(r["renderer"]["path_id"], rid);
        assert_eq!(r["joint_ids"].as_array().unwrap().len(), b);
        assert_eq!(r["skin"]["vertex_records"].as_array().unwrap().len(), n);
        assert_eq!(r["skin"]["inverse_binds"].as_array().unwrap().len(), b);
        assert_eq!(r["morphs"]["deltas"].as_array().unwrap().len(), d);
        assert_eq!(r["morphs"]["channels"].as_array().unwrap().len(), m);
        assert_eq!(
            r["clip"]["controller_positions"],
            serde_json::json!(positions)
        );
        assert_eq!(r["clip"]["samples"].as_array().unwrap().len(), times);
        assert_eq!(r["clip"]["samples"][0].as_array().unwrap().len(), lanes);
        let surfaces = r["surfaces"].as_array().unwrap();
        assert_eq!(surfaces.len(), [4, 3, 2, 1][i]);
        assert_eq!(surfaces[0]["renderer"]["id"], r["renderer_id"]);
        assert_eq!(surfaces[0]["mesh"]["id"], r["mesh_id"]);
        assert_eq!(
            surfaces
                .iter()
                .map(|s| s["positions"].as_array().unwrap().len())
                .sum::<usize>(),
            [8232, 3848, 5573, 4217][i]
        );
        assert_eq!(r["images"].as_object().unwrap().len(), [3, 1, 2, 3][i]);
        assert_eq!(r["runtime_verified"], false);
        assert_eq!(r["ready"], false);
    }
    assert_eq!(rows[0]["shape_weights"], serde_json::json!(vec![0.0; 7]));
    assert_eq!(rows[1]["shape_weights"], serde_json::json!([]));
}

#[test]
#[ignore = "requires pinned GDATB_TEST_SOURCE"]
fn coverage_keeps_all_avatars_and_clips_distinct() {
    let report = run("census");
    assert_eq!(report["unresolved_avatar_references"], 0);
    for (k, n) in [("avatars", 555), ("clips", 2538)] {
        assert_eq!(
            report[k]
                .as_array()
                .unwrap()
                .iter()
                .filter(|r| r["reviewed_profiles"]
                    .as_array()
                    .is_some_and(|p| !p.is_empty()))
                .count(),
            if k == "avatars" { 4 } else { 2 }
        );
        let rows = report[k].as_array().unwrap();
        assert_eq!(rows.len(), n);
        let ids: std::collections::HashSet<_> =
            rows.iter().map(|r| r["id"].as_str().unwrap()).collect();
        assert_eq!(ids.len(), n);
        assert!(rows
            .iter()
            .all(|r| r["reason"].as_str().is_some_and(|s| !s.is_empty()) && r["ready"] == false));
    }
}

#[test]
#[ignore = "requires pinned GDATB_TEST_SOURCE"]
fn discovery_accounts_for_all_typed_controllers_and_owner_links() {
    let r = run("discovery-v2");
    assert_eq!(r["schema"], "gdatb.rig-census.v2");
    assert_eq!(r["runtime_verified"], false);
    for (key, n) in [
        ("avatars", 555),
        ("clips", 2538),
        ("controllers", 609),
        ("animators", 6802),
    ] {
        let entries = r[key].as_array().unwrap();
        let ids: std::collections::HashSet<_> =
            entries.iter().map(|x| x["id"].as_str().unwrap()).collect();
        assert_eq!(entries.len(), n);
        assert_eq!(ids.len(), n);
        for item in entries {
            assert!(item["reason"].as_str().is_some_and(|s| !s.is_empty()));
            assert!(item["path_id"].as_str().unwrap().parse::<i64>().is_ok());
            assert_ne!(item["ready"], true);
        }
    }
    let candidates = r["candidates"].as_array().unwrap();
    assert_eq!(candidates.len(), 8898);
    let reviewed = candidates
        .iter()
        .filter(|v| !v["reviewed_profile"].is_null())
        .collect::<Vec<_>>();
    assert_eq!(reviewed.len(), 4);
    let worm = reviewed
        .iter()
        .find(|v| v["reviewed_profile"] == "worm")
        .unwrap();
    assert_eq!(worm["positions"], serde_json::json!([1, 2]));
    assert_eq!(worm["bindings"], 33);
    assert_eq!(worm["joints"], 10);
}
#[test]
#[ignore = "requires pinned GDATB_TEST_SOURCE"]
fn all_local_takes_keep_exact_original_slots_and_placement_transform() {
    let report = run("takes-v2");
    let rows = report.as_array().unwrap();
    assert!(rows.len() > 4);
    let mut renderers = std::collections::HashSet::new();
    let mut clips = std::collections::HashSet::new();
    for (i, row) in rows.iter().enumerate() {
        let renderer = row["renderer_id"].as_str().unwrap();
        assert!(renderers.insert(renderer));
        if i >= 4 {
            assert_eq!(row["profile"], format!("actor-{}", &renderer[..24]));
            assert_eq!(row["animator_transform_id"], row["placement_root"]["id"]);
        }
        assert_eq!(row["placement_root"]["id"], row["nodes"][0]["id"]);
        assert_eq!(row["renderer_owner"]["id"], row["owner_id"]);
        let mut used = std::collections::HashSet::new();
        for motion in
            std::iter::once(&row["clip"]).chain(row["additional_clips"].as_array().unwrap())
        {
            let key = motion["source"]["id"].as_str().unwrap();
            assert!(used.insert(key));
            clips.insert(key);
            assert_eq!(
                motion["controller_positions"],
                serde_json::json!(row["clip_ids"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .enumerate()
                    .filter_map(|(i, k)| (k == key).then_some(i))
                    .collect::<Vec<_>>())
            );
            assert_eq!(
                motion["times"].as_array().unwrap().last().unwrap(),
                &motion["stop"]
            );
            assert_eq!(motion["loop_replayed"], false);
        }
    }
    assert!(clips.len() > 2);
}
