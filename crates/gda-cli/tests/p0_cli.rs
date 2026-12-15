//! Black-box CLI tests. All provider messages here are synthetic, including
//! those sent to the optional backend running against the pinned local files.
use serde_json::{json, Value};
use std::{
    fs::{self, OpenOptions},
    io::{BufRead, BufReader, Read, Write},
    net::TcpStream,
    path::PathBuf,
    process::{Child, Command, Output, Stdio},
    sync::{
        atomic::{AtomicUsize, Ordering},
        mpsc,
    },
    time::Duration,
};

const EXE: &str = env!("CARGO_BIN_EXE_game-direct-api");
const INSPECT: &[&str] = &["qa", "fixture", "v1"];

struct Input(PathBuf);
impl Drop for Input {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}
fn invoke(cmd: &str, data: &str, args: &[&str]) -> Output {
    static SEQ: AtomicUsize = AtomicUsize::new(0);
    let path = std::env::temp_dir().join(format!(
        "gdatb-p0-{}-{}.json",
        std::process::id(),
        SEQ.fetch_add(1, Ordering::Relaxed)
    ));
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&path)
        .unwrap();
    let input = Input(path);
    file.write_all(data.as_bytes()).unwrap();
    drop(file);
    let output = Command::new(EXE)
        .arg(cmd)
        .arg(&input.0)
        .args(args)
        .output()
        .unwrap();
    assert_eq!(fs::read(&input.0).unwrap(), data.as_bytes());
    output
}
fn success(output: Output) -> Value {
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    serde_json::from_slice(&output.stdout).unwrap()
}
fn rejected(output: Output) {
    assert_eq!(output.status.code(), Some(2));
    assert!(output.stdout.is_empty());
    assert!(!output.stderr.is_empty());
}

#[test]
fn accelerated_timeline_is_reproducible_but_never_engine_evidence() {
    let mut plan = json!({
        "game":"fixture","build":"v1","initial":"lobby","until_us":86_400_000_000u64,
        "states":[{"id":"lobby","next":{"to":"day","after_us":3_600_000_000u64}},
            {"id":"day","assets":["a".repeat(64)]}]
    });
    let simulate = |p: &Value| invoke("simulate", &p.to_string(), &[]);
    let first = simulate(&plan);
    let repeat = simulate(&plan);
    assert!(repeat.status.success());
    assert_eq!(first.stdout, repeat.stdout);
    let output = success(first);
    assert_eq!(output["mode"], "simulated");
    assert_eq!(output["source_checked"], false);
    assert_eq!(output["runtime_observed"], false);
    assert_eq!(output["final_state"], "day");
    assert_eq!(
        output["timeline"],
        json!([{"at_us":0,"state":"lobby"},{"at_us":3_600_000_000u64,"state":"day"}])
    );
    assert_eq!(output["candidate_ids"], json!(["a".repeat(64)]));
    rejected(invoke("inspect-events", &output.to_string(), INSPECT));
    plan["states"][0]["next"]["to"] = json!("absent");
    rejected(simulate(&plan));
}

#[test]
fn material_change_and_missing_evidence_are_not_the_same() {
    let side = json!({"game":"wz2","build":"b".repeat(64),"renderer_id":"a".repeat(64),
        "slots":[{"slot":0,"material_id":"c".repeat(64),"colors":[{"property":"_Color","rgba":[1,1,1,1]}]}]});
    let mut pair = json!({"schema":"gdatb.materials.v1","provenance":"fixture",
        "session":"qa","frame":9,"authored":side,"observed":side});
    let compare = |p: &Value| invoke("compare-materials", &p.to_string(), &[]);
    assert_eq!(success(compare(&pair))["status"], "UNCHANGED");
    pair["observed"]["slots"][0]["colors"][0]["rgba"] = json!([0, 0, 0, 1]);
    let patch = success(compare(&pair));
    assert_eq!(patch["status"], "CHANGED");
    assert_eq!(patch["provenance"], "fixture");
    assert_eq!(patch["verified_runtime"], false);
    pair["observed"]["slots"] = json!([]);
    assert_eq!(success(compare(&pair))["status"], "UNKNOWN");
    pair["observed"]["renderer_id"] = json!("d".repeat(64));
    rejected(compare(&pair));
}

#[test]
fn inspection_checks_session_and_preserves_source_uncertainty() {
    let rows = [
        json!({"at_us":0,"event":"start","session":"qa","game":"fixture","build":"v1"}),
        json!({"at_us":1,"event":"action","id":"enter"}),
        json!({"at_us":2,"event":"request","action":"enter","request":"plant"}),
        json!({"at_us":3,"event":"bind","handle":"h","id":"a".repeat(64),"sha256":"d".repeat(64)}),
        json!({"at_us":4,"event":"render","action":"enter","handle":"h"}),
        json!({"at_us":5,"event":"end","action":"enter"}),
        json!({"at_us":6,"event":"finish"}),
    ];
    let raw = rows
        .iter()
        .map(Value::to_string)
        .collect::<Vec<_>>()
        .join("\n");
    let marked = raw
        .lines()
        .map(|line| format!("diagnostic\nGDATB_EVENT_V1 {line}\n"))
        .collect::<String>();
    let report = success(invoke("inspect-events", &raw, INSPECT));
    assert_eq!(report, success(invoke("inspect-events", &marked, INSPECT)));
    assert_eq!(report["mode"], "provider_reported");
    assert_eq!(report["source_checked"], false);
    assert_eq!(report["event_count"], 7);
    let discovery = &report["discovery"];
    assert_eq!(discovery["stock_runtime_verified"], false);
    assert_eq!(discovery["assets"], json!({}));
    let counts = &discovery["counts"];
    for (key, expected) in [
        ("requested", 1),
        ("uses", 1),
        ("resolved", 0),
        ("observed", 0),
        ("unresolved", 2),
    ] {
        assert_eq!(counts[key], expected, "{key}");
    }
    for args in [
        ["other", "fixture", "v1"],
        ["qa", "other", "v1"],
        ["qa", "fixture", "v2"],
    ] {
        rejected(invoke("inspect-events", &raw, &args));
    }
    rejected(invoke("inspect-events", "asset loaded: plant\n", INSPECT));
}

