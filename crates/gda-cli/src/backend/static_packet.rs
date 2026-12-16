//! Small, source-bound bridge from one unbatched scene renderer to Blender.
//! Geometry is object-local. This is not shader, hierarchy or gameplay parity.
mod ordered;

use super::{Library, GAME};
use anyhow::{ensure, Context, Result};
use gda_core::{sha256_bytes, valid_sha};
use gda_graph::material_override::authored_slots;
use gda_unity::{decode, geometry, mesh, mesh_tail, raw::write_new, texture};
use serde_json::{json, Value};
use std::{
    fs,
    io::ErrorKind,
    path::{Path, PathBuf},
};

pub(super) fn ensure_absent(path: &Path) -> Result<()> {
    match path.symlink_metadata() {
        Ok(_) => anyhow::bail!("packet output already exists"),
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(()),
        Err(e) => Err(e).context("check packet output"),
    }
}

fn destination(root: &Path, dest: &Path) -> Result<PathBuf> {
    let parent = dest.parent().context("missing output parent")?;
    let parent = if parent.as_os_str().is_empty() {
        std::env::current_dir()?
    } else {
        parent.canonicalize()?
    };
    let path = parent.join(dest.file_name().context("missing output directory name")?);
    ensure!(
        !path.starts_with(root),
        "packet output must be outside source"
    );
    ensure_absent(&path)?;
    Ok(path)
}

fn one_node(selection: &Value, class: i64) -> Result<&Value> {
    let mut found = selection["objects"]
        .as_array()
        .context("missing objects")?
        .iter()
        .filter(|r| r["class_id"] == class);
    let item = found
        .next()
        .with_context(|| format!("missing class {class}"))?;
    ensure!(found.next().is_none(), "ambiguous class {class}");
    Ok(item)
}

fn edge(selection: &Value, from: &Value, relation: &str, to: &Value) -> Result<()> {
    ensure!(
        from.is_string()
            && to.is_string()
            && selection["links"]
                .as_array()
                .context("missing links")?
                .iter()
                .filter(|e| e["from"] == *from && e["relation"] == relation && e["to"] == *to)
                .count()
                == 1,
        "missing or ambiguous {relation} edge"
    );
    Ok(())
}

fn mesh_id(selection: &Value) -> Result<&str> {
    let filter = &one_node(selection, 33)?["id"];
    let target = &one_node(selection, 43)?["id"];
    edge(selection, &selection["root"]["id"], "m_Component", filter)?;
    edge(selection, filter, "m_Mesh", target)?;
    target.as_str().context("no mesh ID")
}

// The reviewed WzCoreWar material has an RGB emission map in addition to
// _MainTex. Match the serialized material and shader, never a display name.
const CORE_MATERIAL: &str = "f963d05d9a240204b6af50234fffb15111f291fa88dd3a9ec327008169658473";
const CORE_SHADER: &str = "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a";

fn texture_ids(slot: &Value, core: bool) -> Result<(&str, Option<&str>)> {
    let mut main = None;
    let mut emission = None;
    for t in slot["textures"]
        .as_array()
        .context("missing texture table")?
    {
        let id = t["texture_id"].as_str().context("missing texture ID")?;
        if id == "unbound" {
            continue;
        }
        ensure!(valid_sha(id), "invalid texture ID");
        match t["property"].as_str() {
            Some("_MainTex") if main.is_none() => main = Some(id),
            // This spelling is part of the authored shader interface.
            Some("_EmissivieTexture") if core && emission.is_none() => emission = Some(id),
            _ => anyhow::bail!("unsupported or duplicate texture binding"),
        }
    }
    let main = main.context("missing _MainTex")?;
    ensure!(
        emission.is_some() == core && emission != Some(main),
        "missing or aliased emission"
    );
    Ok((main, emission))
}

