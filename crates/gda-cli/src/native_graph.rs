use anyhow::{ensure, Context, Result};
use gda_graph::{animator, material, pptr, renderer, resolver, transform};
use gda_unity::{external, names, raw, serialized};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, HashMap},
    fs::{self, File},
    io::{BufReader, BufWriter, Write},
    path::{Component, Path, PathBuf},
};
const CAP: u64 = 512 * 1024 * 1024;
struct Node {
    identity: resolver::FileIdentity,
    sha: String,
    node_sha: String,
    path: PathBuf,
    objects: Vec<serialized::ObjectInfo>,
    ids: HashMap<i64, i32>,
    externals: Vec<external::External>,
}
fn field<'a>(v: &'a Value, k: &str) -> Result<&'a str> {
    v[k].as_str().with_context(|| format!("missing {k}"))
}
fn safe(root: &Path, rel: &str) -> Result<PathBuf> {
    ensure!(
        !rel.is_empty()
            && !rel.contains('\\')
            && Path::new(rel)
                .components()
                .all(|c| matches!(c, Component::Normal(_))),
        "unsafe relative path"
    );
    let mut p = root.to_path_buf();
    for c in Path::new(rel).components() {
        p.push(c);
        ensure!(
            !p.symlink_metadata()?.file_type().is_symlink(),
            "symlink rejected"
        );
    }
    Ok(p)
}
fn read_json(path: &Path) -> Result<Value> {
    Ok(serde_json::from_reader(BufReader::new(File::open(path)?))?)
}
fn checked_bytes(path: &Path, hash: &str) -> Result<Vec<u8>> {
    ensure!(
        path.is_file()
            && !path.symlink_metadata()?.file_type().is_symlink()
            && path.metadata()?.len() <= CAP,
        "invalid input file"
    );
    let b = fs::read(path)?;
    ensure!(
        gda_core::sha256_bytes(&b) == hash,
        "serialized digest mismatch"
    );
    Ok(b)
}
fn read_node(root: &Path, source: &str, sha: &str, entry: &Value) -> Result<Node> {
    let path = safe(root, field(entry, "folder")?)?.join("serialized.assets");
    let node_sha = field(entry, "sha256")?.to_owned();
    let data = checked_bytes(&path, &node_sha)?;
    if crate::extract_native::builtin(source) {
        crate::extract_native::validate_builtin(source, sha)?;
        ensure!(
            sha == node_sha
                && Path::new(source).file_name().and_then(|n| n.to_str())
                    == Some(field(entry, "node")?),
            "player resource identity mismatch"
        );
    } else {
        crate::extract_native::validate_player_layout(&data)?;
    }
    let (objects, end, offset, be) = serialized::object_table(&data)?;
    let externals = external::externals(&data, end, offset, be)?;
    let ids = objects.iter().map(|o| (o.path_id, o.class_id)).collect();
    Ok(Node {
        identity: resolver::FileIdentity {
            source: source.into(),
            container: field(entry, "node")?.into(),
        },
        sha: sha.into(),
        node_sha,
        path,
        objects,
        ids,
        externals,
    })
}
fn load(root: &Path) -> Result<Vec<Node>> {
    let mut nodes = Vec::new();
    let mut dirs = fs::read_dir(root.join("sources"))?.collect::<std::io::Result<Vec<_>>>()?;
    dirs.sort_by_key(|d| d.path());
    for d in dirs {
        ensure!(d.file_type()?.is_dir(), "unexpected source entry");
        let dir = d.path();
        let meta = read_json(&dir.join("source.json"))?;
        let src = field(&meta, "source")?;
        let sha = field(&meta, "source_sha256")?;
        ensure!(gda_core::valid_sha(sha), "invalid source hash");
        let entries = meta["nodes"].as_array().context("missing nodes")?;
        if entries.is_empty() && dir.join("serialized.assets").is_file() {
            // Earlier standalone extraction manifest omitted the node. Exact original source hash is the digest.
            let relative = dir
                .strip_prefix(root)?
                .to_str()
                .context("relative path UTF8")?;
            let name = Path::new(src)
                .file_name()
                .and_then(|s| s.to_str())
                .context("source filename")?;
            nodes.push(read_node(
                root,
                src,
                sha,
                &json!({"folder":relative,"node":name,"sha256":sha}),
            )?);
        } else {
            for entry in entries.iter().filter(|n| n["flags"].as_u64() == Some(4)) {
                nodes.push(read_node(root, src, sha, entry)?);
            }
        }
    }
    nodes.sort_by(|a, b| {
        (&a.identity.source, &a.identity.container)
            .cmp(&(&b.identity.source, &b.identity.container))
    });
    ensure!(
        nodes.windows(2).all(|w| w[0].identity != w[1].identity),
        "duplicate serialized identity"
    );
    Ok(nodes)
}
pub(crate) fn supported(id: i32) -> bool {
    matches!(id, 1 | 4 | 21 | 23 | 33 | 95 | 114 | 137 | 221)
}
pub(crate) fn metadata(class: i32, data: &[u8]) -> Result<Value> {
    match class {
        4 => transform::parse(data),
        21 => material::parse(data),
        23 | 137 => renderer::parse(class, data),
        95 | 221 => animator::parse(class, data),
        1 | 33 | 114 => {
            let refs = pptr::references(class, data)?;
            Ok(
                json!({"name":names::name(class,data)?,"refs":refs.iter().map(|r|json!({"relation":r.relation,"file_id":r.file_id,"path_id":r.path_id})).collect::<Vec<_>>()}),
            )
        }
        _ => anyhow::bail!("unsupported class"),
    }
}
pub(crate) fn collect_refs(
    v: &Value,
    path: &str,
    refs: &mut Vec<(String, i32, i64)>,
) -> Result<()> {
    match v {
        Value::Object(m) => {
            if m.contains_key("file_id") && m.contains_key("path_id") {
                let file_id =
                    i32::try_from(m["file_id"].as_i64().context("invalid PPtr file_id")?)?;
                let id = m["path_id"].as_i64().context("invalid PPtr path_id")?;
                ensure!(file_id >= 0, "negative file_id");
                if id != 0 {
                    let name = m.get("relation").and_then(Value::as_str).unwrap_or(path);
                    refs.push((name.into(), file_id, id));
                }
                return Ok(());
            }
            for (k, x) in m {
                let p = if path.is_empty() {
                    k.clone()
                } else {
                    format!("{path}.{k}")
                };
                collect_refs(x, &p, refs)?;
            }
        }
        Value::Array(a) => {
            for (i, x) in a.iter().enumerate() {
                collect_refs(x, &format!("{path}[{i}]"), refs)?;
            }
        }
        _ => {}
    }
    Ok(())
}
fn target(
    file: usize,
    file_id: i32,
    id: i64,
    nodes: &[Node],
    ext: &[Vec<Result<usize, String>>],
) -> Result<(usize, i32), String> {
    let dest = if file_id == 0 {
        file
    } else {
        *ext[file]
            .get(file_id as usize - 1)
            .ok_or("missing external file ID")?
            .as_ref()
            .map_err(Clone::clone)?
    };
    let class = *nodes[dest].ids.get(&id).ok_or("target path ID absent")?;
    Ok((dest, class))
}
pub fn build(root: &Path, out: &Path) -> Result<Value> {
    let root = root.canonicalize()?;
    ensure!(
        read_json(&root.join("report.json"))?["status"] == "RAW_EXTRACTED",
        "raw extraction incomplete"
    );
    let out = out
        .parent()
        .context("output parent")?
        .canonicalize()?
        .join(out.file_name().context("output name")?);
    ensure!(!out.starts_with(&root), "output inside input");
    let nodes = load(&root)?;
    let identities: Vec<_> = nodes.iter().map(|n| n.identity.clone()).collect();
    let ext: Vec<Vec<Result<usize, String>>> = nodes
        .iter()
        .map(|n| {
            n.externals
                .iter()
                .map(|e| {
                    resolver::resolve(&n.identity, &e.path, e.guid, &identities).and_then(|dest| {
                        identities
                            .iter()
                            .position(|x| x == dest)
                            .ok_or("resolved identity absent".into())
                    })
                })
                .collect()
        })
        .collect();
    fs::create_dir(&out)?;
    let files:Vec<_>=nodes.iter().enumerate().map(|(i,n)|json!({"file_index":i,"source":n.identity.source,"container":n.identity.container,"source_sha256":n.sha,"serialized_sha256":n.node_sha,"object_count":n.objects.len(),"externals":n.externals.iter().zip(&ext[i]).map(|(e,r)|json!({"file_id":e.file_id,"path":e.path,"guid":e.guid,"kind":e.kind,"target_file":r.as_ref().ok(),"unresolved":r.as_ref().err()})).collect::<Vec<_>>()})).collect();
    raw::write_new(&out.join("files.json"), &serde_json::to_vec_pretty(&files)?)?;
    let mut objects = BufWriter::new(
        File::options()
            .write(true)
            .create_new(true)
            .open(out.join("objects.jsonl"))?,
    );
    let mut edges = BufWriter::new(
        File::options()
            .write(true)
            .create_new(true)
            .open(out.join("edges.jsonl"))?,
    );
    let mut errors = BufWriter::new(
        File::options()
            .write(true)
            .create_new(true)
            .open(out.join("errors.jsonl"))?,
    );
    let (mut total, mut parsed, mut failed, mut resolved, mut unresolved) =
        (0u64, 0u64, 0u64, 0u64, 0u64);
    let mut byclass = BTreeMap::<i32, [u64; 2]>::new();
    let mut reasons = BTreeMap::<String, u64>::new();
    for (i, n) in nodes.iter().enumerate() {
        if crate::extract_native::builtin(&n.identity.source) {
            continue;
        }
        let bytes = checked_bytes(&n.path, &n.node_sha)?;
        for o in &n.objects {
            if !supported(o.class_id) {
                continue;
            }
            total += 1;
            let raw = raw::slice(&bytes, o.offset, o.size)?;
            let result = metadata(o.class_id, raw).and_then(|m| {
                let mut refs = Vec::new();
                collect_refs(&m, "", &mut refs)?;
                Ok((m, refs))
            });
            let (m, refs) = match result {
                Ok(v) => {
                    parsed += 1;
                    byclass.entry(o.class_id).or_default()[0] += 1;
                    v
                }
                Err(e) => {
                    failed += 1;
                    byclass.entry(o.class_id).or_default()[1] += 1;
                    writeln!(
                        errors,
                        "{}",
                        json!({"file_index":i,"path_id":o.path_id,"class_id":o.class_id,"error":format!("{e:#}")})
                    )?;
                    continue;
                }
            };
            writeln!(
                objects,
                "{}",
                json!({"file_index":i,"path_id":o.path_id,"class_id":o.class_id,"metadata":m})
            )?;
            for (relation, file_id, id) in refs {
                let result = target(i, file_id, id, &nodes, &ext);
                let (to, reason) = match result {
                    Ok((dest, class)) => {
                        resolved += 1;
                        (
                            json!({"file_index":dest,"path_id":id,"class_id":class}),
                            Value::Null,
                        )
                    }
                    Err(reason) => {
                        unresolved += 1;
                        *reasons.entry(reason.clone()).or_default() += 1;
                        (Value::Null, json!(reason))
                    }
                };
                writeln!(
                    edges,
                    "{}",
                    json!({"from_file":i,"from_path_id":o.path_id,"relation":relation,"file_id":file_id,"path_id":id,"target":to,"unresolved":reason})
                )?;
            }
        }
        objects.flush()?;
        edges.flush()?;
        errors.flush()?;
        eprintln!(
            "graph {}/{} {} parsed={} failed={} resolved={} unresolved={}",
            i + 1,
            nodes.len(),
            n.identity.container,
            parsed,
            failed,
            resolved,
            unresolved
        );
    }
    let report = json!({"serialized_files":nodes.len(),"total_source_objects":nodes.iter().map(|n|n.objects.len()).sum::<usize>(),"supported_class_objects":total,"parsed":parsed,"parse_errors":failed,"resolved_edges":resolved,"unresolved_edges":unresolved,"class_counts_pass_fail":byclass,"unresolved_reasons":reasons,"scope":"selected Unity classes only; reference edges not complete dependency closure"});
    raw::write_new(
        &out.join("report.json"),
        &serde_json::to_vec_pretty(&report)?,
    )?;
    Ok(report)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn pointer_collection_keeps_exact_signed_id_and_nulls() {
        let mut refs = Vec::new();
        collect_refs(
            &json!({"materials":[{"file_id":2,"path_id":-99},{"file_id":0,"path_id":0}]}),
            "",
            &mut refs,
        )
        .unwrap();
        assert_eq!(refs, vec![("materials[0]".to_string(), 2, -99)]);
        assert!(collect_refs(&json!({"file_id":-1,"path_id":3}), "", &mut refs).is_err());
    }
}
