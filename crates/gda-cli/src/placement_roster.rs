//! Join an already-produced offline object-local plan without reading game
//! files again. A placement is a reference to a reusable unit, not that unit.
use anyhow::{ensure, Context, Result};
use gda_core::{sha256_file, valid_sha};
use serde::de::DeserializeOwned;
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, HashSet},
    fs::File,
    io::{BufRead, BufReader, Read},
    path::Path,
};

const MAX_INPUT: u64 = 2 << 30;
const MAX_LINE: usize = 1 << 20;
const MAX_JOBS: usize = 120_000;
const MAX_PLACEMENTS: usize = 1_000_000;

#[derive(Deserialize)]
struct Job {
    schema: String,
    game_id: String,
    build_id: String,
    variant_id: String,
    dependency_sha256: String,
    mesh_id: String,
    owner_id: String,
    renderer_id: String,
    source_sha256: String,
    slot: u32,
    encoding: String,
    recipe_version: String,
    blender_version: String,
    #[serde(default)]
    typed_slots: bool,
    instances: usize,
}

#[derive(Deserialize)]
struct Placement {
    variant_id: String,
    dependency_sha256: String,
    owner_id: String,
    renderer_id: String,
    representative_owner_id: String,
    scene: String,
    offset: u32,
    slot: u32,
    scope: String,
    runtime_verified: bool,
    status: String,
    sha256: Option<String>,
    transform: Transform,
}

// The output references, and is bound by digest to, the original row. Read the
// shape here to reject partial/malformed rows; never approximate transforms.
#[derive(Deserialize)]
struct Transform {
    id: String,
    path_id: String,
    position: [f64; 3],
    rotation: [f64; 4],
    scale: [f64; 3],
    parents: Vec<Parent>,
}

#[derive(Deserialize)]
struct Parent {
    member: String,
    path_id: String,
    position: [f64; 3],
    rotation: [f64; 4],
    scale: [f64; 3],
}

fn name(s: &str) -> bool {
    !s.is_empty() && s.len() <= 512 && !s.chars().any(char::is_control)
}

fn transform_fields(path_id: &str, p: &[f64], r: &[f64], s: &[f64]) -> bool {
    path_id.parse::<i64>().is_ok() && p.iter().chain(r).chain(s).all(|x| x.is_finite())
}

struct Unit {
    job: Job,
    job_line: usize,
    representative_line: Option<usize>,
    placement_lines: Vec<usize>,
    asset_sha: Option<String>,
}

fn read_rows<T: DeserializeOwned>(
    path: &Path,
    maximum: usize,
    mut visit: impl FnMut(usize, T) -> Result<()>,
) -> Result<String> {
    let file = File::open(path)?;
    ensure!(
        file.metadata()?.is_file() && file.metadata()?.len() <= MAX_INPUT,
        "ledger must be a regular bounded file"
    );
    let before = sha256_file(path)?;
    let mut input = BufReader::new(file.take(MAX_INPUT + 1));
    let mut line = Vec::new();
    for i in 1..=maximum + 1 {
        line.clear();
        if (&mut input)
            .take((MAX_LINE + 1) as u64)
            .read_until(b'\n', &mut line)?
            == 0
        {
            break;
        }
        ensure!(
            i <= maximum && line.len() <= MAX_LINE && line.ends_with(b"\n"),
            "incomplete or oversized ledger row {i}"
        );
        let row =
            serde_json::from_slice(&line).with_context(|| format!("invalid ledger row {i}"))?;
        visit(i, row).with_context(|| format!("ledger row {i}"))?;
    }
    ensure!(
        before == sha256_file(path)?,
        "ledger changed during indexing"
    );
    Ok(before)
}

