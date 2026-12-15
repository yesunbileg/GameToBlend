use gda_core::AssetKey;
use gda_runtime::{
    correlate::{Binding, Lookup, Session},
    events::{Event, Evidence},
};
use serde_json::{json, Value};

fn key(file: &str, build: &str) -> AssetKey {
    AssetKey::new("demo", build, &"a".repeat(64), file, -9223372036854775807).unwrap()
}
fn lookup(id: Lookup<'_>) -> Option<Binding> {
    let name = match id {
        Lookup::Key(k) if k == &key("a", "v1") => "a",
        Lookup::Key(k) if k == &key("b", "v1") => "b",
        Lookup::Id(i) if i == "c".repeat(64) => "c",
        _ => return None,
    };
    Some(Binding {
        id: name.repeat(64),
        sha256: "d".repeat(64),
        category: if name == "c" { "audio" } else { "mesh" },
    })
}
fn feed(s: &mut Session, e: Value) -> Value {
    let e = serde_json::from_value(e).unwrap();
    serde_json::to_value(s.push(&Evidence { at_us: 1, event: e }, lookup).unwrap()).unwrap()
}
fn begin() -> Session {
    let mut s = Session::new("test", "demo", "v1");
    feed(
        &mut s,
        json!({"event":"start","game":"demo","build":"v1","session":"test"}),
    );
    s
}
fn load(handle: &str, member: &str) -> Value {
    json!({"event":"load","handle":handle,"key":key(member,"v1"),"sha256":"d".repeat(64)})
}
fn render(action: &str, handle: &str) -> Value {
    json!({"event":"render","action":action,"handle":handle})
}
#[test]
fn overlap_is_not_causation() {
    let mut s = begin();
    feed(&mut s, json!({"event":"action","id":"A"}));
    feed(&mut s, json!({"event":"action","id":"B"}));
    assert_eq!(feed(&mut s, load("tree", "a"))["status"], "LOADED");
    assert_eq!(
        feed(&mut s, render("unknown", "tree"))["status"],
        "UNRESOLVED"
    );
    let r = feed(&mut s, render("B", "tree"));
    assert_eq!(r["action"], "B");
    assert_eq!(r["status"], "OBSERVED");
    feed(&mut s, json!({"event":"end","action":"B"}));
    assert_eq!(feed(&mut s, render("B", "tree"))["status"], "UNRESOLVED");
}
#[test]
fn same_name_different_member() {
    let mut s = begin();
    feed(&mut s, load("tree1", "a"));
    feed(&mut s, load("tree2", "b"));
    feed(&mut s, json!({"event":"action","id":"enter"}));
    assert_eq!(feed(&mut s, render("enter", "tree2"))["id"], "b".repeat(64));
    assert_eq!(feed(&mut s, render("enter", "tree1"))["id"], "a".repeat(64));
}
#[test]
fn load_before_action_then_render() {
    let mut s = begin();
    feed(&mut s, load("old", "a"));
    feed(&mut s, json!({"event":"action","id":"enter"}));
    for _ in 0..2 {
        assert_eq!(feed(&mut s, render("enter", "old"))["status"], "OBSERVED");
    }
    feed(&mut s, json!({"event":"release","handle":"old"}));
    assert_eq!(feed(&mut s, render("enter", "old"))["status"], "UNRESOLVED");
}
#[test]
fn new_build_requires_recheck() {
    let mut s = begin();
    let mut e = load("h", "a");
    e["key"] = json!(key("a", "v2"));
    let fallback = |_| {
        Some(Binding {
            id: "a".repeat(64),
            sha256: "d".repeat(64),
            category: "mesh",
        })
    };
    let r = s
        .push(
            &Evidence {
                at_us: 1,
                event: serde_json::from_value(e).unwrap(),
            },
            fallback,
        )
        .unwrap();
    assert_eq!(r.status, "UNRESOLVED");
}
#[test]
fn duplicate_handle_and_tampered_content_fail_closed() {
    let mut s = begin();
    feed(&mut s, json!({"event":"action","id":"enter"}));
    feed(&mut s, load("h", "a"));
    assert_eq!(feed(&mut s, load("h", "b"))["status"], "UNRESOLVED");
    assert_eq!(feed(&mut s, render("enter", "h"))["status"], "UNRESOLVED");
    let mut e = load("tampered", "a");
    e["sha256"] = json!("e".repeat(64));
    assert_eq!(feed(&mut s, e)["status"], "UNRESOLVED");
    assert_eq!(
        feed(&mut s, render("enter", "tampered"))["status"],
        "UNRESOLVED"
    );
}
#[test]
fn opaque_audio_id_and_session_boundaries() {
    let mut s = begin();
    feed(
        &mut s,
        json!({"event":"bind","id":"c".repeat(64),"handle":"sound","sha256":"d".repeat(64)}),
    );
    feed(&mut s, json!({"event":"action","id":"enter"}));
    assert_eq!(
        feed(&mut s, render("enter", "sound"))["status"],
        "UNRESOLVED"
    );
    assert_eq!(
        feed(
            &mut s,
            json!({"event":"play","handle":"sound","action":"enter"})
        )["status"],
        "OBSERVED"
    );
    assert!(s
        .push(
            &Evidence {
                at_us: 0,
                event: Event::Finish {}
            },
            lookup
        )
        .is_err());
    feed(&mut s, json!({"event":"finish"}));
    assert!(s
        .push(
            &Evidence {
                at_us: 3,
                event: Event::Finish {}
            },
            lookup
        )
        .is_err());
    let mut s = begin();
    feed(&mut s, json!({"event":"action","id":"enter"}));
    assert_eq!(
        feed(
            &mut s,
            json!({"event":"play","handle":"sound","action":"enter"})
        )["status"],
        "UNRESOLVED"
    );
}

#[test]
fn session_can_always_finish_at_limit() {
    use gda_runtime::events::MAX_EVENTS;
    let mut s = begin();
    let action = Evidence {
        at_us: 1,
        event: Event::Action { id: "a".into() },
    };
    s.push(&action, lookup).unwrap();
    let e = Evidence {
        at_us: 2,
        event: Event::Request {
            action: "a".into(),
            request: "r".into(),
        },
    };
    for _ in 2..MAX_EVENTS - 1 {
        s.push(&e, lookup).unwrap();
    }
    assert!(s.push(&e, lookup).is_err());
    s.push(
        &Evidence {
            at_us: 3,
            event: Event::Finish {},
        },
        lookup,
    )
    .unwrap();
}
