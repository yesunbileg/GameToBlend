//! Bounded, member-scoped authored scene graph. One source index, one scene at a time.
//! No scene filename, object label or coincidental local PathID is a dependency key.
use super::*;
use gda_graph::{material, renderer};
use std::collections::BTreeSet;
use std::io::{self, Write};

#[path = "proof.rs"]
mod proof;
pub(crate) use proof::static_proof;
#[path = "prefab.rs"]
mod prefab;
pub(in crate::backend) use prefab::checked_prefab;
pub(crate) use prefab::prefab_proof;

const MAX_DEPTH: usize = 256;
const MAX_LEVELS: usize = 128;
type Ptr = (i32, i64);

fn ptr(p: &Value) -> Result<Ptr> {
    let file = i32::try_from(p["file_id"].as_i64().context("file id")?)?;
    ensure!(file >= 0, "negative file id");
    Ok((file, p["path_id"].as_i64().context("path id")?))
}

fn i32_at(b: &[u8], n: usize) -> Result<i32> {
    Ok(i32::from_le_bytes(raw::slice(b, n, 4)?.try_into()?))
}

fn raw_ptr(b: &[u8], n: usize) -> Result<Ptr> {
    let file = i32_at(b, n)?;
    ensure!(file >= 0, "negative file id");
    Ok((
        file,
        i64::from_le_bytes(raw::slice(b, n + 4, 8)?.try_into()?),
    ))
}

// 2019.4 standalone player, class 205: fixed header, level array of
// (height, transition, renderer PPtrs), aligned enabled byte. A disabled
// group is recorded but is not used to select any runtime level.
fn parse_lod(b: &[u8]) -> Result<(bool, Vec<(i64, usize)>)> {
    ensure!(raw_ptr(b, 0)?.0 == 0, "external LOD owner");
    let n = usize::try_from(i32_at(b, 36)?)?;
    ensure!(n <= MAX_LEVELS, "LOD count");
    let mut pos = 40;
    let mut refs = vec![];
    for level in 0..n {
        let m = usize::try_from(i32_at(b, pos + 8)?)?;
        pos += 12;
        ensure!(m <= b.len().saturating_sub(pos) / 12, "LOD renderer array");
        for _ in 0..m {
            let (file, path) = raw_ptr(b, pos)?;
            ensure!(file == 0, "external LOD renderer");
            if path != 0 {
                refs.push((path, level));
            }
            pos += 12;
        }
    }
    ensure!(pos + 4 == b.len() && b[pos] <= 1, "LOD enabled flag");
    Ok((b[pos] == 1, refs))
}

fn stable(lib: &Library, file: &Member, path: i64) -> Result<String> {
    let k = AssetKey::new(GAME, &lib.build, &file.sha, &file.identity.container, path)?;
    Ok(asset_id(&k, None))
}

fn body(file: &Member, path: i64, class: i32) -> Result<&[u8]> {
    let obj = file.object(path).context("missing local object")?;
    ensure!(obj.class_id == class, "wrong object type");
    raw::slice(&file.data, obj.offset, obj.size)
}

struct Node {
    id: String,
    parent: i64,
    children: HashSet<i64>,
    owner: i64,
    active: bool,
    classes: Vec<i32>,
    data: Value,
}

