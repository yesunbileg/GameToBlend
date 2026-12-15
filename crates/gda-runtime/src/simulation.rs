//! Offline, user-specified timed state machines. No player, filesystem, or
//! wall clock. Reports are not `events::Evidence` and cannot be posted as such.
use crate::events::identifier;
use gda_core::{sha256_bytes, valid_sha};
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

pub const MAX_PLAN_BYTES: usize = 1 << 20;
const MAX_STATES: usize = 4096;
const MAX_TRANSITIONS: usize = 4096;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Plan {
    game: String,
    build: String,
    initial: String,
    until_us: u64,
    states: Vec<State>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct State {
    id: String,
    #[serde(default)]
    assets: Vec<String>,
    next: Option<Transition>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Transition {
    to: String,
    after_us: u64,
}

/// At t=0 enter `initial`. Advance directly to each deadline up to and
/// including `until_us`. Missing `next` means stay in that state. Asset IDs
/// are plan-supplied candidates only; neither existence nor use is inferred.
pub fn simulate_json(bytes: &[u8]) -> Result<Value, String> {
    if bytes.is_empty() || bytes.len() > MAX_PLAN_BYTES {
        return Err("invalid simulation plan size".into());
    }
    let plan: Plan = serde_json::from_slice(bytes)
        .map_err(|e| format!("invalid simulation plan at {}:{}", e.line(), e.column()))?;
    if !identifier(&plan.game) || !identifier(&plan.build) {
        return Err("invalid simulation game or build".into());
    }
    if plan.states.is_empty() || plan.states.len() > MAX_STATES {
        return Err("invalid simulation state count".into());
    }

    // Check every definition before starting, even beyond the time horizon.
    let mut states = BTreeMap::new();
    for state in plan.states {
        if !identifier(&state.id) || !state.assets.iter().all(|id| valid_sha(id)) {
            return Err("invalid simulation state or asset ID".into());
        }
        if states.insert(state.id.clone(), state).is_some() {
            return Err("duplicate simulation state ID".into());
        }
    }
    for edge in states.values().filter_map(|s| s.next.as_ref()) {
        if edge.after_us == 0 || !states.contains_key(&edge.to) {
            return Err("missing simulation target or zero delay".into());
        }
    }

    let mut state = states
        .get(&plan.initial)
        .ok_or("unknown initial simulation state")?;
    let mut now = 0u64;
    let mut visited = BTreeSet::new();
    let mut candidates = BTreeSet::<&str>::new();
    let mut timeline = Vec::new();
    loop {
        timeline.push(json!({"at_us": now, "state": state.id}));
        if visited.insert(&state.id) {
            candidates.extend(state.assets.iter().map(String::as_str));
        }
        let Some(edge) = &state.next else {
            break;
        };
        // Comparing the remaining duration first also prevents u64 wrap.
        if edge.after_us > plan.until_us - now {
            break;
        }
        if timeline.len() > MAX_TRANSITIONS {
            return Err("simulation transition limit exceeded".into());
        }
        now += edge.after_us;
        state = &states[&edge.to];
    }

    Ok(json!({
        "mode": "simulated", "runtime_observed": false,
        "plan_sha256": sha256_bytes(bytes), "game": plan.game, "build": plan.build,
        "until_us": plan.until_us, "final_state": state.id,
        "timeline": timeline, "candidate_ids": candidates
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::events::parse_events;

    fn plan() -> Value {
        json!({
            "game":"fixture","build":"v1","initial":"lobby","until_us":86_400_000_000u64,
            "states":[
                {"id":"lobby","next":{"to":"day","after_us":3_600_000_000u64}},
                {"id":"day","assets":["a".repeat(64)],"next":{"to":"night","after_us":82_800_000_000u64}},
                {"id":"night","assets":["b".repeat(64),"a".repeat(64)]},
                {"id":"unvisited","assets":["c".repeat(64)]}
            ]
        })
    }

    fn run(plan: &Value) -> Result<Value, String> {
        simulate_json(&serde_json::to_vec(plan).unwrap())
    }

    #[test]
    fn one_day_jumps_without_ticks_and_does_not_emit_engine_evidence() {
        let r = run(&plan()).unwrap();
        assert_eq!(r, run(&plan()).unwrap());
        assert_eq!(r["mode"], "simulated");
        assert_eq!(r["runtime_observed"], false);
        assert_eq!(r["until_us"], 86_400_000_000u64);
        assert_eq!(r["final_state"], "night");
        assert_eq!(
            r["timeline"],
            json!([
                {"at_us":0,"state":"lobby"},
                {"at_us":3_600_000_000u64,"state":"day"},
                {"at_us":86_400_000_000u64,"state":"night"}
            ])
        );
        assert_eq!(r["candidate_ids"], json!(["a".repeat(64), "b".repeat(64)]));
        assert!(r.get("observed").is_none());
        assert!(parse_events(&r.to_string(), "demo", "fixture", "v1").is_err());
    }

    #[test]
    fn boundary_inclusive_one_microsecond_earlier_and_zero() {
        let mut p = plan();
        p["until_us"] = json!(86_399_999_999u64);
        let before = run(&p).unwrap();
        assert_eq!(before["final_state"], "day");
        assert_eq!(before["candidate_ids"], json!(["a".repeat(64)]));
        p["until_us"] = json!(0);
        let initial = run(&p).unwrap();
        assert_eq!(initial["final_state"], "lobby");
        assert_eq!(initial["candidate_ids"], json!([]));
    }

    #[test]
    fn large_delay_cannot_wrap_the_clock() {
        let mut p = plan();
        p["until_us"] = json!(u64::MAX);
        p["states"][1]["next"]["after_us"] = json!(u64::MAX);
        assert_eq!(run(&p).unwrap()["final_state"], "day");
        p["states"][1]["next"]["after_us"] = json!(u64::MAX - 3_600_000_000);
        assert_eq!(run(&p).unwrap()["final_state"], "night");
    }

    #[test]
    fn cycles_are_bounded_and_never_return_partial_success() {
        let mut p = plan();
        p["states"][0]["next"] = json!({"to":"lobby","after_us":1});
        p["until_us"] = json!(MAX_TRANSITIONS);
        let r = run(&p).unwrap();
        assert_eq!(r["timeline"].as_array().unwrap().len(), MAX_TRANSITIONS + 1);
        p["until_us"] = json!(MAX_TRANSITIONS + 1);
        assert!(run(&p).unwrap_err().contains("transition limit"));
    }

    #[test]
    fn reject_invalid_graphs_even_in_unvisited_states() {
        for (pointer, value) in [
            ("/states/3/id", json!("day")),
            ("/states/3/id", json!("bad id")),
            ("/states/3/assets/0", json!("not-a-sha")),
            ("/states/0/next/to", json!("missing")),
            ("/states/0/next/after_us", json!(0)),
            ("/initial", json!("missing")),
            ("/build", json!("")),
            ("/game", json!("not valid")),
            ("/until_us", json!(-1)),
            ("/states", json!([])),
        ] {
            let mut p = plan();
            *p.pointer_mut(pointer).unwrap() = value;
            assert!(run(&p).is_err(), "accepted {pointer}");
        }
        let mut p = plan();
        p["states"][3]["next"] = json!({"to":"missing","after_us":1});
        assert!(run(&p).is_err());
    }

    #[test]
    fn reject_injected_fields_duplicate_keys_and_oversize_before_returning_a_report() {
        let mut p = plan();
        p["runtime_observed"] = json!(true);
        assert!(run(&p).is_err());
        let mut p = plan();
        p["states"][0]["event"] = json!("start");
        assert!(run(&p).is_err());
        let duplicate = plan()
            .to_string()
            .replacen('{', "{\"game\":\"fixture\",", 1);
        assert!(simulate_json(duplicate.as_bytes()).is_err());
        assert!(simulate_json(&vec![b' '; MAX_PLAN_BYTES + 1])
            .unwrap_err()
            .contains("size"));
    }
}
