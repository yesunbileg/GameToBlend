//! Read the pinned player's files directly. No player, editor, export or disk cache.
mod census;
mod graph;
mod http;
pub(crate) mod offline;
pub(crate) mod skin_source;
pub(crate) mod rig_source;
pub(crate) mod scene;
pub(crate) mod static_packet;
pub(crate) mod static_worker;
#[cfg(test)]
mod tests;
#[cfg(test)]
mod texture_inventory;
pub(crate) mod texture_v2;

use crate::{extract_native, recover_audio};
use anyhow::{ensure, Context, Result};
use gda_core::{sha256_bytes, AssetKey};
use gda_graph::resolver;
use gda_runtime::correlate::{Binding, Lookup};
use gda_unity::{
    container, external, names, raw,
    serialized::{self, ObjectInfo},
    unityfs,
};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, HashMap},
    fs,
    path::{Component, Path},
};

pub(crate) const GAME: &str = "wz2";
const CAP: usize = 512 * 1024 * 1024;
type Object = (usize, i64);

struct Member {
    identity: resolver::FileIdentity,
    sha: String,
    data: Vec<u8>,
    table: Vec<ObjectInfo>,
    externals: Vec<external::External>,
    targets: Vec<Result<usize, String>>,
}

impl Member {
    fn object(&self, path: i64) -> Option<&ObjectInfo> {
        self.table
            .binary_search_by_key(&path, |o| o.path_id)
            .ok()
            .map(|i| &self.table[i])
    }
}

struct Asset {
    id: String,
    key: AssetKey,
    member: usize,
    category: &'static str,
    name: String,
    authored: Vec<String>,
    media_id: Option<u32>,
    sha256: String,
    offset: usize,
    size: usize,
}

impl Asset {
    fn info(&self) -> Value {
        // JavaScript cannot safely round-trip a signed 64-bit Unity path ID.
        json!({"id":self.id,"name":self.name,"type":self.category,"sha256":self.sha256,
            "size":self.size,"source_sha256":self.key.sha(),"member":self.key.file(),
            "path_id":self.key.id().to_string(),"authored_paths":self.authored,"media_id":self.media_id})
    }
}

#[derive(Default)]
struct Library {
    build: String,
    sources: usize,
    files: Vec<Member>,
    resources: HashMap<(String, String), Vec<u8>>,
    assets: BTreeMap<String, Asset>,
    instances: HashMap<String, Asset>,
    scenes: BTreeMap<String, Vec<String>>,
    objects: HashMap<Object, String>,
    counts: BTreeMap<&'static str, usize>,
}

pub(crate) fn asset_id(key: &AssetKey, media: Option<u32>) -> String {
    sha256_bytes(&serde_json::to_vec(&(key, media)).expect("serializable asset identity"))
}

fn verified(root: &Path, relative: &str, size: u64, sha: &str) -> Result<Vec<u8>> {
    let mut path = root.to_path_buf();
    for p in Path::new(relative).components() {
        ensure!(matches!(p, Component::Normal(_)), "unexpected path");
        path.push(p);
        ensure!(!path.symlink_metadata()?.is_symlink(), "source symlink");
    }
    ensure!(
        path.is_file() && size <= CAP as u64 && path.metadata()?.len() == size,
        "wrong size"
    );
    let data = fs::read(path)?;
    ensure!(
        data.len() as u64 == size && sha256_bytes(&data) == sha,
        "source digest mismatch"
    );
    Ok(data)
}

pub(crate) fn selected(p: &str) -> bool {
    p.starts_with("mognol/")
        && ((p.starts_with("mognol/StreamingAssets/Standalone/Bundles/")
            && !p.ends_with(".manifest"))
            || extract_native::builtin(p)
            || matches!(
                p,
                "mognol/globalgamemanagers" | "mognol/level0" | "mognol/level1"
            )
            || p.ends_with(".assets")
            || p.ends_with(".resS")
            || p.ends_with(".resource"))
}