fn texture_png(lib: &Library, id: &str) -> Result<(Value, Vec<u8>)> {
    let tex = lib.asset(id).context("unknown texture")?;
    ensure!(tex.category == "texture", "expected Texture2D");
    let t = texture::parse(lib.raw(tex)?)?;
    ensure!(
        rgb_format(t.format) && matches!(t.color_space, 0 | 1),
        "unsupported RGB texture"
    );
    let payload = lib.payload(tex)?;
    let digest = sha256_bytes(payload);
    let png = if let Some(bytes) = super::texture_v2::cached_png(id, &digest) {
        // The cache cannot supply role/color metadata.
        decode::texture_layout(&t, payload)?;
        bytes
    } else {
        let rgba = decode::texture_rgba(&t, payload)?;
        crate::convert_preview::png_bytes(t.width, t.height, rgba)?
    };
    let info = json!({"width":t.width,"height":t.height,"format":t.format,"color_space":t.color_space,
        "source":lib.files[tex.member].identity.source,"payload_sha256":digest});
    Ok((info, png))
}

fn rgb_format(format: i32) -> bool {
    matches!(format, 3 | 4 | 10 | 12 | 25)
}

fn selection_checks(s: &Value, renderer: &str, scope: &str) -> Result<()> {
    let owner = &s["root"]["id"];
    let render = one_node(s, 23)?;
    let transform = one_node(s, 4)?;
    ensure!(
        matches!(scope, "instance" | "prefab")
            && s["root"]["type"] == scope
            && render["id"] == renderer,
        "not the requested source MeshRenderer"
    );
    edge(s, owner, "m_Component", &render["id"])?;
    edge(s, owner, "m_Component", &transform["id"])?;
    let meta = &render["metadata"];
    ensure!(
        transform["initial_hierarchy"]["active_in_hierarchy"] == true
            && meta["flags"][0] == 1
            && meta["static_batch_fields"] == json!([0, 0])
            && meta["static_batch_root"]["path_id"] == "0"
            && meta["additional_vertex_streams"]["path_id"] == "0",
        "inactive, batched, or unsupported vertex override"
    );
    ensure!(
        s["objects"]
            .as_array()
            .context("no objects")?
            .iter()
            .all(|r| matches!(
                r["class_id"].as_i64(),
                Some(1 | 4 | 21 | 23 | 28 | 33 | 43 | 48 | 64 | 65)
            )),
        "unsupported scene components"
    );
    Ok(())
}

pub(crate) fn export(root: &Path, owner: &str, renderer: &str, dir: &Path) -> Result<Value> {
    export_profile(root, owner, renderer, dir, false)
}

pub(crate) fn export_slots(root: &Path, owner: &str, renderer: &str, dir: &Path) -> Result<Value> {
    export_profile(root, owner, renderer, dir, true)
}

fn export_profile(
    root: &Path,
    owner: &str,
    renderer: &str,
    dir: &Path,
    typed: bool,
) -> Result<Value> {
    ensure!(
        valid_sha(owner) && valid_sha(renderer),
        "expected exact owner and renderer IDs"
    );
    let root = root.canonicalize()?;
    let out = destination(&root, dir)?;
    let lib = Library::open(&root)?;
    prepare_profile(&lib, owner, renderer, typed)?.publish(&out)
}

/// Complete a validated source packet in memory before doing any output I/O.
/// This is the unchanged single-packet source gate, also used by the resident worker.
pub(super) fn prepare(lib: &Library, owner: &str, renderer: &str) -> Result<Packet> {
    prepare_profile(lib, owner, renderer, false)
}

pub(super) fn prepare_profile(
    lib: &Library,
    owner: &str,
    renderer: &str,
    typed: bool,
) -> Result<Packet> {
    ensure!(
        valid_sha(owner) && valid_sha(renderer),
        "expected exact owner and renderer IDs"
    );
    let placement = lib.instances.get(owner).context("unknown scene instance")?;
    prepare_selection(lib, placement, renderer, typed)
}

