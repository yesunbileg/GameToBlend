//! Event stream v1 from an explicitly cooperating build.
//! A file open can never manufacture an engine event.
use anyhow::{ensure, Result};
use gda_core::{valid_sha, AssetKey};
use serde::{Deserialize, Serialize};

pub const MAX_EVENTS: usize = 100_000;

#[derive(Debug, Serialize, Deserialize)]
pub struct Evidence {
    pub at_us: u64,
    #[serde(flatten)]
    pub event: Event,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(tag = "event", rename_all = "snake_case", deny_unknown_fields)]
pub enum Event {
    Start {
        session: String,
        game: String,
        build: String,
    },
    Action {
        id: String,
    },
    End {
        action: String,
    },
    Request {
        action: String,
        request: String,
    },
    Load {
        handle: String,
        key: AssetKey,
        sha256: String,
    },
    Bind {
        handle: String,
        id: String,
        sha256: String,
    },
    Release {
        handle: String,
    },
    Instantiate {
        action: String,
        handle: String,
    },
    Render {
        action: String,
        handle: String,
    },
    Animate {
        action: String,
        handle: String,
    },
    Play {
        action: String,
        handle: String,
    },
    Finish {},
}

pub fn identifier(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 128
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._:-".contains(&c))
}

impl Event {
    pub(crate) fn check(&self) -> Result<()> {
        let ids: Vec<&str> = match self {
            Event::Start {
                session,
                game,
                build,
            } => vec![session, game, build],
            Event::Action { id } => vec![id],
            Event::End { action } => vec![action],
            Event::Request { action, request } => vec![action, request],
            Event::Load {
                handle,
                key,
                sha256,
            } => {
                key.validate()?;
                ensure!(valid_sha(sha256) && key.id() != 0, "invalid load identity");
                ensure!(
                    key.file().len() <= 512
                        && !key.file().starts_with('/')
                        && !key.file().contains(['\\', '?', '#', '\0'])
                        && key.file().split('/').all(|p| !matches!(p, "" | "." | "..")),
                    "invalid serialized member"
                );
                vec![handle, key.game(), key.build()]
            }
            Event::Bind { handle, id, sha256 } => {
                ensure!(
                    valid_sha(id) && valid_sha(sha256),
                    "invalid asset ID or digest"
                );
                vec![handle]
            }
            Event::Release { handle } => vec![handle],
            Event::Render { action, handle }
            | Event::Instantiate { action, handle }
            | Event::Animate { action, handle }
            | Event::Play { action, handle } => vec![action, handle],
            Event::Finish {} => vec![],
        };
        ensure!(ids.into_iter().all(identifier), "invalid event identifier");
        Ok(())
    }
}

pub fn parse_events(input: &str, session: &str, game: &str, build: &str) -> Result<Vec<Evidence>> {
    let mut events = Vec::new();
    let mut finished = false;
    let mut last = 0;
    for (i, line) in input.lines().enumerate() {
        ensure!(
            !finished && i < MAX_EVENTS && line.len() <= 8192,
            "unexpected or excessive engine stream"
        );
        let e: Evidence = serde_json::from_str(line)
            .map_err(|_| anyhow::anyhow!("invalid engine event at line {}", i + 1))?;
        e.event.check()?;
        ensure!(e.at_us >= last, "non-monotonic event clock");
        last = e.at_us;
        match &e.event {
            Event::Start {
                session: s,
                game: g,
                build: b,
            } => ensure!(
                i == 0 && s == session && g == game && b == build,
                "engine session mismatch"
            ),
            _ if i == 0 => anyhow::bail!("missing engine start"),
            Event::Finish {} => finished = true,
            _ => {}
        }
        events.push(e);
    }
    ensure!(finished, "unfinished engine session");
    Ok(events)
}
