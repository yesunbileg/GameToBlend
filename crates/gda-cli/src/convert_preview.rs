use anyhow::{bail, ensure, Context, Result};
use gda_unity::{decode, geometry, mesh, mesh_tail, texture};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, HashSet},
    fs::{self, File},
    io::{BufRead, BufReader, Read, Seek, SeekFrom, Write},
    path::{Component, Path, PathBuf},
};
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
    Ok(serde_json::from_reader(BufReader::new(File::open(path)?))?)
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
    archive: BTreeMap<(String, String), Resource>,
    standalone: BTreeMap<String, Resource>,
    verified: HashSet<PathBuf>,
}
impl Resources {
    fn load(root: &Path) -> Result<Self> {
        let mut result = Self {
            archive: BTreeMap::new(),
            standalone: BTreeMap::new(),
            verified: HashSet::new(),
        };
        for d in fs::read_dir(root.join("sources"))? {
            let p = d?.path();
            ensure!(
                p.is_dir() && !p.symlink_metadata()?.file_type().is_symlink(),
                "invalid source directory"
            );
            let m = read_json(&p.join("source.json"))?;
            let source = field(&m, "source")?;
            for n in m["nodes"].as_array().context("missing nodes")? {
                if n["flags"].as_u64() == Some(4) {
                    continue;
                }
                let node = field(n, "node")?;
                let path = checked_path(root, field(n, "folder")?)?.join("resource.bin");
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
                parent == container && !name.contains('/') && !name.contains('\\'),
                "archive resource identity mismatch"
            );
            self.archive
                .get(&(source.into(), name.into()))
                .context("archive resource absent")?
        } else {
            ensure!(
                !path.contains('/')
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
fn row_convert(row: &Value, root: &Path, out: &Path, resources: &mut Resources) -> Result<Value> {
    let source = field(row, "source")?;
    let container = field(row, "container")?;
    let category = field(row, "category")?;
    let raw = fs::read(checked_path(root, field(row, "file")?)?)?;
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
            let t = texture::parse(&raw)?;
            ensure!(t.width > 0 && t.height > 0, "empty texture");
            ensure!(
                t.image_count == 1 && t.dimension == 2,
                "unsupported texture dimension or array"
            );
            let payload;
            if t.stream_size > 0 {
                payload = resources.get(
                    source,
                    container,
                    t.stream_path,
                    t.stream_offset,
                    t.stream_size,
                )?;
            } else {
                payload = t.inline.to_vec();
            }
            let pixels = decode::texture_rgba(&t, &payload)?;
            let bytes = png_bytes(t.width, t.height, pixels)?;
            let rel = format!("Textures/{id}.png");
            gda_unity::raw::write_new(&out.join(&rel), &bytes)?;
            Ok(
                json!({"file":rel,"sha256":gda_core::sha256_bytes(&bytes),"width":t.width,"height":t.height,"format":t.format,"mips":t.mips,"color_space":t.color_space,"status":"BASE_MIP_PNG","source_payload_sha256":gda_core::sha256_bytes(&payload)}),
            )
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
            let p = n?.path().join("objects.jsonl");
            if p.is_file() {
                files.push(p)
            }
        }
    }
    files.sort();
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
        for line in BufReader::new(File::open(f)?).lines() {
            let row: Value = serde_json::from_str(&line?)?;
            let cat = field(&row, "category")?;
            if !matches!(cat, "mesh" | "texture") {
                continue;
            }
            attempted += 1;
            let result = row_convert(&row, &root, &out, &mut resources);
            let r = match result {
                Ok(v) => {
                    *counts.entry(cat.into()).or_default() += 1;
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
                json!({"source":row["source"],"source_sha256":row["source_sha256"],"container":row["container"],"path_id":row["path_id"],"category":cat,"name":row["name"],"raw_file":row["file"],"raw_sha256":row["sha256"],"result":r})
            )?;
            if attempted % 100 == 0 {
                manifest.flush()?;
                eprintln!("converted {attempted} records, exported {:?}", counts);
            }
        }
    }
    manifest.flush()?;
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
    for l in BufReader::new(File::open(converted.join("manifest.jsonl"))?).lines() {
        let r: Value = serde_json::from_str(&l?)?;
        // A BC7 PNG contains only the top level. Keep the original compressed
        // mip chain available through the same DDS export as before.
        let preview = &r["result"];
        let bc7_png = preview["status"] == "BASE_MIP_PNG" && preview["format"] == 25;
        if r["category"] != "texture" || !(preview["status"] == "HOLD" || bc7_png) {
            continue;
        }
        let result = (|| -> Result<Value> {
            let raw = fs::read(checked_path(&root, field(&r, "raw_file")?)?)?;
            ensure!(
                gda_core::sha256_bytes(&raw) == field(&r, "raw_sha256")?,
                "raw hash mismatch"
            );
            let t = texture::parse(&raw)?;
            ensure!(t.width > 0 && t.height > 0, "empty texture");
            ensure!(
                matches!(t.format, 17 | 24 | 25),
                "unsupported format {}",
                t.format
            );
            ensure!(
                t.image_count == 1 && t.dimension == 2,
                "unsupported dimension"
            );
            let payload = if t.stream_size > 0 {
                resources.get(
                    field(&r, "source")?,
                    field(&r, "container")?,
                    t.stream_path,
                    t.stream_offset,
                    t.stream_size,
                )?
            } else {
                t.inline.to_vec()
            };
            ensure!(
                t.complete_image_size as usize == payload.len(),
                "completeImageSize mismatch"
            );
            let digest = gda_core::sha256_bytes(&payload);
            if bc7_png {
                ensure!(
                    t.format == 25 && field(preview, "source_payload_sha256")? == digest,
                    "BC7 source does not match preview"
                );
            }
            let d = gda_unity::dds::package(t.width, t.height, t.mips, t.format, &payload)?;
            let id = gda_core::sha256_bytes(&serde_json::to_vec(&json!([
                r["source_sha256"],
                r["container"],
                r["path_id"]
            ]))?);
            let file = format!("{id}.dds");
            gda_unity::raw::write_new(&out.join(&file), &d.bytes)?;
            ensure!(
                fs::read(out.join(&file))?[148..] == payload,
                "DDS payload differs"
            );
            Ok(
                json!({"file":file,"sha256":gda_core::sha256_bytes(&d.bytes),"payload_sha256":digest,"width":t.width,"height":t.height,"mips":t.mips,"dxgi":d.dxgi,"source_format":t.format,"source_color_space":t.color_space,"mip_sizes":d.mip_sizes,"status":"DDS_SOURCE_PAYLOAD","orientation":"Unity stored rows; not transformed; color space metadata preserved separately"}),
            )
        })();
        let result = match result {
            Ok(v) => v,
            Err(e) => json!({"status":"HOLD","reason":format!("{e:#}")}),
        };
        report.push(json!({"source":r["source"],"source_sha256":r["source_sha256"],"container":r["container"],"path_id":r["path_id"],"name":r["name"],"result":result}));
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
        json!({"dds_files":n,"held":report.len()-n,"status":"CONTAINER_EXPORT_NOT_BLENDER_VERIFIED"}),
    )
}