pub(crate) fn export_prefab(
    root: &Path,
    owner: &str,
    renderer: &str,
    dir: &Path,
    typed: bool,
) -> Result<Value> {
    ensure!(
        valid_sha(owner) && valid_sha(renderer),
        "expected exact prefab IDs"
    );
    let root = root.canonicalize()?;
    let out = destination(&root, dir)?;
    let lib = Library::open(&root)?;
    let placement = super::scene::checked_prefab(&lib, owner, renderer)?;
    prepare_selection(&lib, placement, renderer, typed)?.publish(&out)
}

fn check_geometry_slots(geometry: &geometry::Geometry, material_slots: usize) -> Result<()> {
    ensure!(
        geometry.groups.len() == material_slots,
        "submesh_material_slot_count_mismatch: submeshes={} material_slots={material_slots}",
        geometry.groups.len()
    );
    if let Some(index) = geometry.groups.iter().position(Vec::is_empty) {
        anyhow::bail!("empty_submesh: index={index}");
    }
    ensure!(geometry.normals.is_some(), "missing_mesh_normals");
    ensure!(geometry.uv.is_some(), "missing_mesh_uv0");
    Ok(())
}

fn prepare_selection(
    lib: &Library,
    placement: &super::Asset,
    renderer: &str,
    typed: bool,
) -> Result<Packet> {
    let owner = placement.id.as_str();
    let mut selection = lib.selection(placement)?;
    if placement.category == "prefab" {
        // Generic prefab selections keep all children and omit instance-only
        // initial_hierarchy. Read the raw Transform again: never omit children
        // to manufacture a leaf or silently set active_in_hierarchy to true.
        let node = one_node(&selection, 4)?;
        let pid: i64 = node["path_id"]
            .as_str()
            .context("prefab transform")?
            .parse()?;
        let member = &lib.files[placement.member];
        let object = member.object(pid).context("prefab transform absent")?;
        ensure!(
            object.class_id == 4
                && node["member"] == member.identity.container
                && node["source_sha256"] == member.sha,
            "foreign prefab transform"
        );
        let t = gda_graph::transform::parse(gda_unity::raw::slice(
            &member.data,
            object.offset,
            object.size,
        )?)?;
        ensure!(
            t["father"] == json!({"file_id":0,"path_id":0})
                && t["children"] == json!([])
                && t["game_object"] == json!({"file_id":0,"path_id":placement.key.id()}),
            "expected isolated prefab root"
        );
        let initial = lib.ancestors(placement.member, &t)?;
        ensure!(initial["parents"] == json!([]), "unexpected prefab parent");
        let transform = selection["objects"]
            .as_array_mut()
            .context("missing objects")?
            .iter_mut()
            .find(|v| v["class_id"] == 4)
            .context("missing prefab transform")?;
        transform["initial_hierarchy"] = initial;
    }
    selection_checks(&selection, renderer, placement.category)?;
    let authored =
        authored_slots(&selection, GAME, &lib.build, renderer).map_err(anyhow::Error::msg)?;
    let slots = authored["slots"].as_array().context("no slots")?;
    ensure!(
        (1..=32).contains(&slots.len()),
        "invalid or excessive material slots"
    );
    ensure!(typed || slots.len() == 1, "requires one material slot");
    let mid = mesh_id(&selection)?;
    let geo = lib.asset(mid).context("unknown mesh")?;
    ensure!(geo.category == "mesh", "expected an authored Mesh");
    let m = mesh::parse(lib.raw(geo)?)?;
    let tail = mesh_tail::parse(lib.raw(geo)?, m.tail_offset)?;
    ensure!(
        tail.packed_counts.iter().all(|&n| n == 0),
        "packed geometry is unsupported"
    );
    let vertices = lib.payload(geo)?;
    let geometry = geometry::decode(&m, vertices)?;
    check_geometry_slots(&geometry, slots.len())?;
    let mut obj = Vec::new();
    geometry::obj(&geometry, &mut obj)?;
    if typed {
        let summary = json!({"vertices":geometry.positions.len(),
            "triangles":geometry.groups.iter().map(Vec::len).sum::<usize>(),
            "submeshes":geometry.groups.len(),"uv0":true,"normals":true,
            "source":lib.files[geo.member].identity.source,"payload_sha256":sha256_bytes(vertices)});
        return ordered::packet(lib, &selection, &authored, summary, obj);
    }
    ensure!(
        slots.len() == 1 && slots[0]["slot"] == 0,
        "requires one material slot"
    );
    let slot = &slots[0];
    let linked_sha = |key: &str| lib.asset(slot[key].as_str()?).map(|a| a.sha256.as_str());
    let core = linked_sha("material_id") == Some(CORE_MATERIAL);
    if core {
        ensure!(
            linked_sha("shader_id") == Some(CORE_SHADER),
            "unreviewed emission shader"
        );
    }
    let (tid, emission) = texture_ids(slot, core)?;
    let (texture, png) = texture_png(lib, tid)?;
    let mut manifest = json!({
        "schema":"gdatb.static.v1","game":GAME,"build":lib.build,
        "owner_id":owner,"renderer_id":renderer,"mesh_id":mid,"texture_id":tid,"main_property":"_MainTex",
        "mesh":{"vertices":geometry.positions.len(),"triangles":geometry.groups[0].len(),"submeshes":1,
            "uv0":true,"normals":true,"source":lib.files[geo.member].identity.source,"payload_sha256":sha256_bytes(vertices)},
        "texture":texture,
        "files":{}
    });
    if placement.category == "prefab" {
        manifest["source_scope"] = json!("prefab");
    }
    let selection = serde_json::to_vec(&selection)?;
    let authored = serde_json::to_vec(&authored)?;
    let mut files = vec![
        ("mesh.obj", obj),
        ("texture.png", png),
        ("selection.json", selection),
        ("authored.json", authored),
    ];
    if let Some(id) = emission {
        let (info, bytes) = texture_png(lib, id)?;
        manifest["schema"] = json!("gdatb.static.emission.v1");
        manifest["emission_texture_id"] = json!(id);
        manifest["emission"] = info;
        files.push(("emission.png", bytes));
    }
    for (filename, bytes) in &files {
        manifest["files"][*filename] = json!(sha256_bytes(bytes));
    }
    let report = serde_json::to_vec_pretty(&manifest)?;
    let mut receipt = json!({"status":"STATIC_INPUT","manifest_sha256":sha256_bytes(&report),
        "owner_id":owner,"renderer_id":renderer,"mesh_id":mid,"texture_id":tid,"runtime_verified":false});
    if let Some(id) = emission {
        receipt["emission_texture_id"] = json!(id);
    }
    // The manifest is always the last write.
    files.push(("manifest.json", report));
    let files = files
        .into_iter()
        .map(|(name, data)| (name.to_owned(), data))
        .collect();
    Ok(Packet { files, receipt })
}

