//! Incremental discovery over v1 cooperating-provider evidence. Never read the
//! player or infer use from a request, dependency, open file, or loaded handle.
use crate::{
    correlate::{Binding, Lookup, Receipt, Session},
    events::{Event, Evidence},
};
use gda_core::valid_sha;
use serde::Serialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const SAMPLE_LIMIT: usize = 64;

#[derive(Default, Serialize)]
struct Counts {
    events: usize,
    // Raw provider claims. These include unresolved requests and identities.
    requested: usize,
    loaded: usize,
    bound: usize,
    uses: usize,
    // Verified by Session against the caller's authoritative index.
    resolved: usize,
    observed: usize,
    unresolved: usize,
    incomplete_actions: usize,
}

#[derive(Serialize)]
struct Seen {
    sha256: String,
    category: &'static str,
    first_loaded: Value,
    first_observed: Option<Value>,
    observed_actions: BTreeSet<String>,
}

/// One stream per session and immutable index. Memory is bounded by the v1
/// event limit, distinct IDs/actions and at most SAMPLE_LIMIT unresolved rows.
pub struct Discovery {
    state: Session,
    session: String,
    game: String,
    build: String,
    complete: bool,
    retain_details: bool,
    counts: Counts,
    assets: BTreeMap<String, Seen>,
    unresolved_sample: Vec<Value>,
}

// Preserve the exact identity when a source isn't indexed. Unity signed
// path IDs must not round-trip through a JSON client's floating-point number.
fn detail(e: &Evidence, receipt: &Receipt) -> Value {
    let mut out = json!({"sequence":receipt.sequence,"at_us":e.at_us});
    match &e.event {
        Event::Load {
            handle,
            key,
            sha256,
        } => {
            out["event"] = json!("load");
            out["handle"] = json!(handle);
            out["sha256"] = json!(sha256);
            out["key"] = json!({"game":key.game(),"build":key.build(),"source_sha256":key.sha(),
                "member":key.file(),"path_id":key.id().to_string()});
        }
        other => {
            // Only v1 Load carries a numeric asset path.
            if let Value::Object(fields) = json!(other) {
                for (k, v) in fields {
                    out[k] = v;
                }
            }
        }
    }
    if let Some(reason) = receipt.reason {
        out["reason"] = json!(reason);
    }
    out
}

impl Discovery {
    pub fn new(session: &str, game: &str, build: &str) -> Self {
        Self {
            state: Session::new(session, game, build),
            session: session.to_owned(),
            game: game.to_owned(),
            build: build.to_owned(),
            complete: false,
            retain_details: true,
            counts: Counts::default(),
            assets: BTreeMap::new(),
            unresolved_sample: Vec::new(),
        }
    }

    /// A live backend already owns the immutable index and per-action IDs.
    /// Keep only session counters here; do not duplicate a history of assets.
    pub fn for_feed(session: &str, game: &str, build: &str) -> Self {
        Self {
            retain_details: false,
            ..Self::new(session, game, build)
        }
    }

