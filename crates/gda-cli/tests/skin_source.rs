use std::{env, path::Path, process::Command};

fn report(source: &Path, profile: &str, bits: bool) -> std::process::Output {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_game-direct-api"));
    cmd.arg("skin-source").arg(source).arg(profile);
    if bits {
        cmd.arg("--bits");
    }
    cmd.output().unwrap()
}

#[test]
fn unsupported_profile_is_rejected_before_reading_input() {
    let o = report(Path::new("unused-do-not-read"), "invented-profile", false);
    assert!(!o.status.success());
    assert!(o.stdout.is_empty());
    let msg = String::from_utf8(o.stderr).unwrap();
    assert!(msg.contains("unsupported skin-source profile"), "{msg}");
}

#[test]
fn known_profile_requires_actual_source() {
    let o = report(
        Path::new("missing-gdatb-source-fixture"),
        "genericman-a",
        false,
    );
    assert!(!o.status.success());
    assert!(o.stdout.is_empty());
    let msg = String::from_utf8(o.stderr).unwrap();
    assert!(msg.contains("resolve skin-source root"), "{msg}");
}

#[test]
#[ignore = "requires the authorized pinned Source; set GDATB_TEST_SOURCE"]
fn selected_serialized_skin_has_exact_provenance_and_arrays() {
    let source = env::var_os("GDATB_TEST_SOURCE").expect("GDATB_TEST_SOURCE");
    for (profile, path_id, hash, verts, binds, used) in [
        (
            "ruby-springfield",
            "405341088720657556",
            "0cd9aae9184f0662c6f0cba443de93262deaca758b35cdcc4ab0240c891dbead",
            7367,
            25,
            25,
        ),
        (
            "genericman-a",
            "3547654836310425599",
            "589e78bccfb334481ef80da33f4fcb2f44b189c8a20c11a1cd3d2a02bca8d38f",
            3315,
            26,
            25,
        ),
    ] {
        let o = report(Path::new(&source), profile, true);
        assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
        let j: serde_json::Value = serde_json::from_slice(&o.stdout).unwrap();
        assert_eq!(j["schema"], "gdatb.skin-source.v1");
        assert_eq!(j["source"]["path_id"], path_id);
        assert_eq!(j["source"]["object_sha256"], hash);
        assert_eq!(j["source"]["class"], 43);
        assert_eq!(j["ready"], false);
        assert_eq!(j["runtime_verified"], false);
        assert_eq!(j["vertex_count"], verts);
        assert_eq!(j["bind_count"], binds);
        assert_eq!(j["weighted_joint_count"], used);
        assert_eq!(j["raw"]["vertices"].as_array().unwrap().len(), verts);
        assert_eq!(
            j["raw"]["inverse_binds_bits"].as_array().unwrap().len(),
            binds
        );
        assert!(j["raw"]["vertices"]
            .as_array()
            .unwrap()
            .iter()
            .all(|v| v["weights_bits"].as_array().unwrap().len() == 4
                && v["joint_indices"].as_array().unwrap().len() == 4));
    }
}
