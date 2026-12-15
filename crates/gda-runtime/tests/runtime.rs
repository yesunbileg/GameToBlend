use gda_runtime::capture::{capture, scoped_opens, CaptureSpec};
use gda_runtime::events::parse_events;
use std::{fs, path::Path, time::Duration};

#[test]
fn prefetch_is_not_use() {
    let trace = r#"openat(AT_FDCWD, "/game/StreamingAssets/Bundles/prefetch", O_RDONLY) = 4
open("/private/unrelated.png", O_RDONLY) = 5"#;
    let report = scoped_opens(trace, Path::new("/game"));
    assert_eq!(report.opens.len(), 1);
    assert!(report.opens[0].opened);
    let json = serde_json::to_string(&report).unwrap();
    assert!(!json.contains("unrelated") && !json.contains("prefetch") && !json.contains("raw"));
}
#[test]
fn extensionless_player_data_is_file_only() {
    for name in [
        "level0",
        "level1",
        "globalgamemanagers",
        "Resources/unity_builtin_extra",
        "Resources/unity default resources",
    ] {
        let trace = format!("open(\"/game/mognol/{name}\", O_RDONLY) = 3");
        assert_eq!(
            scoped_opens(&trace, Path::new("/game")).opens.len(),
            1,
            "{name}"
        );
    }
}
#[test]
fn failed_open_is_not_load() {
    let r = scoped_opens(
        "open(\"/game/fail.wav\", O_RDONLY) = -1 ENOENT",
        Path::new("/game"),
    );
    assert!(!r.opens[0].opened);
}
#[test]
fn partial_trace_is_incomplete() {
    let r = scoped_opens(
        "11 open(\"/game/test.wav\", O_RDONLY <unfinished ...>\n11 <... open resumed> ) = 6",
        Path::new("/game"),
    );
    assert!(r.incomplete && r.opens.is_empty());
}

const EVENTS: &str = r#"{"at_us":0,"event":"start","session":"test","game":"demo","build":"v1"}
{"at_us":1,"event":"action","id":"enter"}
{"at_us":4,"event":"render","action":"enter","handle":"cached"}
{"at_us":7,"event":"finish"}"#;
#[test]
fn cached_use_without_open() {
    let e = parse_events(EVENTS, "test", "demo", "v1").unwrap();
    assert_eq!(e.len(), 4);
    for bad in [
        EVENTS.replace("test", "old"),
        EVENTS.replace("v1", "v2"),
        EVENTS.replace("at_us\":7", "at_us\":0"),
        EVENTS.replace("render", "guess"),
        EVENTS.replace("\"finish\"", "\"finish\",\"unexpected\":1"),
        EVENTS.replace("\"cached\"", "\"cached\",\"token\":\"secret\""),
        EVENTS.lines().take(3).collect::<Vec<_>>().join("\n"),
    ] {
        assert!(parse_events(&bad, "test", "demo", "v1").is_err());
    }
}
#[cfg(target_os = "linux")]
#[test]
fn capture_directory_is_private() {
    let root = tempfile::tempdir().unwrap();
    let spec = CaptureSpec {
        root: root.path(),
        game: "demo",
        build: "v1",
        timeout: Duration::from_secs(4),
        command: vec![
            "/bin/sh".into(),
            "-c".into(),
            r#"test "$(stat -c %a "${GDATB_EVENTS%/*}")" = 700"#.into(),
        ],
    };
    capture(&spec).unwrap();
}
#[cfg(target_os = "linux")]
#[test]
fn provider_cannot_replace_capture_output() {
    let root = tempfile::tempdir().unwrap();
    let spec = CaptureSpec {
        root: root.path(),
        game: "demo",
        build: "v1",
        timeout: Duration::from_secs(4),
        command: vec![
            "/bin/sh".into(),
            "-c".into(),
            r#"ln -sf /dev/null "$GDATB_EVENTS""#.into(),
        ],
    };
    assert!(capture(&spec).is_err());
}
#[cfg(target_os = "linux")]
#[test]
fn unattended_and_file_only() {
    let root = tempfile::tempdir().unwrap();
    fs::write(root.path().join("prefetch.wav"), b"ignored").unwrap();
    let mut spec = CaptureSpec {
        root: root.path(),
        game: "demo",
        build: "v1",
        timeout: Duration::from_secs(4),
        command: vec![
            "/bin/cat".into(),
            root.path().join("prefetch.wav").into_os_string(),
        ],
    };
    let report = capture(&spec).unwrap();
    assert_eq!(report.trace.opens.len(), 1);
    assert!(report.events.is_empty());
    spec.command=vec!["/bin/sh".into(),"-c".into(),r#"printf '{"event":"start","at_us":0,"session":"%s","game":"demo","build":"v1"}\n{"event":"finish","at_us":1}\n' "$GDATB_SESSION" > "$GDATB_EVENTS""#.into()];
    assert_eq!(capture(&spec).unwrap().events.len(), 2);
    spec.command = vec!["/bin/false".into()];
    assert!(capture(&spec).is_err());
    spec.command = vec!["/bin/sleep".into(), "10".into()];
    spec.timeout = Duration::from_millis(100);
    let start = std::time::Instant::now();
    assert!(capture(&spec).is_err());
    assert!(start.elapsed() < Duration::from_secs(3));
}