impl Library {
    fn open(root: &Path) -> Result<Self> {
        let root = root.canonicalize()?;
        let baseline: Value = serde_json::from_str(include_str!("../../../../docs/baseline.json"))?;
        let mut sources = BTreeMap::new();
        for f in baseline["files"].as_array().context("baseline")? {
            let path = f["path"].as_str().context("baseline path")?;
            if selected(path) {
                let size = f["size"].as_u64().context("source size")?;
                let sha = f["sha256"].as_str().context("source SHA")?;
                ensure!(
                    sources.insert(path, (size, sha)).is_none(),
                    "duplicate source"
                );
            }
        }
        ensure!(!sources.is_empty(), "empty manifest");
        let mut lib = Self {
            build: sha256_bytes(&serde_json::to_vec(&sources)?),
            sources: sources.len(),
            ..Default::default()
        };
        // LZMA decode dominates the cold start. Give the largest bundles to
        // workers first. Published IDs never depend on their completion order.
        let mut jobs: Vec<_> = sources.into_iter().collect();
        jobs.sort_by_key(|(_, (size, _))| std::cmp::Reverse(*size));
        let next = std::sync::atomic::AtomicUsize::new(0);
        let workers = std::thread::available_parallelism()
            .map(usize::from)
            .unwrap_or(1)
            .min(4);
        let parts = std::thread::scope(|scope| -> Result<Vec<Self>> {
            let handles: Vec<_> = (0..workers)
                .map(|_| {
                    scope.spawn(|| -> Result<Self> {
                        let mut part = Self {
                            build: lib.build.clone(),
                            ..Default::default()
                        };
                        while let Some(&(source, (size, sha))) =
                            jobs.get(next.fetch_add(1, std::sync::atomic::Ordering::Relaxed))
                        {
                            part.load_source(&root, source, size, sha)?;
                        }
                        Ok(part)
                    })
                })
                .collect();
            handles
                .into_iter()
                .map(|h| {
                    h.join()
                        .map_err(|_| anyhow::anyhow!("asset worker failed"))?
                })
                .collect()
        })?;
        for part in parts {
            let base = lib.files.len();
            lib.files.extend(part.files);
            lib.resources.extend(part.resources);
            for mut asset in part.assets.into_values() {
                asset.member += base;
                lib.insert(asset)?;
            }
        }
        let identities: Vec<_> = lib.files.iter().map(|f| f.identity.clone()).collect();
        for f in &mut lib.files {
            f.targets = f
                .externals
                .iter()
                .map(|e| {
                    let dest = resolver::resolve(&f.identity, &e.path, e.guid, &identities)?;
                    identities
                        .iter()
                        .position(|x| x == dest)
                        .ok_or("external absent".to_string())
                })
                .collect();
        }
        lib.index_scenes()?;
        Ok(lib)
    }

    fn load_source(&mut self, root: &Path, source: &str, size: u64, sha: &str) -> Result<()> {
        let data = verified(root, source, size, sha).with_context(|| format!("check {source}"))?;
        if data.starts_with(b"UnityFS\0") {
            let archive = unityfs::parse(&data, CAP)?;
            for n in archive.nodes {
                let bytes = raw::slice(&archive.data, n.offset, n.size)?.to_vec();
                if n.flags & 4 != 0 {
                    self.member(source, sha, &n.path, bytes)?;
                } else {
                    ensure!(
                        self.resources
                            .insert((source.into(), n.path), bytes)
                            .is_none(),
                        "duplicate bundle resource"
                    );
                }
            }
        } else if source.ends_with(".resS") || source.ends_with(".resource") {
            ensure!(
                self.resources
                    .insert((source.into(), String::new()), data)
                    .is_none(),
                "duplicate standalone resource"
            );
        } else {
            let name = source.rsplit('/').next().context("member name")?;
            self.member(source, sha, name, data)?;
        }
        Ok(())
    }

    fn member(&mut self, source: &str, sha: &str, name: &str, data: Vec<u8>) -> Result<()> {
        let builtin = extract_native::builtin(source);
        if builtin {
            extract_native::validate_builtin(source, sha)?;
        } else {
            extract_native::validate_player_layout(&data)?;
        }
        let (mut table, end, offset, be) = serialized::object_table(&data)?;
        let externals = external::externals(&data, end, offset, be)?;
        let identity = resolver::FileIdentity {
            source: source.into(),
            container: name.into(),
        };
        ensure!(
            !self.files.iter().any(|m| m.identity == identity),
            "duplicate serialized member"
        );
        table.sort_unstable_by_key(|o| o.path_id);
        let file = Member {
            identity,
            sha: sha.into(),
            data,
            table,
            externals,
            targets: vec![],
        };
        let index = self.files.len();
        let mut paths: HashMap<i64, Vec<String>> = HashMap::new();
        if !builtin {
            for obj in file.table.iter().filter(|o| o.class_id == 142) {
                for entry in container::entries(raw::slice(&file.data, obj.offset, obj.size)?)? {
                    if entry.file_id == 0 {
                        paths.entry(entry.path_id).or_default().push(entry.path);
                    }
                }
            }
            for item in recover_audio::embedded(&file.data, &file.table)? {
                let bank = item.bank;
                let start = item
                    .object
                    .offset
                    .checked_add(bank.offset)
                    .context("bank offset")?;
                let mut add = |id, offset, size, name, category| -> Result<()> {
                    let key = AssetKey::new(
                        GAME,
                        &self.build,
                        sha,
                        &file.identity.container,
                        item.object.path_id,
                    )?;
                    self.insert(Asset {
                        id: asset_id(&key, id),
                        key,
                        member: index,
                        category,
                        name,
                        authored: vec![],
                        media_id: id,
                        sha256: sha256_bytes(raw::slice(&file.data, offset, size)?),
                        offset,
                        size,
                    })
                };
                add(None, start, bank.bytes.len(), bank.name.to_string(), "bank")?;
                for m in gda_core::inspect_bank(bank.bytes)?.media {
                    add(
                        Some(m.id),
                        start.checked_add(m.offset).context("audio offset")?,
                        m.length,
                        format!("{}#{}", bank.name, m.id),
                        "audio",
                    )?;
                }
            }
        }
        for o in &file.table {
            let authored = paths.remove(&o.path_id).unwrap_or_default();
            let is = |suffix: &str| {
                authored
                    .iter()
                    .any(|s| s.to_ascii_lowercase().ends_with(suffix))
            };
            let category = if builtin {
                // Resolve the typed table only. No version-specific layout assumptions.
                match o.class_id {
                    43 => "builtin_mesh",
                    48 => "builtin_shader",
                    _ => continue,
                }
            } else if o.class_id == 1 && is(".fbx") {
                "model"
            } else if o.class_id == 48 {
                "shader"
            } else if o.class_id == 89 {
                "cubemap"
            } else if let Some(kind) = extract_native::category(o.class_id, is(".prefab")) {
                kind
            } else {
                continue;
            };
            let obj = raw::slice(&file.data, o.offset, o.size)?;
            let key = AssetKey::new(GAME, &self.build, sha, name, o.path_id)?;
            let label = if builtin || matches!(o.class_id, 48 | 89) {
                authored
                    .first()
                    .cloned()
                    .unwrap_or_else(|| format!("{name}#{}", o.path_id))
            } else {
                names::name(o.class_id, obj)?.unwrap_or_default().to_owned()
            };
            self.insert(Asset {
                id: asset_id(&key, None),
                key,
                member: index,
                category,
                name: label,
                authored,
                media_id: None,
                sha256: sha256_bytes(obj),
                offset: o.offset,
                size: o.size,
            })?;
        }
        self.files.push(file);
        Ok(())
    }