pub(super) struct Packet {
    files: Vec<(String, Vec<u8>)>,
    receipt: Value,
}

impl Packet {
    /// The caller establishes the allowed output root. Creating the final
    /// directory exclusively prevents replacement even if a path appears after
    /// preflight. A write error is fatal to the worker, not a source HOLD.
    pub(super) fn publish(self, out: &Path) -> Result<Value> {
        fs::create_dir(out).context("create exclusive packet directory")?;
        let mut made = Vec::with_capacity(self.files.len());
        for (name, bytes) in self.files {
            if let Err(e) = write_new(&out.join(&name), &bytes) {
                // Only files created by this attempt, never recursive removal.
                // If rollback itself fails, no success receipt is emitted.
                for file in made {
                    let _ = fs::remove_file(out.join(file));
                }
                let _ = fs::remove_dir(out);
                return Err(e).context("persist static packet");
            }
            made.push(name);
        }
        Ok(self.receipt)
    }
}
#[cfg(test)]
mod tests {
    use super::ordered::{reviewed_roles, sampler, DIFFUSE_SHADER, NOFOG_MATERIAL, NOFOG_SHADER};
    use super::*;

    #[test]
    fn geometry_holds_report_the_failing_condition_without_changing_acceptance() {
        let mut mesh = geometry::Geometry {
            positions: vec![[0.0; 3]; 3],
            normals: Some(vec![[0.0, 0.0, 1.0]; 3]),
            uv: Some(vec![[0.0; 2]; 3]),
            groups: vec![vec![[0, 1, 2]], vec![[0, 2, 1]]],
        };
        let reason = |mesh: &geometry::Geometry, slots| {
            check_geometry_slots(mesh, slots).unwrap_err().to_string()
        };
        check_geometry_slots(&mesh, 2).unwrap();
        assert_eq!(
            reason(&mesh, 1),
            "submesh_material_slot_count_mismatch: submeshes=2 material_slots=1"
        );
        assert_eq!(
            reason(&mesh, 3),
            "submesh_material_slot_count_mismatch: submeshes=2 material_slots=3"
        );
        mesh.groups[1].clear();
        assert_eq!(reason(&mesh, 2), "empty_submesh: index=1");
        mesh.groups.pop();
        check_geometry_slots(&mesh, 1).unwrap();
        mesh.uv = None;
        assert_eq!(reason(&mesh, 1), "missing_mesh_uv0");
        mesh.normals = None;
        assert_eq!(reason(&mesh, 1), "missing_mesh_normals");
    }