fn node(lib: &Library, f: &Member, path: i64) -> Result<Node> {
    let t = transform::parse(body(f, path, 4)?)?;
    let (a, owner) = ptr(&t["game_object"])?;
    let (b, parent) = ptr(&t["father"])?;
    ensure!(a == 0 && b == 0, "nonlocal hierarchy");
    let go = body(f, owner, 1)?;
    let cc = pptr::references(1, go)?;
    ensure!(
        cc.iter()
            .filter(|r| r.file_id == 0 && r.path_id == path)
            .count()
            == 1,
        "nonreciprocal owner"
    );
    let mut children = HashSet::new();
    for c in t["children"].as_array().context("children")? {
        let (file, id) = ptr(c)?;
        ensure!(file == 0 && id != 0 && children.insert(id), "invalid child");
    }
    let classes = cc
        .iter()
        .map(|c| {
            if c.file_id == 0 {
                f.object(c.path_id).map_or(-1, |q| q.class_id)
            } else {
                -1
            }
        })
        .collect();
    let id = stable(lib, f, path)?;
    let active = names::active_self(go)?;
    let data = json!({
        "schema":"gdatb.transform.v1","game_id":GAME,"build_id":lib.build,
        "member":f.identity.container,"source_sha256":f.sha,"path_id":path.to_string(),
        "owner_path_id":owner.to_string(),"owner_id":stable(lib,f,owner)?,
        "instance_id":id,"parent_id":if parent==0 {None} else {Some(stable(lib,f,parent)?)},
        "parent_path_id":parent.to_string(),"name":names::name(1,go)?.unwrap_or(""),
        "active_self":active,"position":t["position"],"rotation":t["rotation"],"scale":t["scale"]
    });
    Ok(Node {
        id,
        parent,
        children,
        owner,
        active,
        classes,
        data,
    })
}

fn ancestry(nodes: &HashMap<i64, Node>, start: i64) -> Result<Vec<i64>> {
    let mut seen = HashSet::new();
    let mut chain = vec![];
    let mut current = start;
    while current != 0 {
        ensure!(
            seen.insert(current) && seen.len() <= MAX_DEPTH,
            "hierarchy cycle or depth cap"
        );
        let t = nodes.get(&current).context("missing parent")?;
        if let Some(&child) = chain.last() {
            ensure!(t.children.contains(&child), "nonreciprocal parent");
        }
        chain.push(current);
        current = t.parent;
    }
    ensure!(!chain.is_empty(), "missing transform");
    Ok(chain)
}

fn binding(lib: &Library, index: usize, p: Ptr, class: i32) -> Option<&Asset> {
    if p.0 < 0 || p.1 == 0 {
        return None;
    }
    let target = lib.target(index, p.0, p.1).ok()?;
    if lib.files[target.0].object(target.1)?.class_id != class {
        return None;
    }
    lib.assets.get(lib.objects.get(&target)?)
}

fn shader<'a>(lib: &'a Library, mat: &Asset) -> Result<&'a Asset> {
    let m = material::parse(lib.raw(mat)?)?;
    binding(lib, mat.member, ptr(&m["shader"])?, 48).context("shader absent")
}

fn filter_mesh(f: &Member, filters: &[i64], owner: i64) -> Result<Ptr> {
    ensure!(filters.len() == 1, "ambiguous mesh filter");
    let b = body(f, filters[0], 33)?;
    ensure!(
        b.len() == 24 && raw_ptr(b, 0)? == (0, owner),
        "wrong mesh filter owner"
    );
    raw_ptr(b, 12)
}

fn write_row(w: &mut impl Write, row: &Value) -> Result<()> {
    serde_json::to_writer(&mut *w, row)?;
    w.write_all(b"\n")?;
    Ok(())
}

fn external_table(lib: &Library, f: &Member) -> Vec<Value> {
    f.externals
        .iter()
        .zip(&f.targets)
        .map(|(x, dest)| {
            let mut row = json!({"file_id":x.file_id, "path":x.path});
            match dest {
                Ok(i) => {
                    row["member"] = json!(lib.files[*i].identity.container);
                    row["source_sha256"] = json!(lib.files[*i].sha);
                }
                Err(s) => row["error"] = json!(s),
            }
            row
        })
        .collect()
}