pub(crate) fn build(jobs: &Path, placements: &Path) -> Result<Value> {
    let mut units: BTreeMap<String, Unit> = BTreeMap::new();
    let mut signature = HashSet::new();
    let mut game_build: Option<(String, String)> = None;
    let jobs_sha = read_rows(jobs, MAX_JOBS, |line, job: Job| {
        ensure!(
            job.schema == "gdatb.job.v1"
                && name(&job.game_id)
                && name(&job.encoding)
                && name(&job.recipe_version)
                && name(&job.blender_version)
                && [
                    &job.build_id,
                    &job.variant_id,
                    &job.dependency_sha256,
                    &job.mesh_id,
                    &job.owner_id,
                    &job.renderer_id,
                    &job.source_sha256
                ]
                .iter()
                .all(|id| valid_sha(id))
                && (1..=MAX_PLACEMENTS).contains(&job.instances),
            "bad job identity or bounds"
        );
        let pair = (job.game_id.clone(), job.build_id.clone());
        ensure!(
            game_build.get_or_insert_with(|| pair.clone()) == &pair,
            "mixed game or build"
        );
        ensure!(!units.contains_key(&job.variant_id), "duplicate variant ID");
        ensure!(
            signature.insert((
                job.mesh_id.clone(),
                job.dependency_sha256.clone(),
                job.slot,
                job.encoding.clone(),
                job.recipe_version.clone(),
                job.blender_version.clone(),
                job.typed_slots,
            )),
            "duplicate export identity"
        );
        units.insert(
            job.variant_id.clone(),
            Unit {
                job,
                job_line: line,
                representative_line: None,
                placement_lines: Vec::new(),
                asset_sha: None,
            },
        );
        Ok(())
    })?;
    let (game, build) = game_build.context("empty job ledger")?;
    let mut seen_locations = HashSet::new();
    let mut status_counts: BTreeMap<String, usize> = BTreeMap::new();
    let placements_sha = read_rows(placements, MAX_PLACEMENTS, |line, p: Placement| {
        ensure!(
            p.scope == "OBJECT_LOCAL_REFERENCE_NOT_PLACED"
                && !p.runtime_verified
                && name(&p.scene)
                && valid_sha(&p.owner_id)
                && valid_sha(&p.renderer_id)
                && valid_sha(&p.transform.id)
                && transform_fields(
                    &p.transform.path_id,
                    &p.transform.position,
                    &p.transform.rotation,
                    &p.transform.scale
                )
                && p.transform.parents.len() <= 256
                && p.transform.parents.iter().all(|a| name(&a.member)
                    && transform_fields(&a.path_id, &a.position, &a.rotation, &a.scale)),
            "not a bounded offline placement"
        );
        ensure!(
            seen_locations.insert((p.scene, p.offset)),
            "duplicate placement"
        );
        let unit = units
            .get_mut(&p.variant_id)
            .context("unknown variant in placement")?;
        ensure!(
            p.representative_owner_id == unit.job.owner_id
                && p.dependency_sha256 == unit.job.dependency_sha256
                && p.slot == unit.job.slot,
            "placement identity mismatch"
        );
        if p.owner_id == unit.job.owner_id && p.renderer_id == unit.job.renderer_id {
            ensure!(
                unit.representative_line.replace(line).is_none(),
                "duplicate representative"
            );
        }
        match (p.status.as_str(), p.sha256) {
            ("PREVIEW", Some(hash)) if valid_sha(&hash) => {
                ensure!(
                    unit.asset_sha.get_or_insert_with(|| hash.clone()) == &hash,
                    "conflicting preview digest for one unit"
                );
            }
            (
                "NOT_RUN_BUDGET" | "HOLD" | "FAILED" | "HOLD_SCOPE" | "HOLD_SOURCE" | "HOLD_VERIFY"
                | "DEFERRED_STORAGE" | "DEFERRED_WORKER",
                None,
            ) => {}
            _ => anyhow::bail!("unsupported placement status or digest"),
        }
        unit.placement_lines.push(line);
        *status_counts.entry(p.status).or_default() += 1;
        Ok(())
    })?;
    let export_units = units.len();
    let placement_count = seen_locations.len();
    let variants: Vec<Value> = units
        .into_iter()
        .map(|(variant, unit)| {
            ensure!(
                unit.placement_lines.len() == unit.job.instances,
                "placement count mismatch"
            );
            Ok(json!({
                "variant_id": variant, "job_line": unit.job_line,
                "mesh_id":unit.job.mesh_id, "dependency_sha256":unit.job.dependency_sha256,
                "representative_line": unit.representative_line.context("missing representative")?,
                "placement_lines":unit.placement_lines,
                "recorded_preview_sha256": unit.asset_sha,
            }))
        })
        .collect::<Result<_>>()?;
    Ok(json!({
        "schema":"gdatb.placement-roster.v1","game_id":game,"build_id":build,
        "scope":"offline_object_local_only","runtime_verified":false,"ready":0,
        "jobs_sha256":jobs_sha,"placements_sha256":placements_sha,
        "export_units":export_units,"placement_count":placement_count,
        "alias_count":placement_count - export_units,"ledger_status_counts":status_counts,
        "variants":variants,
    }))
}
