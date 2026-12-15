//! Owned, offline example: cargo run --locked -q -p gda-runtime --example provider_fixture
//! Redirect stdout to a log. This tiny Rust host reads its own prefab and
//! creates an in-memory instance. It never starts a game or renderer.
//! A reader without the matching fixture catalog MUST leave this key unresolved.
//! The test supplies that catalog separately; these are not stock game events.
use anyhow::{ensure, Result};
use gda_core::{sha256_bytes, AssetKey};
use gda_runtime::events::{Event, Evidence};
use serde::Deserialize;
use std::io::{Read, Write};
use std::path::Path;
use std::time::Instant;

const BEACON: &[u8] = include_bytes!("provider_beacon.json");
const SESSION: &str = "fixture-run";
const GAME: &str = "fixture";
const BUILD: &str = "fixture-v1";

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Beacon {
    name: String,
    position: [i32; 3],
}

fn run(mut out: impl Write) -> Result<()> {
    let start = Instant::now();
    let mut emit = |event| -> Result<()> {
        let e = Evidence {
            at_us: start.elapsed().as_micros().try_into()?,
            event,
        };
        writeln!(out, "GDATB_EVENT_V1 {}", serde_json::to_string(&e)?)?;
        Ok(())
    };
    emit(Event::Start {
        session: SESSION.into(),
        game: GAME.into(),
        build: BUILD.into(),
    })?;
    emit(Event::Action { id: "spawn".into() })?;

    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/provider_beacon.json");
    ensure!(
        path.symlink_metadata()?.is_file(),
        "expected a regular fixture file"
    );
    let mut bytes = Vec::new();
    std::fs::File::open(path)?
        .take(BEACON.len() as u64 + 1)
        .read_to_end(&mut bytes)?;
    ensure!(bytes.as_slice() == BEACON, "fixture changed since build");
    let prefab: Beacon = serde_json::from_slice(&bytes)?;
    let sha256 = sha256_bytes(&bytes);
    emit(Event::Load {
        handle: "beacon".into(),
        key: AssetKey::new(GAME, BUILD, &sha256, "provider_beacon.json", 1)?,
        sha256,
    })?;

    let mut instance = prefab.clone();
    instance.position[0] = instance.position[0]
        .checked_add(1)
        .ok_or_else(|| anyhow::anyhow!("position overflow"))?;
    ensure!(
        instance.name == "beacon" && instance.position == [11, 0, -3],
        "unexpected fixture"
    );
    emit(Event::Instantiate {
        action: "spawn".into(),
        handle: "beacon".into(),
    })?;
    emit(Event::End {
        action: "spawn".into(),
    })?;
    drop((instance, prefab));
    emit(Event::Release {
        handle: "beacon".into(),
    })?;
    emit(Event::Finish {})
}

fn main() -> Result<()> {
    run(std::io::stdout().lock())
}

#[cfg(test)]
mod tests {
    use super::*;
    use gda_runtime::{
        correlate::{Binding, Lookup, Session},
        provider_log::read_provider_log,
    };

    #[test]
    fn marked_fixture_has_one_actual_instance_and_no_render() {
        let mut log = Vec::new();
        run(&mut log).unwrap();
        let events = read_provider_log(log.as_slice()).unwrap();
        let digest = sha256_bytes(BEACON);
        let key = AssetKey::new(GAME, BUILD, &digest, "provider_beacon.json", 1).unwrap();
        let id = sha256_bytes(&serde_json::to_vec(&(&key, None::<u32>)).unwrap());
        let mut s = Session::new(SESSION, GAME, BUILD);
        let mut observed = Vec::new();
        for e in events {
            assert!(!matches!(e.event, Event::Render { .. }));
            let r = s
                .push(&e, |lookup| match lookup {
                    Lookup::Key(k) if k == &key => Some(Binding {
                        id: id.clone(),
                        sha256: digest.clone(),
                        category: "prefab",
                    }),
                    _ => None,
                })
                .unwrap();
            assert_ne!(r.status, "UNRESOLVED");
            if r.status == "OBSERVED" {
                assert!(matches!(e.event, Event::Instantiate { .. }));
                observed.push(r.id.unwrap());
            }
        }
        assert_eq!(observed, vec![id]);
    }
}