// These records are evidence only, never material or light reconstruction.
fn environment(lib: &Library, index: usize) -> Result<Value> {
    let f = &lib.files[index];
    let mut counts = BTreeMap::new();
    let mut skyboxes = Vec::new();
    let mut lightmaps = Vec::new();
    let mut enabled = 0usize;
    for o in &f.table {
        let category = match o.class_id {
            104 => "render_settings",
            108 => "lights",
            157 => "lightmap_settings",
            89 => "cubemap",
            154 => "terrain_collider",
            156 => "terrain_data",
            193 => "tree",
            205 => "lod_group",
            215 => "reflection_probe",
            218 => "terrain",
            220 => "light_probe_group",
            227 => "billboard_renderer",
            1001 => "prefab_instance",
            182 => "wind_zone",
            _ => continue,
        };
        *counts.entry(category).or_insert(0usize) += 1;
        let b = raw::slice(&f.data, o.offset, o.size)?;
        match o.class_id {
            104 => {
                let p = raw_ptr(b, 108)?;
                skyboxes.push(json!({"path_id":p.1.to_string(),"file_id":p.0,"material_id":binding(lib,index,p,21).map(|a| &a.id)}));
            }
            108 => {
                let p = raw_ptr(b, 0)?;
                if p.0 == 0
                    && f.object(p.1).is_some_and(|go| go.class_id == 1)
                    && b.get(12) == Some(&1)
                {
                    enabled += 1
                }
            }
            157 => {
                let n = usize::try_from(i32_at(b, 32)?)?;
                ensure!(
                    n <= b.len().saturating_sub(36) / 36,
                    "invalid lightmap count"
                );
                for k in 0..n {
                    let mut textures = vec![];
                    for j in 0..3 {
                        let p = raw_ptr(b, 36 + k * 36 + j * 12)?;
                        textures.push(json!({"file_id":p.0,"path_id":p.1.to_string(),"texture_id":binding(lib,index,p,28).map(|a| &a.id)}));
                    }
                    lightmaps.push(textures);
                }
            }
            _ => {}
        }
    }
    Ok(
        json!({"classes":counts,"enabled_lights":enabled,"skyboxes":skyboxes,
              "lightmaps":lightmaps,"prefab_policy":"serialized hierarchy only; no reconstruction by label",
              "foliage_scope":"Tree/BillboardRenderer classes only, not a guess about mesh contents"}),
    )
}
fn secondary_uv(lib: &Library, f: &Member, a: &Asset) -> Result<Value> {
    let raw = lib.raw(a)?;
    let m = gda_unity::mesh::parse(raw)?;
    ensure!(m.vertex_count <= 100_000, "UV sidecar too large");
    let tail = gda_unity::mesh_tail::parse(raw, m.tail_offset)?;
    ensure!(tail.packed_counts.iter().all(|&n| n == 0), "packed UVs");
    let bytes = lib.payload(a)?;
    let coords = gda_unity::geometry::uv_layer(&m, bytes, 1)?;
    Ok(json!({
        "schema":"gdatb.uv.v1", "game_id":GAME, "build_id":lib.build,
        "member":f.identity.container, "source_sha256":f.sha, "mesh_id":a.id,
        "payload_sha256":sha256_bytes(bytes), "layer":1, "vertices":m.vertex_count, "uv":coords
    }))
}

