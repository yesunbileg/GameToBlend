mod strict;
pub(crate) mod texture_files;
use crate::backend::{asset_id, GAME};
use anyhow::{bail, ensure, Context, Result};
use gda_unity::{decode, geometry, mesh, mesh_tail, texture};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, HashSet},
    fs::{self, File},
    io::{BufRead, BufReader, Read, Seek, SeekFrom, Write},
    path::{Component, Path, PathBuf},
};
use texture_files::path_id;
fn checked_path(root: &Path, rel: &str) -> Result<PathBuf> {
    ensure!(
        !rel.is_empty()
            && !rel.contains('\\')
            && Path::new(rel)
                .components()
                .all(|c| matches!(c, Component::Normal(_))),
        "unsafe path"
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
    let info = path.symlink_metadata()?;
    ensure!(
        info.is_file() && info.len() <= 8 << 20,
        "invalid JSON metadata"
    );
    strict::parse(&fs::read(path)?)
}
fn field<'a>(v: &'a Value, k: &str) -> Result<&'a str> {
    v[k].as_str().with_context(|| format!("missing {k}"))
}
#[derive(Clone)]
struct Resource {
    path: PathBuf,
    sha: String,
    size: u64,
}
struct Resources {
    sources: BTreeMap<String, String>,
    serialized: BTreeMap<(String, String), PathBuf>,
    build: String,
    archive: BTreeMap<(String, String), Resource>,
    standalone: BTreeMap<String, Resource>,
    verified: HashSet<PathBuf>,
}
impl Resources {
    fn load(root: &Path) -> Result<Self> {
        let mut result = Self {
            sources: BTreeMap::new(),
            serialized: BTreeMap::new(),
            build: String::new(),
            archive: BTreeMap::new(),
            standalone: BTreeMap::new(),
            verified: HashSet::new(),
        };
        let mut folders = HashSet::new();
        for d in fs::read_dir(checked_path(root, "sources")?)? {
            let p = d?.path();
            ensure!(
                p.is_dir() && !p.symlink_metadata()?.file_type().is_symlink(),
                "invalid source directory"
            );
            let m = read_json(&p.join("source.json"))?;
            let source = field(&m, "source")?;
            let sha = field(&m, "source_sha256")?;
            ensure!(
                gda_core::valid_sha(sha)
                    && result.sources.insert(source.into(), sha.into()).is_none(),
                "duplicate source or bad digest"
            );
            for n in m["nodes"].as_array().context("missing nodes")? {
                let node = field(n, "node")?;
                let folder = field(n, "folder")?;
                let dir = checked_path(root, folder)?;
                ensure!(
                    dir.starts_with(&p) && dir.is_dir() && folders.insert(dir.clone()),
                    "invalid or duplicate node folder"
                );
                if n["flags"].as_u64().is_some_and(|v| v & 4 != 0) {
                    ensure!(
                        result
                            .serialized
                            .insert((source.into(), node.into()), PathBuf::from(folder))
                            .is_none(),
                        "duplicate serialized member"
                    );
                    continue;
                }
                let path = dir.join("resource.bin");
                ensure!(
                    path.is_file() && !path.symlink_metadata()?.file_type().is_symlink(),
                    "invalid resource file"
                );
                let r = Resource {
                    path,
                    sha: field(n, "sha256")?.into(),
                    size: n["size"].as_u64().context("size")?,
                };
                if n["flags"].is_null() {
                    ensure!(
                        result.standalone.insert(node.into(), r).is_none(),
                        "duplicate resource"
                    );
                } else {
                    ensure!(
                        result
                            .archive
                            .insert((source.into(), node.into()), r)
                            .is_none(),
                        "duplicate archive resource"
                    );
                }
            }
        }
        // Legacy source.json omits the compressed file size. Recover the
        // native build digest only for the exact pinned path/SHA set. Partial
        // or custom raw dumps are scoped separately, never to the full build.
        let baseline: Value = serde_json::from_str(include_str!("../../../docs/baseline.json"))?;
        let mut known = BTreeMap::new();
        for f in baseline["files"].as_array().context("baseline")? {
            let path = field(f, "path")?;
            if crate::backend::selected(path) {
                known.insert(
                    path,
                    (
                        f["size"].as_u64().context("baseline size")?,
                        field(f, "sha256")?,
                    ),
                );
            }
        }
        let pinned = result.sources.len() == known.len()
            && known
                .iter()
                .all(|(name, (_, sha))| result.sources.get(*name).is_some_and(|v| v == sha));
        result.build = gda_core::sha256_bytes(&if pinned {
            serde_json::to_vec(&known)?
        } else {
            serde_json::to_vec(&("raw-v1", &result.sources))?
        });
        Ok(result)
    }
    fn get(
        &mut self,
        source: &str,
        container: &str,
        path: &str,
        offset: u32,
        size: u32,
    ) -> Result<Vec<u8>> {
        ensure!(
            size > 0 && size <= 256 * 1024 * 1024,
            "invalid resource length"
        );
        let resource = if let Some(rest) = path.strip_prefix("archive:/") {
            let (parent, name) = rest
                .split_once('/')
                .context("invalid archive resource path")?;
            ensure!(
                parent == container
                    && !matches!(name, "" | "." | "..")
                    && !name.contains(['/', '\\', ':']),
                "archive resource identity mismatch"
            );
            self.archive
                .get(&(source.into(), name.into()))
                .context("archive resource absent")?
        } else {
            ensure!(
                !path.is_empty()
                    && !path.contains('/')
                    && !path.contains('\\')
                    && !path.contains(':')
                    && path != "."
                    && path != "..",
                "unsupported standalone resource path"
            );
            let parent = Path::new(source).parent().context("source parent")?;
            let rel = parent.join(path);
            self.standalone
                .get(rel.to_str().context("resource UTF8")?)
                .context("standalone resource absent")?
        }
        .clone();
        if !self.verified.contains(&resource.path) {
            ensure!(
                resource.path.metadata()?.len() == resource.size
                    && gda_core::sha256_file(&resource.path)? == resource.sha,
                "resource integrity failure"
            );
            self.verified.insert(resource.path.clone());
        }
        ensure!(
            u64::from(offset) + u64::from(size) <= resource.size,
            "resource range out of bounds"
        );
        let mut f = File::open(resource.path)?;
        f.seek(SeekFrom::Start(offset.into()))?;
        let mut b = vec![0; size as usize];
        f.read_exact(&mut b)?;
        Ok(b)
    }
}
pub(crate) fn png_bytes(w: u32, h: u32, mut pixels: Vec<u8>) -> Result<Vec<u8>> {
    let row = w as usize * 4;
    ensure!(pixels.len() == row * h as usize, "pixel length mismatch");
    for y in 0..h as usize / 2 {
        let other = h as usize - 1 - y;
        let (a, b) = pixels.split_at_mut(other * row);
        a[y * row..(y + 1) * row].swap_with_slice(&mut b[..row]);
    }
    let mut out = Vec::new();
    {
        let mut enc = png::Encoder::new(&mut out, w, h);
        enc.set_color(png::ColorType::Rgba);
        enc.set_depth(png::BitDepth::Eight);
        let mut writer = enc.write_header()?;
        writer.write_image_data(&pixels)?;
        writer.finish()?;
    }
    Ok(out)
}
fn row_convert(
    row: &Value,
    root: &Path,
    out: &Path,
    resources: &mut Resources,
    blocks: Option<&Path>,
) -> Result<Value> {
    let source = field(row, "source")?;
    let container = field(row, "container")?;
    let category = field(row, "category")?;
    let raw_path = checked_path(root, field(row, "file")?)?;
    ensure!(
        raw_path.is_file() && raw_path.metadata()?.len() <= 512 << 20,
        "invalid raw file"
    );
    let raw = fs::read(raw_path)?;
    ensure!(
        Some(raw.len() as u64) == row["size"].as_u64()
            && gda_core::sha256_bytes(&raw) == field(row, "sha256")?,
        "raw integrity mismatch"
    );
    let id = gda_core::sha256_bytes(&serde_json::to_vec(&json!([
        row["source_sha256"],
        row["container"],
        row["path_id"]
    ]))?);
    match category {
        "texture" => {
            let key = resources.key(row)?;
            let t = texture::parse(&raw)?;
            let data = resources.payload(row, &t)?;
            texture_files::save(out, &key, &t, &data, blocks)
        }
        "mesh" => {
            let m = mesh::parse(&raw)?;
            let t = mesh_tail::parse(&raw, m.tail_offset)?;
            ensure!(
                t.packed_counts.iter().all(|x| *x == 0),
                "packed mesh requires native decompression"
            );
            let data;
            if t.size > 0 {
                data = resources.get(source, container, t.path, t.offset, t.size)?;
            } else {
                data = m.vertex_data.to_vec();
            }
            let g = geometry::decode(&m, &data)?;
            let mut bytes = Vec::new();
            geometry::obj(&g, &mut bytes)?;
            let rel = format!("Meshes/{id}.obj");
            gda_unity::raw::write_new(&out.join(&rel), &bytes)?;
            Ok(
                json!({"file":rel,"sha256":gda_core::sha256_bytes(&bytes),"vertices":g.positions.len(),"triangles":g.groups.iter().map(|g|g.len()).sum::<usize>(),"submeshes":g.groups.len(),"normals":g.normals.is_some(),"uv0":g.uv.is_some(),"status":"GEOMETRY_PREVIEW","source_vertex_sha256":gda_core::sha256_bytes(&data)}),
            )
        }
        _ => bail!("unsupported category"),
    }
}
pub fn convert(root: &Path, out: &Path) -> Result<Value> {
    convert_with_blocks(root, out, None)
}
pub fn convert_with_blocks(root: &Path, out: &Path, blocks: Option<&Path>) -> Result<Value> {
    if let Some(p) = blocks {
        ensure!(
            p.symlink_metadata()?.is_dir(),
            "expected a real Crunch block directory"
        );
    }
    let root = root.canonicalize()?;
    let parent = out.parent().context("output parent")?.canonicalize()?;
    let out = parent.join(out.file_name().context("output name")?);
    ensure!(!out.starts_with(&root), "output inside raw source");
    ensure!(
        read_json(&root.join("report.json"))?["status"] == "RAW_EXTRACTED",
        "raw extraction not complete"
    );
    let mut resources = Resources::load(&root)?;
    fs::create_dir(&out)?;
    fs::create_dir(out.join("Meshes"))?;
    fs::create_dir(out.join("Textures"))?;
    let mut files = Vec::new();
    for dir in fs::read_dir(root.join("sources"))? {
        let dir = dir?.path();
        let p = dir.join("objects.jsonl");
        if p.is_file() {
            files.push(p)
        }
        for n in fs::read_dir(&dir)? {
            let child = n?;
            ensure!(!child.file_type()?.is_symlink(), "source node symlink");
            let p = child.path().join("objects.jsonl");
            if p.is_file() {
                files.push(p)
            }
        }
    }
    files.sort();
    let mut descriptors = Vec::new();
    let mut texture_ids = HashSet::new();
    let mut manifest = std::io::BufWriter::new(
        File::options()
            .write(true)
            .create_new(true)
            .open(out.join("manifest.jsonl"))?,
    );
    let mut counts = BTreeMap::<String, u64>::new();
    let mut errors = BTreeMap::<String, u64>::new();
    let mut attempted = 0u64;
    for f in files {
        ensure!(f.symlink_metadata()?.is_file(), "invalid object manifest");
        for line in BufReader::new(File::open(f)?).lines() {
            let row = strict::parse(line?.as_bytes())?;
            let cat = field(&row, "category")?;
            if !matches!(cat, "mesh" | "texture") {
                continue;
            }
            attempted += 1;
            let path = path_id(&row)?.to_string();
            let id = if cat == "texture" {
                let id = resources.key(&row).ok().map(|key| asset_id(&key, None));
                if let Some(id) = &id {
                    ensure!(texture_ids.insert(id.clone()), "duplicate texture ID");
                }
                id
            } else {
                None
            };
            let result = row_convert(&row, &root, &out, &mut resources, blocks);
            let r = match result {
                Ok(v) => {
                    *counts.entry(cat.into()).or_default() += 1;
                    if cat == "texture" {
                        descriptors.push(v["descriptor"].clone());
                    }
                    v
                }
                Err(e) => {
                    let reason = format!("{e:#}");
                    *errors.entry(reason.clone()).or_default() += 1;
                    json!({"status":"HOLD","reason":reason})
                }
            };
            writeln!(
                manifest,
                "{}",
                json!({"source":row["source"],"source_sha256":row["source_sha256"],"container":row["container"],"path_id":path,"build_id":resources.build,"texture_id":id,"category":cat,"name":row["name"],"raw_file":row["file"],"raw_sha256":row["sha256"],"result":r})
            )?;
            if attempted % 100 == 0 {
                manifest.flush()?;
                eprintln!("converted {attempted} records, exported {:?}", counts);
            }
        }
    }
    manifest.flush()?;
    if !descriptors.is_empty() {
        let files: Vec<_> = descriptors
            .iter()
            .map(|d| {
                json!({"file":d["file"],"sha256":d["sha256"],
            "type":if d["encoding"]=="PNG"{"png"}else{"exr"}})
            })
            .collect();
        let packet = json!({"schema":"gdatb.manifest.v1","game_id":GAME,"build_id":resources.build,
                         "files":files,"textures":descriptors,"runtime_verified":false});
        gda_unity::raw::write_new(
            &out.join("Textures/manifest.json"),
            &serde_json::to_vec(&packet)?,
        )?;
    }
    let summary = json!({"attempted":attempted,"exported":counts,"held":errors.values().sum::<u64>(),"hold_reasons":errors,"status":"PARTIAL_ASSET_FORMAT_EXPORT_NOT_READY"});
    gda_unity::raw::write_new(
        &out.join("report.json"),
        &serde_json::to_vec_pretty(&summary)?,
    )?;
    Ok(summary)
}