    #[test]
    fn prefab_selector_rejects_bad_ids_and_wrong_scope() {
        let missing = Path::new("no-source");
        for typed in [true, false] {
            assert!(export_prefab(missing, "display", "display", missing, typed)
                .unwrap_err()
                .to_string()
                .contains("expected exact prefab IDs"));
        }
        let roots = json!({"root":{"type":"instance"},"objects":[{"class_id":23,"id":"r"},{"class_id":4,"id":"t"}]});
        assert!(selection_checks(&roots, "r", "prefab")
            .unwrap_err()
            .to_string()
            .contains("requested source"));
    }

    #[test]
    fn emission_requires_both_distinct_maps_in_the_reviewed_material() {
        let base = "a".repeat(64);
        let emission = "b".repeat(64);
        let mut slot = json!({"textures":[
            {"property":"_EmissivieTexture","texture_id":emission},
            {"property":"_MainTex","texture_id":base},
            {"property":"_texcoord","texture_id":"unbound"}
        ]});
        assert_eq!(
            texture_ids(&slot, true).unwrap(),
            (base.as_str(), Some(emission.as_str()))
        );
        assert!(texture_ids(&slot, false).is_err());
        for bad in [json!("unbound"), json!(null), json!(base)] {
            slot["textures"][0]["texture_id"] = bad;
            assert!(texture_ids(&slot, true).is_err());
        }
        slot["textures"][0]["texture_id"] = json!(emission);
        slot["textures"][0]["property"] = json!("_EmissionMap");
        assert!(texture_ids(&slot, true).is_err());
    }

    #[test]
    fn no_texture_guesses_or_default_white() {
        let id = "b".repeat(64);
        let slot = json!({"textures":[
          {"property":"_MainTex","texture_id":id},
          {"property":"_AO","texture_id":"unbound"}]});
        assert_eq!(texture_ids(&slot, false).unwrap(), (id.as_str(), None));
        for field in [json!(null), json!("unbound"), json!("white"), json!("")] {
            let mut x = slot.clone();
            x["textures"][0]["texture_id"] = field;
            assert!(texture_ids(&x, false).is_err());
        }
        let mut extra = slot.clone();
        extra["textures"][1]["texture_id"] = json!("c".repeat(64));
        assert!(texture_ids(&extra, false).is_err());
        let mut other = slot.clone();
        other["textures"][0]["property"] = json!("_LightMap");
        assert!(texture_ids(&other, false).is_err());
    }