fn scene_rows(lib: &Library, index: usize, with_uv1: bool, w: &mut impl Write) -> Result<()> {
    let f = &lib.files[index];
    let member = &f.identity.container;
    let scene_id = sha256_bytes(&serde_json::to_vec(&(GAME, &lib.build, &f.sha, member))?);
    let owners = &lib.scenes[member];
    let env = environment(lib, index)?;
    let externals = external_table(lib, f);
    let mut lod: HashMap<i64, Vec<Value>> = HashMap::new();
    let mut nodes = HashMap::new();
    let mut orphan_lod_refs = 0;
    for o in &f.table {
        if o.class_id == 4 {
            // A bad parent must not silently look like a root. The renderer
            // remains in the ledger with an invalid hierarchy flag.
            if let Ok(t) = node(lib, f, o.path_id) {
                nodes.insert(o.path_id, t);
            }
        }
        if o.class_id == 205 {
            let (enabled, refs) = parse_lod(raw::slice(&f.data, o.offset, o.size)?)?;
            for (r, level) in refs {
                if f.object(r).is_none() {
                    orphan_lod_refs += 1;
                }
                lod.entry(r).or_default().push(
                    json!({"group_path_id":o.path_id.to_string(),"level":level,"enabled":enabled}),
                );
            }
        }
    }
    let mut written = HashSet::new();
    let mut seen = HashSet::new();
    let mut reasons = BTreeMap::new();
    let mut shaders = HashMap::new();
    let mut submeshes = HashMap::new();
    let mut renderer_count = 0;
    let mut missing = 0;
    let mut unsupported = 0;
    let mut inactive = 0;
    let mut duplicates = 0;
    let mut variants = HashSet::new();
    let mut unique_meshes = HashSet::new();
    let mut uv_count = 0;
    let mut uv_unsupported = vec![];
    let mut candidates = 0;
    for (offset, owner_id) in owners.iter().enumerate() {
        let owner = lib.instances[owner_id].key.id();
        let refs = pptr::references(1, body(f, owner, 1)?)?;
        let mut transforms = vec![];
        let mut renderers = vec![];
        let mut filters = vec![];
        let mut absent = false;
        for c in refs {
            if c.file_id != 0 {
                absent = true;
                continue;
            }
            match f.object(c.path_id).map(|x| x.class_id) {
                Some(4) => transforms.push(c.path_id),
                Some(23 | 137) => renderers.push(c.path_id),
                Some(33) => filters.push(c.path_id),
                None => absent = true,
                _ => {}
            }
        }
        ensure!(!renderers.is_empty(), "index/renderer mismatch");
        for &rid in &renderers {
            let class = f.object(rid).context("renderer")?.class_id;
            let r = renderer::parse(class, body(f, rid, class)?)?;
            let mut flags = BTreeSet::new();
            if !seen.insert(rid) || renderers.len() > 1 {
                flags.insert("duplicate_renderer");
                duplicates += 1;
            }
            if absent || ptr(&r["game_object"])? != (0, owner) {
                flags.insert("missing_component_link");
            }
            let tid = if transforms.len() == 1 {
                transforms[0]
            } else {
                0
            };
            let t = nodes.get(&tid);
            let chain = ancestry(&nodes, tid).unwrap_or_default();
            if chain.is_empty() || !t.is_some_and(|t| t.owner == owner) {
                flags.insert("missing_or_invalid_parent");
            }
            let mut script_context = false;
            let mut active = !chain.is_empty();
            for &id in chain.iter().rev() {
                let n = &nodes[&id];
                if written.insert(id) {
                    write_row(w, &n.data)?;
                }
                active &= n.active;
                script_context |= n.classes.contains(&114);
                if n.classes.iter().any(|c| matches!(c, 95 | 111)) {
                    flags.insert("animator");
                }
                if n.classes.contains(&-1) {
                    flags.insert("missing_component_link");
                }
                if n.data["scale"]
                    .as_array()
                    .context("scale")?
                    .iter()
                    .any(|x| x.as_f64() == Some(0.))
                {
                    flags.insert("zero_scale");
                }
            }
            if t.is_some_and(|t| {
                t.classes
                    .iter()
                    .any(|c| !matches!(c, 4 | 23 | 33 | 64 | 65 | 137))
            }) {
                flags.insert("owner_components");
            }
            let enabled = r["flags"][0] == 1;
            if !active {
                flags.insert("inactive");
            }
            if !enabled {
                flags.insert("disabled");
            }
            if !active || !enabled {
                inactive += 1;
            }
            if class == 137 {
                flags.insert("rig");
            }
            if r["static_batch_fields"] != json!([0, 0]) || ptr(&r["static_batch_root"])?.1 != 0 {
                flags.insert("static_batch");
            }
            if class == 23 && ptr(&r["additional_vertex_streams"])?.1 != 0 {
                flags.insert("vertex_override");
            }
            if r["lightmap_indexes"] != json!([65535, 65535]) {
                flags.insert("lightmap");
            }
            let levels = lod.get(&rid).map(Vec::as_slice).unwrap_or(&[]);
            if levels.iter().any(|v| v["enabled"] == true) {
                flags.insert("lod");
            }
            let mp = if class == 137 {
                ptr(&r["mesh"])?
            } else {
                filter_mesh(f, &filters, owner).unwrap_or((0, 0))
            };
            let mesh = binding(lib, index, mp, 43);
            let mesh_id = mesh.map(|a| &a.id);
            let mut mesh_parts = None;
            if let Some(a) = mesh {
                if unique_meshes.insert(&a.id) && with_uv1 && a.category == "mesh" {
                    match secondary_uv(lib, f, a) {
                        Ok(row) => {
                            write_row(w, &row)?;
                            uv_count += 1;
                        }
                        Err(_) => uv_unsupported.push(&a.id),
                    }
                }
                if a.category != "mesh" {
                    flags.insert("builtin_mesh");
                } else {
                    mesh_parts = *submeshes.entry(&a.id).or_insert_with(|| {
                        gda_unity::mesh::parse(lib.raw(a).ok()?)
                            .ok()
                            .map(|m| m.submeshes.len())
                    });
                    if mesh_parts.is_none() {
                        flags.insert("mesh_layout");
                    }
                }
            } else {
                flags.insert("missing_mesh");
            }
            let mut mids = Vec::new();
            let mut paths = Vec::new();
            let mut files = Vec::new();
            let mut shader_hashes = Vec::new();
            for slot in r["materials"].as_array().context("materials")? {
                let p = ptr(slot)?;
                let m = binding(lib, index, p, 21);
                paths.push(p.1.to_string());
                files.push(p.0);
                mids.push(m.map(|a| &a.id));
                let hash = if let Some(a) = m {
                    let sha = *shaders
                        .entry(&a.id)
                        .or_insert_with(|| shader(lib, a).ok().map(|s| &s.sha256));
                    if sha.is_none() {
                        flags.insert("missing_shader");
                    }
                    sha
                } else {
                    flags.insert("missing_material");
                    None
                };
                shader_hashes.push(hash);
            }
            if mids.is_empty() {
                flags.insert("missing_material");
            }
            if mids.len() > 1 {
                flags.insert("multiple_materials");
            }
            if mesh_parts.is_some_and(|n| n != mids.len()) {
                flags.insert("slot_mismatch");
            }
            let broken = flags.iter().any(|f| f.starts_with("missing_"));
            if broken {
                missing += 1;
            } else {
                variants.insert((mesh_id, mids.clone()));
            }
            if flags.iter().any(|f| {
                !f.starts_with("missing_")
                    && !matches!(*f, "inactive" | "disabled" | "duplicate_renderer")
            }) {
                unsupported += 1;
            }
            for flag in &flags {
                *reasons.entry(*flag).or_insert(0usize) += 1;
            }
            renderer_count += 1;
            if flags.is_empty() {
                candidates += 1;
            }
            // No fabricated stable Transform key if the component is absent.
            let mut row = json!({
                "schema":if t.is_some() {"gdatb.scene.v1"} else {"gdatb.scene_missing.v1"},
                "game_id":GAME,"build_id":lib.build,"scene_id":scene_id,
                "source_sha256":f.sha,"member":member,"offset":offset,"path_id":owner.to_string(),
                "owner_id":owner_id,"renderer_id":stable(lib,f,rid)?,"renderer_path_id":rid.to_string(),
                "instance_id":t.map(|t|&t.id),"transform_path_id":tid.to_string(),
                "parent_id":t.map(|t|&t.data["parent_id"]),"class_id":class,
                "active":active,"enabled":enabled,"script_context":script_context,"lod":levels,
                "static_batch":r["static_batch_fields"],"lightmap_indexes":r["lightmap_indexes"],
                "mesh_id":mesh_id,"mesh_path_id":mp.1.to_string(),"mesh_file_id":mp.0,"submeshes":mesh_parts,
                "material_ids":mids,"material_path_ids":paths,"material_file_ids":files,"shader_sha256":shader_hashes,
                "flags":flags,"runtime_verified":false
            });
            if with_uv1 {
                row["renderer_sha256"] = json!(sha256_bytes(body(f, rid, class)?));
                if flags.contains("lightmap") {
                    row["lightmap_scale_offsets"] = r["lightmap_scale_offsets"].clone();
                }
            }
            write_row(w, &row)?;
        }
    }
    let source_renderers = f
        .table
        .iter()
        .filter(|o| matches!(o.class_id, 23 | 137))
        .count();
    write_row(
        w,
        &json!({
            "schema":"gdatb.scene_summary.v1","game_id":GAME,"build_id":lib.build,
            "verified_sources":lib.sources,"scene_id":scene_id,"source_sha256":f.sha,"member":member,
            "owners":owners.len(),"renderer_count":renderer_count,"unowned_renderers":source_renderers-seen.len(),
            "transforms":written.len(),"resolved":renderer_count-missing,"missing":missing,"duplicates":duplicates,
            "unsupported":unsupported,"inactive":inactive,"unflagged":candidates,"unique_meshes":unique_meshes.len(),
            "distinct_mesh_slot_sets":variants.len(),"flags":reasons,"environment":env,
            "uv1_meshes":uv_count, "uv1_unsupported":uv_unsupported, "uv1_requested":with_uv1,
            "externals":externals,"orphan_lod_refs":orphan_lod_refs,"runtime_verified":false
        }),
    )
}