    /// Lookup must be scoped to this game/build and match the full key or
    /// opaque ID exactly. Return None for absence, ambiguity, or no index.
    /// A caller reading untrusted provider input must not also use it as the
    /// index. Invalid order/identity syntax is a hard error; discard that run.
    pub fn push<'a>(
        &mut self,
        e: &'a Evidence,
        lookup: impl FnOnce(Lookup<'a>) -> Option<Binding>,
    ) -> Result<Receipt, String> {
        let mut category = None;
        let assets = &self.assets;
        let r = self
            .state
            .push(e, |q| {
                let b = lookup(q)?;
                if !valid_sha(&b.id)
                    || b.category.is_empty()
                    || assets
                        .get(&b.id)
                        .is_some_and(|old| old.sha256 != b.sha256 || old.category != b.category)
                {
                    return None;
                }
                category = Some(b.category);
                Some(b)
            })
            .map_err(|err| err.to_string())?;
        let counts = &mut self.counts;
        counts.events += 1;
        match &e.event {
            Event::Action { .. } => counts.incomplete_actions += 1,
            Event::End { .. } if r.status == "ACCEPTED" => counts.incomplete_actions -= 1,
            Event::Request { .. } => counts.requested += 1,
            Event::Load { .. } => counts.loaded += 1,
            Event::Bind { .. } => counts.bound += 1,
            Event::Render { .. }
            | Event::Instantiate { .. }
            | Event::Animate { .. }
            | Event::Play { .. } => counts.uses += 1,
            Event::Finish {} => self.complete = true,
            _ => {}
        }
        match r.status {
            "UNRESOLVED" => {
                counts.unresolved += 1;
                if self.retain_details && self.unresolved_sample.len() < SAMPLE_LIMIT {
                    self.unresolved_sample.push(detail(e, &r));
                }
            }
            "LOADED" => {
                counts.resolved += 1;
                if !self.retain_details {
                    return Ok(r);
                }
                let id = r.id.as_ref().ok_or("missing resolved identity")?;
                let category = category.ok_or("missing resolved category")?;
                let sha256 = match &e.event {
                    Event::Load { sha256, .. } | Event::Bind { sha256, .. } => sha256,
                    _ => return Err("unexpected loaded receipt".into()),
                };
                self.assets.entry(id.clone()).or_insert_with(|| Seen {
                    sha256: sha256.clone(),
                    category,
                    first_loaded: detail(e, &r),
                    first_observed: None,
                    observed_actions: BTreeSet::new(),
                });
            }
            "OBSERVED" => {
                counts.observed += 1;
                if !self.retain_details {
                    return Ok(r);
                }
                let id = r.id.as_ref().ok_or("missing observed identity")?;
                let action = r.action.as_ref().ok_or("missing observed action")?;
                let asset = self.assets.get_mut(id).ok_or("unbound observed identity")?;
                asset.first_observed.get_or_insert_with(|| detail(e, &r));
                asset.observed_actions.insert(action.clone());
            }
            _ => {}
        }
        Ok(r)
    }

    /// A successful finish describes provider claims, not stock-player attestation.
    pub fn finish_counts(&self) -> Result<Value, String> {
        if !self.complete {
            return Err("unfinished engine session".into());
        }
        Ok(json!({
            "evidence":"PROVIDER_REPORTED","stock_runtime_verified":false,"counts":self.counts,
        }))
    }

    pub fn finish(self) -> Result<Value, String> {
        if !self.retain_details {
            return Err("live feed supports only a compact summary".into());
        }
        let mut report = self.finish_counts()?;
        report["session"] = Value::String(self.session);
        report["game"] = Value::String(self.game);
        report["build"] = Value::String(self.build);
        report["assets"] = serde_json::to_value(self.assets).map_err(|err| err.to_string())?;
        report["unresolved_sample_truncated"] =
            json!(self.counts.unresolved > self.unresolved_sample.len());
        report["unresolved_sample"] = Value::Array(self.unresolved_sample);
        Ok(report)
    }
}

