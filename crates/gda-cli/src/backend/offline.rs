//! Read-only offline commands. The source catalog and event origin are separate
//! evidence axes: matching a hash is not evidence that a game emitted a line.
use super::{Library, GAME};
use anyhow::{ensure, Context, Result};
use gda_graph::material_override::{authored_slots, compare_json};
use gda_runtime::{
    discovery::discover, events::Event, provider_log::read_provider_log, simulation::simulate_json,
};
use serde_json::{json, Value};
use std::{
    fs::File,
    io::{BufReader, Read},
    path::Path,
};

const JSON_LIMIT: u64 = 1 << 20;

fn input(path: &Path, cap: u64) -> Result<File> {
    let meta = path.symlink_metadata()?;
    ensure!(
        meta.is_file() && meta.len() <= cap,
        "expected a bounded regular input file"
    );
    let file = File::open(path)?;
    let opened = file.metadata()?;
    ensure!(
        opened.is_file() && opened.len() <= cap,
        "input changed while opening"
    );
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        ensure!(
            (meta.dev(), meta.ino()) == (opened.dev(), opened.ino()),
            "input replaced"
        );
    }
    Ok(file)
}

fn small_json(path: &Path) -> Result<Vec<u8>> {
    let mut bytes = Vec::new();
    input(path, JSON_LIMIT)?
        .take(JSON_LIMIT + 1)
        .read_to_end(&mut bytes)?;
    ensure!(bytes.len() as u64 <= JSON_LIMIT, "input exceeds 1 MiB");
    Ok(bytes)
}

fn catalog(root: &Path, game: &str, build: &str) -> Result<Library> {
    ensure!(game == GAME, "unsupported source game");
    let lib = Library::open(root)?;
    ensure!(build == lib.build, "source build mismatch");
    Ok(lib)
}

pub(crate) fn inspect_events(
    path: &Path,
    session: &str,
    game: &str,
    build: &str,
    source: Option<&Path>,
) -> Result<Value> {
    let events =
        read_provider_log(BufReader::new(input(path, 16 << 20)?)).map_err(anyhow::Error::msg)?;
    ensure!(
        matches!(
            events.first().map(|row| &row.event),
            Some(Event::Start { session: s, game: g, build: b })
                if s == session && g == game && b == build
        ),
        "unexpected session, game or build"
    );
    let lib = source.map(|root| catalog(root, game, build)).transpose()?;
    let report = discover(&events, |q| lib.as_ref().and_then(|l| l.binding(q)))
        .map_err(anyhow::Error::msg)?;
    Ok(json!({
        "mode":"provider_reported", "source_checked":lib.is_some(),
        "session":session, "game":game, "build":build,
        "event_count":events.len(), "discovery":report
    }))
}

pub(crate) fn simulate(path: &Path, source: Option<&Path>) -> Result<Value> {
    let mut report = simulate_json(&small_json(path)?).map_err(anyhow::Error::msg)?;
    report["source_checked"] = json!(false);
    if let Some(root) = source {
        let lib = catalog(
            root,
            report["game"].as_str().context("missing game")?,
            report["build"].as_str().context("missing build")?,
        )?;
        resolve_candidates(&lib, &mut report)?;
    }
    Ok(report)
}

// A candidate may be catalogued yet never appear during a real playthrough.
// Include only stable digests and type, never expand an entire object graph
// for every plan entry and never promote the candidate to observed.
fn resolve_candidates(lib: &Library, report: &mut Value) -> Result<()> {
    let mut found = Vec::new();
    let mut missing = Vec::new();
    for id in report["candidate_ids"]
        .as_array()
        .context("missing candidates")?
    {
        if let Some(asset) = lib.asset(id.as_str().context("invalid candidate")?) {
            found.push(json!({"id":id, "sha256":asset.sha256, "type":asset.category}));
        } else {
            missing.push(id.clone());
        }
    }
    report["source_checked"] = json!(true);
    report["source_resolution"] = json!({"found":found, "missing":missing});
    Ok(())
}

pub(crate) fn material_source(root: &Path, owner_id: &str, renderer_id: &str) -> Result<Value> {
    ensure!(
        gda_core::valid_sha(owner_id) && gda_core::valid_sha(renderer_id),
        "invalid owner or renderer ID"
    );
    let lib = Library::open(root)?;
    let owner = lib.asset(owner_id).context("unknown owner")?;
    let selection = lib.selection(owner)?;
    authored_slots(&selection, GAME, &lib.build, renderer_id).map_err(anyhow::Error::msg)
}

pub(crate) fn compare_materials(path: &Path) -> Result<Value> {
    compare_json(&small_json(path)?).map_err(anyhow::Error::msg)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unindexed_candidates_stay_unresolved_not_observed() {
        let id = "d".repeat(64);
        let mut report = json!({"candidate_ids":[id],"runtime_observed":false});
        resolve_candidates(&Library::default(), &mut report).unwrap();
        assert_eq!(report["source_resolution"]["missing"], json!([id]));
        assert_eq!(report["source_resolution"]["found"], json!([]));
        assert_eq!(report["runtime_observed"], false);
    }

    #[test]
    fn bad_ids_are_refused_before_loading_a_source() {
        let absent = Path::new("no-such-test-source");
        let err = material_source(absent, "asset name", "renderer name").unwrap_err();
        assert_eq!(err.to_string(), "invalid owner or renderer ID");
        assert!(input(Path::new("."), 4096).is_err());
    }
}