struct Server(Child);
impl Drop for Server {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}
fn request(host: &str, route: &str, body: Option<&Value>) -> (String, Vec<u8>) {
    let method = if body.is_some() { "POST" } else { "GET" };
    let body = body.map(Value::to_string).unwrap_or_default();
    let mut stream =
        TcpStream::connect_timeout(&host.parse().unwrap(), Duration::from_secs(5)).unwrap();
    stream
        .set_read_timeout(Some(Duration::from_secs(10)))
        .unwrap();
    stream
        .set_write_timeout(Some(Duration::from_secs(5)))
        .unwrap();
    write!(stream,"{method} /v1/{route} HTTP/1.1\r\nHost: {host}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",body.len()).unwrap();
    let mut bytes = vec![];
    stream.read_to_end(&mut bytes).unwrap();
    let index = bytes.windows(4).position(|w| w == b"\r\n\r\n").unwrap();
    let headers = std::str::from_utf8(&bytes[..index]).unwrap().to_owned();
    assert!(headers.starts_with("HTTP/1.1 200 "), "{headers}");
    (headers, bytes.split_off(index + 4))
}

#[test]
#[ignore = "requires pinned GDATB_TEST_SOURCE, loopback, and about 3 GiB of RAM; synthetic events only"]
fn pinned_backend_uses_verified_ids_without_inventing_gameplay() {
    let root = std::env::var_os("GDATB_TEST_SOURCE").expect("set GDATB_TEST_SOURCE");
    let mut server = Server(
        Command::new(EXE)
            .arg("backend")
            .arg(root)
            .stdout(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    let stdout = server.0.stdout.take().unwrap();
    let (tx, rx) = mpsc::channel();
    let worker = std::thread::spawn(move || {
        let _ = tx.send(BufReader::new(stdout).lines().next());
    });
    let line = rx
        .recv_timeout(Duration::from_secs(300))
        .unwrap()
        .expect("backend exited")
        .unwrap();
    worker.join().unwrap();
    let hello: Value = serde_json::from_str(&line).unwrap();
    let host = hello["url"]
        .as_str()
        .unwrap()
        .strip_prefix("http://")
        .unwrap()
        .strip_suffix("/v1")
        .unwrap();
    assert!(host.starts_with("127.0.0.1:"));
    let query = |route: &str, body: Option<&Value>| -> Value {
        serde_json::from_slice(&request(host, route, body).1).unwrap()
    };
    let status = query("status", None);
    assert_eq!(status["provider_active"], false);
    let results = query("assets?type=mesh&limit=1", None);
    let mesh = &results["items"][0];
    let id = mesh["id"].as_str().unwrap();
    let sha = mesh["sha256"].as_str().unwrap();
    let send = |event: Value| query("events/qa", Some(&event));
    send(
        json!({"at_us":0,"event":"start","session":"qa","game":status["game"],"build":status["build"]}),
    );
    assert_eq!(query("status", None)["provider_active"], true);
    send(json!({"at_us":1,"event":"action","id":"enter"}));
    let bound = send(json!({"at_us":2,"event":"bind","id":id,"handle":"h","sha256":sha}));
    assert_eq!(bound["receipt"]["status"], "LOADED");
    assert!(bound.get("selection").is_none());
    let used = send(json!({"at_us":3,"event":"render","action":"enter","handle":"h"}));
    assert_eq!(used["receipt"]["status"], "OBSERVED");
    assert_eq!(used["selection"]["root"]["id"], id);
    assert_eq!(used["selection"], query(&format!("assets/{id}"), None));
    let (headers, bytes) = request(host, &format!("assets/{id}/raw"), None);
    assert_eq!(gda_core::sha256_bytes(&bytes), sha);
    assert!(headers
        .lines()
        .any(|line| line == format!("X-Content-SHA256: {sha}")));
    let repeated = send(json!({"at_us":4,"event":"render","action":"enter","handle":"h"}));
    assert!(repeated.get("selection").is_none());
    let end = send(json!({"at_us":5,"event":"end","action":"enter"}));
    assert_eq!(end["summary"]["observed"], json!([id]));
    let finish = send(json!({"at_us":6,"event":"finish"}));
    assert_eq!(finish["incomplete_actions"], 0);
    let discovery = &finish["discovery"];
    assert_eq!(discovery["stock_runtime_verified"], false);
    assert_eq!(discovery["evidence"], "PROVIDER_REPORTED");
    let counts = &discovery["counts"];
    assert_eq!(counts["events"], 7);
    assert_eq!(counts["resolved"], 1);
    assert_eq!(counts["observed"], 2);
    assert_eq!(counts["unresolved"], 0);
    assert_eq!(query("status", None)["provider_active"], false);
}
