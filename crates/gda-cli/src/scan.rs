use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    fs::{self, File},
    io::Read,
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};
const CAP: usize = 512 * 1024 * 1024;
type Counts = BTreeMap<i32, u64>;
struct Job {
    rel: String,
    path: PathBuf,
    bundle: bool,
    size: u64,
    sha: String,
}
fn read_job(job: &Job) -> Result<(usize, Counts)> {
    ensure!(job.size <= CAP as u64, "source cap");
    let data = fs::read(&job.path)?;
    ensure!(
        data.len() as u64 == job.size && gda_core::sha256_bytes(&data) == job.sha,
        "source changed from baseline"
    );
    let mut c = Counts::new();
    let mut n = 0;
    let mut collect = |bytes: &[u8]| -> Result<()> {
        let objs = gda_unity::serialized::objects(bytes)?;
        n += 1;
        for o in objs {
            *c.entry(o.class_id).or_insert(0) += 1;
        }
        Ok(())
    };
    if job.bundle {
        let b = gda_unity::unityfs::parse(&data, CAP)?;
        for node in &b.nodes {
            if node.flags & 4 != 0 {
                collect(&b.data[node.offset..node.offset + node.size])
                    .with_context(|| format!("node {}", node.path))?;
            }
        }
        ensure!(n > 0, "no serialized nodes");
    } else {
        collect(&data)?;
    }
    Ok((n, c))
}
pub fn scan(root: &Path, report: &Value) -> Result<Value> {
    let root = root.canonicalize()?;
    let mut jobs = Vec::new();
    for f in report["files"]
        .as_array()
        .context("missing baseline files")?
    {
        let rel = f["path"].as_str().context("source path")?;
        if !rel.starts_with("mognol/") {
            continue;
        }
        let path = root.join(rel).canonicalize()?;
        ensure!(path.starts_with(&root), "source path escape");
        let size = path.metadata()?.len();
        if size < 20 {
            continue;
        }
        let mut file = File::open(&path)?;
        let mut header = [0u8; 20];
        file.read_exact(&mut header)?;
        let bundle = header.starts_with(b"UnityFS\0");
        let single = path.extension().is_some_and(|x| x == "assets")
            || path
                .file_name()
                .is_some_and(|x| x == "globalgamemanagers" || x == "level0" || x == "level1");
        if !bundle && !single {
            continue;
        }
        ensure!(
            Some(size) == f["size"].as_u64(),
            "source size changed: {rel}"
        );
        jobs.push(Job {
            rel: rel.into(),
            path,
            bundle,
            size,
            sha: f["sha256"].as_str().context("source hash")?.into(),
        });
    }
    jobs.sort_by_key(|j| std::cmp::Reverse(j.size));
    let next = AtomicUsize::new(0);
    let results = std::thread::scope(|s| {
        let mut handles = Vec::new();
        for _ in 0..4.min(jobs.len()) {
            handles.push(s.spawn(|| {
                let mut results = Vec::new();
                loop {
                    let i = next.fetch_add(1, Ordering::Relaxed);
                    let Some(j) = jobs.get(i) else { break };
                    let result = read_job(j).map_err(|e| format!("{e:#}"));
                    eprintln!(
                        "scan {}/{} {} {}",
                        i + 1,
                        jobs.len(),
                        j.rel,
                        if result.is_ok() { "OK" } else { "ERROR" }
                    );
                    results.push((i, result));
                }
                results
            }));
        }
        let mut all = Vec::new();
        for h in handles {
            all.extend(
                h.join()
                    .map_err(|_| anyhow::anyhow!("scan worker panicked"))?,
            );
        }
        Ok::<_, anyhow::Error>(all)
    })?;
    let mut counts = Counts::new();
    let mut containers = 0;
    let mut serialized = 0;
    let mut failures = Vec::new();
    let mut sources = Vec::new();
    for (i, result) in results {
        let rel = &jobs[i].rel;
        match result {
            Ok((n, c)) => {
                containers += 1;
                serialized += n;
                sources.push(json!({"source":rel,"objects":c.values().sum::<u64>(),"classes":c}));
                for (k, v) in c {
                    *counts.entry(k).or_insert(0) += v;
                }
            }
            Err(e) => failures.push(json!({"source":rel,"error":e})),
        }
    }
    sources.sort_by(|a, b| a["source"].as_str().cmp(&b["source"].as_str()));
    failures.sort_by(|a, b| a["source"].as_str().cmp(&b["source"].as_str()));
    Ok(
        json!({"containers":containers,"serialized_files":serialized,"objects":counts.values().sum::<u64>(),"class_counts":counts,"errors":failures,"sources":sources}),
    )
}