pub fn package_textures(root: &Path, converted: &Path, out: &Path) -> Result<Value> {
    let root = root.canonicalize()?;
    let converted = converted.canonicalize()?;
    let parent = out.parent().context("output parent")?.canonicalize()?;
    let out = parent.join(out.file_name().context("output name")?);
    ensure!(
        !out.starts_with(&root) && !out.starts_with(&converted),
        "output inside input"
    );
    ensure!(
        read_json(&converted.join("report.json"))?["status"]
            == "PARTIAL_ASSET_FORMAT_EXPORT_NOT_READY",
        "invalid converted input"
    );
    let mut resources = Resources::load(&root)?;
    fs::create_dir(&out)?;
    let mut report = Vec::new();
    let mut seen = HashSet::new();
    let mut not_dds = 0u64;
    let file = checked_path(&converted, "manifest.jsonl")?;
    ensure!(file.is_file(), "invalid input manifest");
    for l in BufReader::new(File::open(file)?).lines() {
        let r = strict::parse(l?.as_bytes())?;
        if r["category"] != "texture" {
            continue;
        }
        let key = resources.key(&r);
        let id = key.as_ref().ok().map(|k| asset_id(k, None));
        if let Some(id) = &id {
            ensure!(seen.insert(id.clone()), "duplicate texture ID");
        }
        let result = texture_files::package(&r, &root, &converted, &out, &mut resources);
        let result = match result {
            Ok(Some(v)) => v,
            Ok(None) => {
                not_dds += 1;
                continue;
            }
            Err(e) => json!({"status":"HOLD","reason":format!("{e:#}")}),
        };
        report.push(json!({"source":r["source"],"source_sha256":r["source_sha256"],"container":r["container"],"path_id":path_id(&r)?.to_string(),"texture_id":id,"name":r["name"],"result":result}));
    }
    let n = report
        .iter()
        .filter(|r| r["result"]["status"] == "DDS_SOURCE_PAYLOAD")
        .count();
    gda_unity::raw::write_new(
        &out.join("manifest.json"),
        &serde_json::to_vec_pretty(&report)?,
    )?;
    Ok(
        json!({"dds_files":n,"not_dds":not_dds,"held":report.len()-n,"status":"CONTAINER_EXPORT_NOT_BLENDER_VERIFIED"}),
    )
}

#[cfg(test)]
mod tests;
