//! Incremental correlation for a single cooperating event stream.
use crate::events::{Event, Evidence, MAX_EVENTS};
use anyhow::{bail, ensure, Result};
use gda_core::AssetKey;
use serde::Serialize;
use std::collections::{HashMap, HashSet};

pub enum Lookup<'a> {
    Key(&'a AssetKey),
    Id(&'a str),
}

pub struct Binding {
    pub id: String,
    pub sha256: String,
    pub category: &'static str,
}

#[derive(Debug, Serialize)]
pub struct Receipt {
    pub sequence: usize,
    pub at_us: u64,
    pub status: &'static str,
    pub action: Option<String>,
    pub id: Option<String>,
    pub reason: Option<&'static str>,
}

impl Receipt {
    fn unresolved(&mut self, reason: &'static str) {
        self.status = "UNRESOLVED";
        self.reason = Some(reason);
    }
}

pub struct Session {
    session: String,
    game: String,
    build: String,
    sequence: usize,
    last: u64,
    finished: bool,
    active: HashSet<String>,
    // None is a collision or a failed identity check. Require an explicit release.
    handles: HashMap<String, Option<Binding>>,
}

impl Session {
    pub fn new(session: &str, game: &str, build: &str) -> Self {
        Self {
            session: session.into(),
            game: game.into(),
            build: build.into(),
            sequence: 0,
            last: 0,
            finished: false,
            active: HashSet::new(),
            handles: HashMap::new(),
        }
    }

    pub fn push<'a>(
        &mut self,
        e: &'a Evidence,
        lookup: impl FnOnce(Lookup<'a>) -> Option<Binding>,
    ) -> Result<Receipt> {
        use Event::*;
        e.event.check()?;
        ensure!(
            !self.finished && self.sequence < MAX_EVENTS && e.at_us >= self.last,
            "invalid event order"
        );
        ensure!(
            self.sequence + 1 < MAX_EVENTS || matches!(e.event, Finish {}),
            "finish the session before the event limit"
        );
        let mut r = Receipt {
            sequence: self.sequence + 1,
            at_us: e.at_us,
            status: "ACCEPTED",
            id: None,
            action: None,
            reason: None,
        };
        match &e.event {
            Start {
                session,
                game,
                build,
            } => {
                ensure!(
                    self.sequence == 0
                        && session == &self.session
                        && game == &self.game
                        && build == &self.build,
                    "engine session mismatch"
                );
            }
            _ if self.sequence == 0 => bail!("missing engine start"),
            Action { id } => {
                ensure!(self.active.insert(id.clone()), "action already active");
                r.action = Some(id.clone());
            }
            End { action } => {
                r.action = Some(action.clone());
                if !self.active.remove(action) {
                    r.unresolved("inactive action");
                }
            }
            Request { action, .. } => {
                r.action = Some(action.clone());
                if !self.active.contains(action) {
                    r.unresolved("inactive action");
                } else {
                    r.status = "REQUESTED";
                }
            }
            Load { handle, sha256, .. } | Bind { handle, sha256, .. } => {
                let binding = match &e.event {
                    Load { key, .. } if key.game() == self.game && key.build() == self.build => {
                        lookup(Lookup::Key(key))
                    }
                    Bind { id, .. } => lookup(Lookup::Id(id)).filter(|b| b.id == *id),
                    _ => None,
                }
                .filter(|b| b.sha256 == *sha256);
                let entry = self.handles.entry(handle.clone());
                match entry {
                    std::collections::hash_map::Entry::Occupied(mut old) => {
                        old.insert(None);
                        r.unresolved("handle reused without release");
                    }
                    std::collections::hash_map::Entry::Vacant(slot) => {
                        if let Some(b) = &binding {
                            r.status = "LOADED";
                            r.id = Some(b.id.clone());
                        } else {
                            r.unresolved("unknown asset, build or content mismatch");
                        }
                        slot.insert(binding);
                    }
                }
            }
            Release { handle } => {
                if self.handles.remove(handle).is_none() {
                    r.unresolved("unknown handle");
                }
            }
            Instantiate { action, handle }
            | Render { action, handle }
            | Animate { action, handle }
            | Play { action, handle } => {
                r.action = Some(action.clone());
                if !self.active.contains(action) {
                    r.unresolved("inactive action");
                } else if let Some(Some(b)) = self.handles.get(handle) {
                    let compatible = match &e.event {
                        Instantiate { .. } => matches!(b.category, "prefab" | "instance" | "model"),
                        Render { .. } => {
                            matches!(
                                b.category,
                                "prefab"
                                    | "instance"
                                    | "model"
                                    | "mesh"
                                    | "builtin_mesh"
                                    | "material"
                                    | "shader"
                                    | "builtin_shader"
                                    | "cubemap"
                                    | "texture"
                            )
                        }
                        Animate { .. } => matches!(b.category, "action" | "controller" | "rig"),
                        Play { .. } => b.category == "audio",
                        _ => false,
                    };
                    if compatible {
                        r.status = "OBSERVED";
                        r.id = Some(b.id.clone());
                    } else {
                        r.unresolved("incompatible event and asset types");
                    }
                } else {
                    r.unresolved("unknown, ambiguous or released handle");
                }
            }
            Finish {} => {
                self.finished = true;
                self.handles.clear();
                self.active.clear();
            }
        }
        self.last = e.at_us;
        self.sequence = r.sequence;
        Ok(r)
    }
}
