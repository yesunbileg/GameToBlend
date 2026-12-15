use anyhow::{bail, ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    io::{BufWriter, Write},
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};
const CAP: usize = 512 * 1024 * 1024;
// The fixed-layout field readers are supported only for this observed player version.
pub(crate) fn validate_player_layout(data: &[u8]) -> Result<()> {
    ensure!(
        data.get(8..12) == Some(&21u32.to_be_bytes()),
        "unsupported serialized version"
    );
    ensure!(data.get(16) == Some(&0), "unsupported byte order");
    ensure!(
        data.get(20..32) == Some(b"2019.4.26f1\0"),
        "unsupported Unity player layout"
    );
    Ok(())
}
// These player resources have their own layouts. Only use the v21 object table.
pub(crate) fn builtin(source: &str) -> bool {
    matches!(
        source,
        "mognol/Resources/unity default resources" | "mognol/Resources/unity_builtin_extra"
    )
}
pub(crate) fn validate_builtin(source: &str, sha: &str) -> Result<()> {
    let baseline: Value = serde_json::from_str(include_str!("../../../docs/baseline.json"))?;
    ensure!(
        builtin(source)
            && baseline["files"]
                .as_array()
                .context("files")?
                .iter()
                .any(|f| f["path"] == source && f["sha256"] == sha),
        "unknown player resource"
    );
    Ok(())
}
pub(crate) fn category(class: i32, prefab: bool) -> Option<&'static str> {
    match class {
        1 if prefab => Some("prefab"),
        21 => Some("material"),
        28 => Some("texture"),
        43 => Some("mesh"),
        74 => Some("action"),
        90 => Some("rig"),
        91 | 221 => Some("controller"),
        _ => None,
    }
}
fn private_output(source: &Path, output: &Path) -> Result<PathBuf> {
    let source = source.canonicalize()?;
    let parent = output
        .parent()
        .context("output parent missing")?
        .canonicalize()?;
    let dest = parent.join(output.file_name().context("output name missing")?);
    ensure!(!dest.starts_with(&source), "output inside source");
    #[cfg(unix)]
    {
        use std::os::unix::fs::DirBuilderExt;
        fs::DirBuilder::new().mode(0o700).create(&dest)?;
    }
    #[cfg(not(unix))]
    fs::create_dir(&dest)?;
    Ok(dest)
}
struct Job {
    rel: String,
    path: PathBuf,
    sha: String,
    size: u64,
}
#[derive(Default)]
struct Part {
    counts: BTreeMap<String, u64>,
    banks: Vec<Value>,
    media: Vec<Value>,
    files: u64,
    prefab_paths: u64,
    weapon_paths: u64,
    serialized: u64,
    resource_nodes: u64,
}
fn serialized(
    data: &[u8],
    source: &Job,
    node: &str,
    folder: &Path,
    output: &Path,
    part: &mut Part,
) -> Result<()> {
    validate_player_layout(data)?;
    let objects = gda_unity::serialized::objects(data)?;
    let byid: BTreeMap<_, _> = objects.iter().map(|o| (o.path_id, o.class_id)).collect();
    let mut paths: BTreeMap<i64, BTreeSet<String>> = BTreeMap::new();
    let mut unresolved = Vec::new();
    for o in objects.iter().filter(|o| o.class_id == 142) {
        for e in gda_unity::container::entries(gda_unity::raw::slice(data, o.offset, o.size)?)? {
            if !e.path.to_ascii_lowercase().ends_with(".prefab") {
                continue;
            }
            if e.file_id == 0 && byid.get(&e.path_id) == Some(&1) {
                paths.entry(e.path_id).or_default().insert(e.path);
            } else {
                unresolved.push(json!({"path":e.path,"file_id":e.file_id,"path_id":e.path_id}));
            }
        }
    }
    let mut rows = BufWriter::new(
        fs::OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(folder.join("objects.jsonl"))?,
    );
    for o in &objects {
        let p = paths.get(&o.path_id);
        let Some(cat) = category(o.class_id, p.is_some()) else {
            continue;
        };
        let raw = gda_unity::raw::slice(data, o.offset, o.size)?;
        let name = gda_unity::names::name(o.class_id, raw)?;
        let dir = folder.join(cat);
        fs::create_dir_all(&dir)?;
        let file = dir.join(format!("{}.bin", o.path_id));
        gda_unity::raw::write_new(&file, raw)?;
        let relative = file.strip_prefix(output)?;
        let authored: Vec<_> = p.into_iter().flat_map(|v| v.iter()).collect();
        let weapons = authored
            .iter()
            .filter(|s| {
                let lower = s.to_ascii_lowercase();
                let seg: Vec<_> = lower.split('/').collect();
                seg.contains(&"weaponsbundle")
                    && (seg.contains(&"weapon") || seg.contains(&"menuweapons"))
            })
            .count();
        part.weapon_paths += weapons as u64;
        part.prefab_paths += authored.len() as u64;
        *part.counts.entry(cat.into()).or_default() += 1;
        part.files += 1;
        writeln!(
            rows,
            "{}",
            json!({"source":source.rel,"source_sha256":source.sha,"container":node,"path_id":o.path_id,"class_id":o.class_id,"category":cat,"name":name,"authored_paths":authored,"file":relative,"offset":o.offset,"size":o.size,"sha256":gda_core::sha256_bytes(raw),"status":"RAW_SERIALIZED_NOT_READY"})
        )?;
    }
    rows.flush()?;
    gda_unity::raw::write_new(
        &folder.join("unresolved-prefabs.json"),
        &serde_json::to_vec_pretty(&unresolved)?,
    )?;
    // Preserve the original decompressed serialized file, including all unexported dependencies.
    gda_unity::raw::write_new(&folder.join("serialized.assets"), data)?;
    let (banks, media) =
        crate::recover_audio::extract(data, &source.rel, &source.sha, node, output)?;
    part.banks.extend(banks);
    part.media.extend(media);
    part.serialized += 1;
    Ok(())
}
fn standalone_node(name: &str, folder: &Path, data: &[u8]) -> Value {
    json!({"node":name,"flags":4,"folder":folder,"sha256":gda_core::sha256_bytes(data),"size":data.len()})
}
fn process(job: &Job, output: &Path) -> Result<Part> {
    ensure!(job.size <= CAP as u64, "input cap");
    let data = fs::read(&job.path)?;
    ensure!(
        data.len() as u64 == job.size && gda_core::sha256_bytes(&data) == job.sha,
        "source changed"
    );
    let folder = output
        .join("sources")
        .join(gda_core::sha256_bytes(job.rel.as_bytes()));
    fs::create_dir(&folder)?;
    let mut part = Part::default();
    let mut nodes = Vec::new();
    if data.starts_with(b"UnityFS\0") {
        let a = gda_unity::unityfs::parse(&data, CAP)?;
        for (i, n) in a.nodes.iter().enumerate() {
            let d = folder.join(i.to_string());
            fs::create_dir(&d)?;
            let bytes = gda_unity::raw::slice(&a.data, n.offset, n.size)?;
            if n.flags & 4 != 0 {
                serialized(bytes, job, &n.path, &d, output, &mut part)?;
            } else {
                gda_unity::raw::write_new(&d.join("resource.bin"), bytes)?;
                part.resource_nodes += 1;
            }
            nodes.push(json!({"node":n.path,"flags":n.flags,"folder":d.strip_prefix(output)?,"sha256":gda_core::sha256_bytes(bytes),"size":bytes.len()}));
        }
    } else if job.rel.ends_with(".resS") || job.rel.ends_with(".resource") {
        gda_unity::raw::write_new(&folder.join("resource.bin"), &data)?;
        part.resource_nodes += 1;
        nodes.push(json!({"node":job.rel,"flags":null,"folder":folder.strip_prefix(output)?,"sha256":job.sha,"size":data.len()}));
    } else {
        let name = job
            .path
            .file_name()
            .context("filename")?
            .to_str()
            .context("UTF8 filename")?;
        if builtin(&job.rel) {
            validate_builtin(&job.rel, &job.sha)?;
            gda_unity::serialized::objects(&data)?;
            gda_unity::raw::write_new(&folder.join("serialized.assets"), &data)?;
            part.serialized += 1;
        } else {
            serialized(&data, job, name, &folder, output, &mut part)?;
        }
        nodes.push(standalone_node(name, folder.strip_prefix(output)?, &data));
    }
    gda_unity::raw::write_new(
        &folder.join("source.json"),
        &serde_json::to_vec_pretty(
            &json!({"source":job.rel,"source_sha256":job.sha,"nodes":nodes}),
        )?,
    )?;
    Ok(part)
}
pub fn extract(source: &Path, baseline: &Value, output: &Path) -> Result<Value> {
    let source = source.canonicalize()?;
    let mut jobs = Vec::new();
    use std::io::Read;
    for f in baseline["files"].as_array().context("baseline files")? {
        let rel = f["path"].as_str().context("source path")?;
        if !rel.starts_with("mognol/") {
            continue;
        }
        let p = source.join(rel).canonicalize()?;
        ensure!(p.starts_with(&source), "source escape");
        let size = f["size"].as_u64().context("source size")?;
        ensure!(p.metadata()?.len() == size, "source size changed");
        let mut h = [0; 8];
        let mut input = fs::File::open(&p)?;
        if input.read(&mut h)? != 8 {
            continue;
        }
        let name = p.file_name().and_then(|x| x.to_str()).unwrap_or("");
        if !h.starts_with(b"UnityFS\0")
            && !builtin(rel)
            && !rel.ends_with(".assets")
            && !rel.ends_with(".resS")
            && !rel.ends_with(".resource")
            && !matches!(name, "globalgamemanagers" | "level0" | "level1")
        {
            continue;
        }
        jobs.push(Job {
            rel: rel.into(),
            path: p,
            sha: f["sha256"].as_str().context("source hash")?.into(),
            size,
        });
    }
    ensure!(!jobs.is_empty(), "no source jobs");
    jobs.sort_by_key(|j| std::cmp::Reverse(j.size));
    let output = private_output(&source, output)?;
    for d in ["banks", "media", "sources"] {
        fs::create_dir(output.join(d))?;
    }
    let next = AtomicUsize::new(0);
    let results = std::thread::scope(|scope| {
        let mut handles = Vec::new();
        for _ in 0..4.min(jobs.len()) {
            handles.push(scope.spawn(|| {
                let mut r = Vec::new();
                loop {
                    let i = next.fetch_add(1, Ordering::Relaxed);
                    let Some(j) = jobs.get(i) else { break };
                    let result = process(j, &output).map_err(|e| format!("{e:#}"));
                    eprintln!(
                        "extract {}/{} {} {}",
                        i + 1,
                        jobs.len(),
                        j.rel,
                        if result.is_ok() { "OK" } else { "ERROR" }
                    );
                    r.push((i, result));
                }
                r
            }));
        }
        let mut all = Vec::new();
        for h in handles {
            all.extend(h.join().map_err(|_| anyhow::anyhow!("worker panic"))?);
        }
        Ok::<_, anyhow::Error>(all)
    })?;
    let mut total = Part::default();
    let mut errors = Vec::new();
    let mut passed = 0;
    for (i, result) in results {
        match result {
            Ok(p) => {
                passed += 1;
                for (k, v) in p.counts {
                    *total.counts.entry(k).or_default() += v;
                }
                total.banks.extend(p.banks);
                total.media.extend(p.media);
                total.files += p.files;
                total.prefab_paths += p.prefab_paths;
                total.weapon_paths += p.weapon_paths;
                total.serialized += p.serialized;
                total.resource_nodes += p.resource_nodes;
            }
            Err(e) => errors.push(json!({"source":jobs[i].rel,"error":e})),
        }
    }
    let audio = json!({"banks":total.banks,"media":total.media});
    let audio_check = if errors.is_empty() {
        Some(gda_core::verify_audio_manifest(&output, &audio)?)
    } else {
        None
    };
    gda_unity::raw::write_new(
        &output.join("audio-manifest.json"),
        &serde_json::to_vec_pretty(&audio)?,
    )?;
    let report = json!({"source_jobs":jobs.len(),"passed":passed,"serialized_files":total.serialized,"resource_nodes":total.resource_nodes,"raw_files":total.files,"counts":total.counts,"local_prefab_paths":total.prefab_paths,"local_weapon_paths":total.weapon_paths,"audio_verification":audio_check,"errors":errors,"status":if errors.is_empty(){"RAW_EXTRACTED"}else{"INCOMPLETE"}});
    gda_unity::raw::write_new(
        &output.join("report.json"),
        &serde_json::to_vec_pretty(&report)?,
    )?;
    if !errors.is_empty() {
        bail!(
            "incomplete extraction; report: {}",
            output.join("report.json").display()
        )
    }
    Ok(report)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_wrong_player_layout() {
        let mut h = vec![0; 20];
        h[8..12].copy_from_slice(&21u32.to_be_bytes());
        h.extend_from_slice(b"2019.4.26f1\0");
        assert!(validate_player_layout(&h).is_ok());
        h[16] = 1;
        assert!(validate_player_layout(&h).is_err());
        h[16] = 0;
        h[20] = b'3';
        assert!(validate_player_layout(&h).is_err());
    }
    #[test]
    fn standalone_node_manifest_includes_serialized_identity() {
        let node = standalone_node(
            "resources.assets",
            Path::new("sources/hash"),
            b"source bytes",
        );
        assert_eq!(node["node"], "resources.assets");
        assert_eq!(node["flags"], 4);
        assert_eq!(node["folder"], "sources/hash");
        assert_eq!(node["size"], 12);
        assert_eq!(node["sha256"], gda_core::sha256_bytes(b"source bytes"));
    }
    #[test]
    fn category_is_explicit_and_excludes_non_prefab_gameobjects() {
        assert_eq!(category(43, false), Some("mesh"));
        assert_eq!(category(28, false), Some("texture"));
        assert_eq!(category(74, false), Some("action"));
        assert_eq!(category(1, false), None);
        assert_eq!(category(1, true), Some("prefab"));
    }
    #[test]
    fn private_output_rejects_source_and_existing_directory() {
        let d = std::env::temp_dir().join(format!("gda-export-contract-{}", std::process::id()));
        std::fs::create_dir(&d).unwrap();
        let source = d.join("source");
        std::fs::create_dir(&source).unwrap();
        assert!(private_output(&source, &source.join("bad")).is_err());
        assert!(!source.join("bad").exists());
        assert!(private_output(&source, &d).is_err());
        let out = d.join("new");
        assert_eq!(
            private_output(&source, &out).unwrap(),
            out.canonicalize().unwrap()
        );
        assert!(private_output(&source, &out).is_err());
        std::fs::remove_dir_all(d).unwrap();
    }
}