pub(crate) fn census(root: &Path, requested: Option<&str>, with_uv1: bool) -> Result<()> {
    let lib = Library::open(root)?;
    let selected: BTreeMap<_, _> = lib
        .files
        .iter()
        .enumerate()
        .filter_map(|(i, f)| {
            let name = &f.identity.container;
            (is_scene(name) && requested.map_or(true, |s| s == name)).then_some((name, i))
        })
        .collect();
    ensure!(!selected.is_empty(), "exact scene member not found");
    let mut out = io::BufWriter::new(io::stdout().lock());
    for (name, index) in selected {
        scene_rows(&lib, index, with_uv1, &mut out).with_context(|| format!("scene {name}"))?;
    }
    out.flush()?;
    Ok(())
}

/// Read one explicitly requested baked color atlas, without runtime or scene-parity claims.
pub(crate) fn lightmap(
    root: &Path,
    member: &str,
    slot: usize,
    expected_id: &str,
    output: &Path,
) -> Result<Value> {
    ensure!(gda_core::valid_sha(expected_id), "exact atlas ID required");
    let root = root.canonicalize()?;
    let parent = output.parent().context("missing atlas output parent")?;
    let parent = if parent.as_os_str().is_empty() {
        std::env::current_dir()?
    } else {
        parent.canonicalize()?
    };
    let out = parent.join(output.file_name().context("missing atlas output name")?);
    ensure!(
        !out.starts_with(&root),
        "atlas output must be outside Source"
    );
    ensure!(
        out.extension().and_then(|s| s.to_str()) == Some("exr"),
        "expected EXR output"
    );
    crate::backend::static_packet::ensure_absent(&out)?;
    let mut lib = Library::open(&root)?;
    let mut files = lib
        .files
        .iter()
        .enumerate()
        .filter(|(_, f)| f.identity.container == member && is_scene(member));
    let (idx, f) = files.next().context("exact scene member missing")?;
    ensure!(files.next().is_none(), "ambiguous scene member");
    let scene_sha = f.sha.clone();
    let e = environment(&lib, idx)?;
    ensure!(
        e["classes"]["lightmap_settings"] == 1,
        "ambiguous LightmapSettings"
    );
    let maps = e["lightmaps"].as_array().context("scene lightmap table")?;
    let entries = maps
        .get(slot)
        .and_then(Value::as_array)
        .context("atlas slot")?;
    ensure!(
        entries.len() == 3
            && entries[0]["texture_id"] == expected_id
            && entries[1..]
                .iter()
                .all(|p| p["file_id"] == 0 && p["path_id"] == "0" && p["texture_id"].is_null()),
        "wrong atlas identity or unsupported direction/shadowmask"
    );
    crate::backend::texture_v2::release_graph(&mut lib);
    let a = lib.asset(expected_id).context("missing authored atlas")?;
    ensure!(a.category == "texture", "atlas must be Texture2D");
    let t = gda_unity::texture::parse(lib.raw(a)?)?;
    let payload = lib.payload(a)?;
    ensure!(
        t.format == 24
            && t.dimension == 2
            && t.image_count == 1
            && t.mips == 1
            && t.color_space == 0
            && t.filter_mode == 1
            && t.wrap_u == 1
            && t.wrap_v == 1
            && t.width > 0
            && t.height > 0
            && t.width <= 4096
            && t.height <= 4096
            && t.stream_size == 0
            && t.stream_offset == 0
            && t.stream_path.is_empty()
            && t.inline == payload
            && payload.len() == t.complete_image_size as usize,
        "unsupported baked atlas format, sampler, layout or storage"
    );
    let (desc, raw) = crate::convert_preview::texture_files::preview(&a.key, &t, payload, None)?;
    ensure!(
        desc["encoding"] == "EXR"
            && desc["orientation"] == "identity"
            && desc["color_space"] == "Non-Color"
            && desc["texture_id"] == expected_id,
        "unexpected EXR descriptor"
    );
    ensure!(raw.len() <= (129 << 20), "EXR byte budget");
    raw::write_new(&out, &raw)?;
    Ok(json!({
        "schema":"gdatb.scene-lightmap.v1", "game_id":GAME, "build_id":lib.build,
        "verified_sources":lib.sources,"member":member,"source_sha256":scene_sha,
        "slot":slot, "texture_id":expected_id, "texture_object_sha256":a.sha256,
        "texture":desc, "encoded_bytes":raw.len(), "runtime_verified":false,
        "lighting_parity":false
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn link(parent: i64, child: i64) -> Node {
        Node {
            id: String::new(),
            parent,
            children: HashSet::from([child]),
            owner: 1,
            active: true,
            classes: Vec::new(),
            data: Value::Null,
        }
    }

    #[test]
    fn ancestry_is_bounded_and_reciprocal() {
        let mut nodes = HashMap::from([(1, link(0, 2)), (2, link(1, 3)), (3, link(2, 1))]);
        assert_eq!(ancestry(&nodes, 3).unwrap(), vec![3, 2, 1]);
        nodes.get_mut(&1).unwrap().parent = 3;
        assert!(ancestry(&nodes, 3).is_err());
        nodes.insert(1, link(0, 7));
        assert!(ancestry(&nodes, 3).is_err());
        nodes.remove(&1);
        assert!(ancestry(&nodes, 3).is_err());
        let deep = (1..=257).map(|key| (key, link(key - 1, key + 1))).collect();
        assert_eq!(ancestry(&deep, 256).unwrap().len(), MAX_DEPTH);
        assert!(ancestry(&deep, 257).is_err());
    }

    #[test]
    fn lod_retains_ordinals_and_rejects_invalid_references() {
        let mut bytes = vec![0u8; 40];
        bytes[4] = 1;
        bytes[36] = 2;
        for p in [-101i64, 987] {
            bytes.extend([0; 8]);
            bytes.extend(1i32.to_le_bytes());
            bytes.extend(0i32.to_le_bytes());
            bytes.extend(p.to_le_bytes());
        }
        bytes.extend([1, 0, 0, 0]);
        assert_eq!(
            parse_lod(&bytes).unwrap(),
            (true, vec![(-101, 0), (987, 1)])
        );
        let last = bytes.len() - 4;
        bytes[last] = 0;
        assert!(!parse_lod(&bytes).unwrap().0);
        for len in 0..bytes.len() {
            assert!(parse_lod(&bytes[..len]).is_err());
        }
        for (offset, v) in [(0, 1), (36, 255), (48, 255), (52, 1), (last, 2)] {
            let mut bad = bytes.clone();
            bad[offset] = v;
            assert!(parse_lod(&bad).is_err());
        }
    }
}
