use serde_json::{json, Value};
use std::{
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        static COUNT: AtomicUsize = AtomicUsize::new(0);
        let path = std::env::temp_dir().join(format!(
            "gdatb-placement-roster-{}-{}",
            std::process::id(),
            COUNT.fetch_add(1, Ordering::Relaxed),
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn run(&self, jobs: &[Value], placements: &[Value]) -> Output {
        let records = |rows: &[Value]| rows.iter().map(|r| format!("{r}\n")).collect::<String>();
        let j = self.0.join("jobs.jsonl");
        let p = self.0.join("placements.jsonl");
        fs::write(&j, records(jobs)).unwrap();
        fs::write(&p, records(placements)).unwrap();
        Command::new(env!("CARGO_BIN_EXE_game-direct-api"))
            .arg("placement-roster")
            .arg(j)
            .arg(p)
            .output()
            .unwrap()
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn job() -> Value {
    json!({
        "schema":"gdatb.job.v1","game_id":"wz2","build_id":"1".repeat(64),
        "variant_id":"a".repeat(64),"dependency_sha256":"b".repeat(64),
        "owner_id":"c".repeat(64),"renderer_id":"d".repeat(64),
        "source_sha256":"e".repeat(64),"mesh_id":"f".repeat(64),"slot":0,
        "encoding":"PNG","recipe_version":"object-local-material.2",
        "blender_version":"Blender 5.3.1","instances":2,
    })
}
fn placement(offset: usize, is_representative: bool) -> Value {
    let owner = if is_representative { "c" } else { "2" };
    let renderer = if is_representative { "d" } else { "3" };
    json!({
        "dependency_sha256":"b".repeat(64),"variant_id":"a".repeat(64),
        "owner_id":owner.repeat(64),"renderer_id":renderer.repeat(64),
        "representative_owner_id":"c".repeat(64),
        "offset":offset,"scene":"FixtureScene","slot":0,
        "scope":"OBJECT_LOCAL_REFERENCE_NOT_PLACED","runtime_verified":false,
        "status":"NOT_RUN_BUDGET","sha256":null,
        "transform":{"id":owner.repeat(64),"path_id":offset.to_string(),
            "position":[0,0,0],"rotation":[0,0,0,1],"scale":[1,1,1],"parents":[]}
    })
}
#[test]
fn one_export_unit_keeps_every_placement() {
    let fixture = Fixture::new();
    let j = [job()];
    let p = [placement(1, false), placement(2, true)];
    let o = fixture.run(&j, &p);
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    assert_eq!(fixture.run(&j, &p).stdout, o.stdout);
    let result: Value = serde_json::from_slice(&o.stdout).unwrap();
    assert_eq!(result["scope"], "offline_object_local_only");
    assert_eq!(result["runtime_verified"], false);
    assert_eq!(result["ready"], 0);
    assert_eq!(result["export_units"], 1);
    assert_eq!(result["placement_count"], 2);
    assert_eq!(result["alias_count"], 1);
    assert_eq!(result["variants"][0]["representative_line"], 2);
    assert_eq!(result["variants"][0]["placement_lines"], json!([1, 2]));
}

#[test]
fn inventory_mismatches_fail_closed() {
    let fixture = Fixture::new();
    let j = [job()];
    let a = placement(1, false);
    let b = placement(2, true);
    let mut wrong = a.clone();
    wrong["dependency_sha256"] = json!("4".repeat(64));
    for (rows, message) in [
        (vec![a.clone(), a.clone()], "duplicate placement"),
        (vec![wrong, b.clone()], "identity mismatch"),
        (vec![b], "placement count mismatch"),
    ] {
        let output = fixture.run(&j, &rows);
        assert!(!output.status.success());
        assert!(output.stdout.is_empty());
        assert!(String::from_utf8_lossy(&output.stderr).contains(message));
    }
}

#[test]
fn equivalent_visuals_cannot_creep_in_as_two_export_units() {
    let fixture = Fixture::new();
    let mut duplicate = job();
    duplicate["variant_id"] = json!("4".repeat(64));
    let output = fixture.run(&[job(), duplicate], &[placement(2, true)]);
    assert!(!output.status.success());
    assert!(String::from_utf8_lossy(&output.stderr).contains("duplicate export identity"));
}