    #[test]
    fn renderer_cannot_borrow_a_mesh_from_another_owner() {
        let mut s = json!({"root":{"id":"owner","type":"instance"},
            "objects":[{"class_id":33,"id":"filter"},{"class_id":43,"id":"mesh"}],
            "links":[{"from":"owner","to":"filter","relation":"m_Component"},
            {"from":"filter","to":"mesh","relation":"m_Mesh"}]});
        assert_eq!(mesh_id(&s).unwrap(), "mesh");
        s["links"][0]["from"] = json!("other");
        assert!(mesh_id(&s).is_err());
        s["links"][0]["from"] = json!("owner");
        s["links"][1]["relation"] = json!("another");
        assert!(mesh_id(&s).is_err());
    }

    #[test]
    fn only_color_bearing_base_textures() {
        for f in [1, 17, 26, 27, -1] {
            assert!(!rgb_format(f));
        }
        for f in [3, 4, 10, 12, 25] {
            assert!(rgb_format(f));
        }
    }

    #[test]
    fn an_existing_output_never_gets_overwritten() {
        let current = std::env::current_dir().unwrap();
        let not_dir = current.join("Cargo.toml");
        assert!(destination(&current, &not_dir).is_err());
        assert!(destination(&current, &current.join("new_output")).is_err());
        assert!(destination(&current, &current).is_err());
    }

    #[test]
    fn test_strict_sampler_transport() {
        assert_eq!(sampler(1, 0, 0).unwrap(), "repeat");
        assert_eq!(sampler(2, 1, 1).unwrap(), "clamp");
        for (mode, u, v) in [(0, 1, 1), (1, 0, 1), (1, 2, 2), (1, -1, -1), (8, 1, 1)] {
            assert!(sampler(mode, u, v).is_err());
        }
    }

    #[test]
    fn material_identity_not_just_keyword() {
        assert!(reviewed_roles(NOFOG_SHADER, NOFOG_MATERIAL).is_ok());
        assert!(reviewed_roles(CORE_SHADER, CORE_MATERIAL).is_ok());
        assert!(reviewed_roles(DIFFUSE_SHADER, &"a".repeat(64)).is_ok());
        assert!(reviewed_roles(CORE_SHADER, NOFOG_MATERIAL).is_err());
        assert!(reviewed_roles(NOFOG_SHADER, CORE_MATERIAL).is_err());
        assert!(reviewed_roles("Custom/Standalone/WzDiffuse", CORE_MATERIAL).is_err());
    }

    #[test]
    fn material_profile_requires_reviewed_properties() {
        let mut meta = json!({
            "keywords":"", "render_queue":-1, "disabled_passes":[],
            "colors":{"_StandaloneColor":[0.8,0.56,1.0,1.0]}
        });
        assert!(!ordered::review(&meta, DIFFUSE_SHADER, &"1".repeat(64)).unwrap());
        meta["keywords"] = json!("_ALPHATEST_ON");
        assert!(ordered::review(&meta, DIFFUSE_SHADER, &"1".repeat(64)).is_err());
        meta["keywords"] = json!(reviewed_roles(NOFOG_SHADER, NOFOG_MATERIAL).unwrap().0);
        meta["colors"]["_EmisColor"] = json!([1.0, 1.0, 1.0, 1.0]);
        meta["floats"] = json!({"_EmissiveIntensity":6.0});
        assert!(ordered::review(&meta, NOFOG_SHADER, NOFOG_MATERIAL).unwrap());
        meta["floats"]["_EmissiveIntensity"] = json!(1.8);
        assert!(ordered::review(&meta, NOFOG_SHADER, NOFOG_MATERIAL).is_err());
        meta["floats"]["_EmissiveIntensity"] = json!(6.0);
        meta["disabled_passes"] = json!(["FORWARDBASE"]);
        assert!(ordered::review(&meta, NOFOG_SHADER, NOFOG_MATERIAL).is_err());
    }

    #[test]
    fn profile_rejects_preexisting_output_before_reading_source() {
        let current = std::env::current_dir().unwrap();
        let file = current.join("Cargo.toml");
        let id = "a".repeat(64);
        assert!(export_slots(&current, &id, &id, &file).is_err());
    }
}