    fn insert(&mut self, a: Asset) -> Result<()> {
        if a.media_id.is_none() {
            ensure!(
                self.objects
                    .insert((a.member, a.key.id()), a.id.clone())
                    .is_none(),
                "duplicate object"
            );
        }
        *self.counts.entry(a.category).or_default() += 1;
        ensure!(
            self.assets.insert(a.id.clone(), a).is_none(),
            "duplicate stable ID"
        );
        Ok(())
    }

    fn asset(&self, id: &str) -> Option<&Asset> {
        self.assets.get(id).or_else(|| self.instances.get(id))
    }

    fn binding(&self, lookup: Lookup<'_>) -> Option<Binding> {
        let a = match lookup {
            Lookup::Key(key) => self.asset(&asset_id(key, None)).filter(|a| &a.key == key)?,
            Lookup::Id(id) => self.asset(id)?,
        };
        Some(Binding {
            id: a.id.clone(),
            sha256: a.sha256.clone(),
            category: a.category,
        })
    }

    fn raw(&self, a: &Asset) -> Result<&[u8]> {
        raw::slice(&self.files[a.member].data, a.offset, a.size)
    }

    fn resource(
        &self,
        file: &resolver::FileIdentity,
        path: &str,
        offset: u32,
        size: u32,
    ) -> Result<&[u8]> {
        let safe =
            |name: &str| !matches!(name, "" | "." | "..") && !name.contains(['/', '\\', ':']);
        let key = if let Some(p) = path.strip_prefix("archive:/") {
            let (parent, name) = p.split_once('/').context("archive member")?;
            ensure!(
                parent == file.container && safe(name),
                "archive identity mismatch"
            );
            (file.source.clone(), name.to_owned())
        } else {
            ensure!(safe(path), "invalid resource");
            let (prefix, _) = file.source.rsplit_once('/').context("sibling")?;
            (format!("{prefix}/{path}"), String::new())
        };
        raw::slice(
            self.resources.get(&key).context("missing resource")?,
            offset as usize,
            size as usize,
        )
    }

    fn payload(&self, a: &Asset) -> Result<&[u8]> {
        let raw = self.raw(a)?;
        let file = &self.files[a.member].identity;
        match a.category {
            "texture" => {
                let t = gda_unity::texture::parse(raw)?;
                if t.stream_size > 0 {
                    self.resource(file, t.stream_path, t.stream_offset, t.stream_size)
                } else {
                    Ok(t.inline)
                }
            }
            "mesh" => {
                let m = gda_unity::mesh::parse(raw)?;
                let t = gda_unity::mesh_tail::parse(raw, m.tail_offset)?;
                if t.size > 0 {
                    self.resource(file, t.path, t.offset, t.size)
                } else {
                    Ok(m.vertex_data)
                }
            }
            _ => anyhow::bail!("no separate payload"),
        }
    }

    fn status(&self) -> Value {
        json!({"game":GAME,"build":self.build,"verified_sources":self.sources,"members":self.files.len(),
            "assets":self.assets.len(),"instances":self.instances.len(),"scenes":self.scenes.len(),"counts":self.counts,"scope":"local serialized assets","live_source":"provider required"})
    }
}

pub fn serve(root: &Path, port: u16) -> Result<()> {
    http::serve(Library::open(root)?, port)
}