/// Convenience adapter for a validated JSONL file. Consumers using a real
/// catalog must pin session, game and build before performing any lookups.
pub fn discover(
    events: &[Evidence],
    mut lookup: impl FnMut(Lookup<'_>) -> Option<Binding>,
) -> Result<Value, String> {
    let Some(Event::Start {
        session,
        game,
        build,
    }) = events.first().map(|e| &e.event)
    else {
        return Err("missing engine start".into());
    };
    let mut stream = Discovery::new(session, game, build);
    for e in events {
        stream.push(e, &mut lookup)?;
    }
    stream.finish()
}

#[cfg(test)]
mod tests {
    use super::*;
    use gda_core::AssetKey;

    fn key(member: &str, build: &str) -> AssetKey {
        AssetKey::new("demo", build, &"a".repeat(64), member, i64::MIN + 1).unwrap()
    }

    fn catalog(q: Lookup<'_>) -> Option<Binding> {
        let id = match q {
            Lookup::Key(k) if k == &key("one", "v1") => "1",
            Lookup::Key(k) if k == &key("two", "v1") => "2",
            Lookup::Id(id) if id == "1".repeat(64) => "1",
            _ => return None,
        };
        Some(Binding {
            id: id.repeat(64),
            sha256: "d".repeat(64),
            category: "mesh",
        })
    }

    fn stream(rows: Vec<Value>) -> Vec<Evidence> {
        std::iter::once(json!({"event":"start","session":"s","game":"demo","build":"v1"}))
            .chain(rows)
            .chain(std::iter::once(json!({"event":"finish"})))
            .enumerate()
            .map(|(n, row)| Evidence {
                at_us: n as u64,
                event: serde_json::from_value(row).unwrap(),
            })
            .collect()
    }

    fn load(handle: &str, member: &str) -> Value {
        json!({"event":"load","handle":handle,"key":key(member,"v1"),"sha256":"d".repeat(64)})
    }

    #[test]
    fn catalog_is_required_and_loading_is_not_use() {
        let events = stream(vec![
            load("h1", "one"),
            load("h2", "two"),
            json!({"event":"action","id":"a"}),
            json!({"event":"request","action":"a","request":"hint"}),
            json!({"event":"render","action":"a","handle":"h1"}),
            json!({"event":"render","action":"a","handle":"h1"}),
            json!({"event":"end","action":"a"}),
        ]);
        let unverified = discover(&events, |_| None).unwrap();
        assert_eq!(unverified["counts"]["resolved"], 0);
        assert_eq!(unverified["counts"]["observed"], 0);
        assert_eq!(unverified["counts"]["unresolved"], 4);
        assert_eq!(unverified["assets"], json!({}));
        let report = discover(&events, catalog).unwrap();
        assert_eq!(report["stock_runtime_verified"], false);
        assert_eq!(report["evidence"], "PROVIDER_REPORTED");
        assert_eq!(report["counts"]["events"], 9);
        assert_eq!(report["counts"]["loaded"], 2);
        assert_eq!(report["counts"]["requested"], 1);
        assert_eq!(report["counts"]["resolved"], 2);
        assert_eq!(report["counts"]["uses"], 2);
        assert_eq!(report["counts"]["observed"], 2);
        assert_eq!(report["counts"]["incomplete_actions"], 0);
        let first = &report["assets"]["1".repeat(64)];
        assert_eq!(first["first_loaded"]["sequence"], 2);
        assert_eq!(first["first_observed"]["sequence"], 6);
        assert_eq!(first["first_observed"]["at_us"], 5);
        assert_eq!(first["observed_actions"], json!(["a"]));
        assert_eq!(
            report["assets"]["2".repeat(64)]["first_observed"],
            Value::Null
        );
        assert_eq!(
            report["assets"]["2".repeat(64)]["observed_actions"],
            json!([])
        );
    }

    #[test]
    fn ambiguity_release_wrong_build_and_digest_never_promote() {
        let events = stream(vec![
            load("h", "one"),
            load("h", "two"),
            json!({"event":"action","id":"a"}),
            json!({"event":"render","action":"a","handle":"h"}),
            json!({"event":"release","handle":"h"}),
            json!({"event":"render","action":"a","handle":"h"}),
            json!({"event":"bind","handle":"bad","id":"1".repeat(64),"sha256":"e".repeat(64)}),
            json!({"event":"load","handle":"old","key":key("one","v0"),"sha256":"d".repeat(64)}),
            json!({"event":"bind","handle":"h","id":"1".repeat(64),"sha256":"d".repeat(64)}),
            json!({"event":"play","action":"a","handle":"h"}),
            json!({"event":"render","action":"a","handle":"h"}),
        ]);
        let report = discover(&events, catalog).unwrap();
        assert_eq!(report["counts"]["bound"], 2);
        assert_eq!(report["counts"]["resolved"], 2);
        assert_eq!(report["counts"]["observed"], 1);
        assert_eq!(report["counts"]["unresolved"], 6);
        assert_eq!(report["counts"]["incomplete_actions"], 1);
        assert_eq!(
            report["assets"]["1".repeat(64)]["first_observed"]["sequence"],
            12
        );
        assert_eq!(report["assets"].as_object().unwrap().len(), 1);
        assert_eq!(
            report["unresolved_sample"][0]["reason"],
            "handle reused without release"
        );
    }

    #[test]
    fn unresolved_examples_are_bounded_and_preserve_signed_path() {
        let events = stream(
            (0..70)
                .map(|i| load(&i.to_string(), "not-indexed"))
                .collect(),
        );
        let out = discover(&events, catalog).unwrap();
        assert_eq!(out["counts"]["unresolved"], 70);
        assert_eq!(out["unresolved_sample"].as_array().unwrap().len(), 64);
        assert_eq!(
            out["unresolved_sample"][0]["key"]["path_id"],
            "-9223372036854775807"
        );
        assert_eq!(out["unresolved_sample"][0]["key"]["member"], "not-indexed");
        assert_eq!(out["unresolved_sample_truncated"], true);
    }

    #[test]
    fn rejects_incomplete_and_invalid_order() {
        let mut v = stream(vec![load("h", "one")]);
        assert!(discover(&[], catalog).is_err());
        assert!(discover(&v[1..], catalog).is_err());
        assert!(discover(&v[..2], catalog).is_err());
        v[2].at_us = 0;
        assert!(discover(&v, catalog).is_err());
    }

    #[test]
    fn a_conflicting_catalog_binding_cannot_change_an_existing_asset() {
        let events = stream(vec![
            load("old", "one"),
            json!({"event":"bind","handle":"new","id":"1".repeat(64),"sha256":"d".repeat(64)}),
            json!({"event":"action","id":"a"}),
            json!({"event":"play","action":"a","handle":"new"}),
            json!({"event":"render","action":"a","handle":"old"}),
        ]);
        let mut calls = 0;
        let mut feed = Discovery::new("s", "demo", "v1");
        for e in &events {
            feed.push(e, |q| {
                calls += 1;
                let mut b = catalog(q)?;
                if calls == 2 {
                    b.category = "audio";
                }
                Some(b)
            })
            .unwrap();
        }
        let report = feed.finish().unwrap();
        assert_eq!(calls, 2);
        assert_eq!(report["counts"]["resolved"], 1);
        assert_eq!(report["counts"]["observed"], 1);
        assert_eq!(report["counts"]["unresolved"], 2);
        assert_eq!(
            report["assets"]["1".repeat(64)]["first_observed"]["handle"],
            "old"
        );
    }

    #[test]
    fn overlapping_and_repeated_actions_are_not_inferred_from_timing() {
        let events = stream(vec![
            json!({"event":"action","id":"waiting"}),
            json!({"event":"action","id":"shown"}),
            load("same", "one"),
            json!({"event":"render","action":"shown","handle":"same"}),
            json!({"event":"end","action":"shown"}),
            json!({"event":"render","action":"shown","handle":"same"}),
            json!({"event":"action","id":"shown"}),
            json!({"event":"render","action":"shown","handle":"same"}),
            json!({"event":"end","action":"shown"}),
            json!({"event":"end","action":"waiting"}),
        ]);
        let report = discover(&events, catalog).unwrap();
        assert_eq!(report["counts"]["unresolved"], 1);
        assert_eq!(report["counts"]["observed"], 2);
        assert_eq!(report["counts"]["incomplete_actions"], 0);
        assert_eq!(
            report["assets"]["1".repeat(64)]["observed_actions"],
            json!(["shown"])
        );
    }

    #[test]
    fn live_counts_match_replay_without_retaining_asset_details() {
        let events = stream(vec![
            load("ok", "one"),
            load("unresolved", "other"),
            json!({"event":"action","id":"enter"}),
            json!({"event":"render","action":"enter","handle":"ok"}),
        ]);
        let mut feed = Discovery::for_feed("s", "demo", "v1");
        assert!(feed.finish_counts().is_err());
        for e in &events {
            feed.push(e, catalog).unwrap();
        }
        assert!(feed.assets.is_empty());
        assert!(feed.unresolved_sample.is_empty());
        let report = discover(&events, catalog).unwrap();
        assert_eq!(feed.finish_counts().unwrap()["counts"], report["counts"]);
        assert!(feed.finish().is_err());
    }
}
