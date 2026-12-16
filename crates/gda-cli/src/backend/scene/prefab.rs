//! Discover independent serialized prefab roots. Scene aliases never qualify here.
use super::*;
use gda_unity::texture;
use proof::{collect_lod, component_refs, witness};

const DIFFUSE: &str = "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143";

fn authored(lib: &Library, owner: &Asset) -> Result<Value> {
    let f = &lib.files[owner.member];
    ensure!(
        owner.category == "prefab" && !is_scene(&f.identity.container),
        "not a standalone prefab"
    );
    let mut lod = HashMap::new();
    collect_lod(&mut lod, owner.member, f)?;
    let mut v = witness(lib, owner, &lod)?;
    let classes = v["root"]["components"]
        .as_array()
        .context("prefab components")?;
    ensure!(
        classes.len() == 3
            && v["root"]["active_self"] == true
            && v["enabled"] == true
            && v["ancestors"] == json!([])
            && v["children"] == json!([]),
        "prefab requires active leaf owner"
    );
    ensure!(
        v["material_ids"]
            .as_array()
            .is_some_and(|ids| ids.len() == 1),
        "prefab requires one material"
    );
    let m = lib
        .assets
        .get(v["material_ids"][0].as_str().context("material id")?)
        .context("unresolved prefab material")?;
    let sh = shader(lib, m)?;
    ensure!(sh.sha256 == DIFFUSE, "not reviewed diffuse shader");
    let parsed = material::parse(lib.raw(m)?)?;
    let mut links = parsed["textures"]
        .as_array()
        .context("texture table")?
        .iter()
        .filter(|t| t["property"] == "_MainTex");
    let main = links.next().context("missing main texture record")?;
    ensure!(links.next().is_none(), "duplicate main texture property");
    let pair = ptr(&main["texture"])?;
    v["shader_id"] = json!(sh.id);
    v["shader_sha256"] = json!(sh.sha256);
    v["material_sha256"] = json!(m.sha256);
    v["main_tex"] = json!({"file_id":pair.0,"path_id":pair.1.to_string(),"scale":main["scale"],"offset":main["offset"]});
    if pair == (0, 0) {
        v["texture_id"] = Value::Null;
        v["texture"] = Value::Null;
    } else {
        let image =
            binding(lib, m.member, pair, 28).context("unresolved non-null prefab texture")?;
        let t = texture::parse(lib.raw(image)?)?;
        v["texture_id"] = json!(image.id);
        v["texture"] = json!({
           "width":t.width,"height":t.height,"format":t.format,"color_space":t.color_space,"mips":t.mips,
           "sha256":image.sha256,"payload_sha256":sha256_bytes(lib.payload(image)?),
           "source":lib.files[image.member].identity.source,"filter_mode":t.filter_mode,
           "wrap_u":t.wrap_u,"wrap_v":t.wrap_v,"member":image.key.file(),
           "source_sha256":image.key.sha(),"path_id":image.key.id().to_string()
        });
    }
    Ok(v)
}

/// No alternate owner, guessed texture, or scene fallback.
pub(in crate::backend) fn checked_prefab<'a>(
    lib: &'a Library,
    owner: &str,
    renderer: &str,
) -> Result<&'a Asset> {
    let obj = lib.assets.get(owner).context("unknown prefab owner")?;
    let v = authored(lib, obj)?;
    ensure!(v["renderer_id"] == renderer, "wrong prefab renderer");
    ensure!(
        v["lod"] == json!([]) && v["renderer_dependencies"] == json!([]),
        "prefab requires external renderer data"
    );
    ensure!(v["texture_id"].is_string(), "authored null _MainTex");
    Ok(obj)
}

fn discover(lib: &Library) -> Result<(BTreeMap<String, usize>, Vec<Value>)> {
    let mut counts = BTreeMap::<String, usize>::new();
    let mut found = Vec::new();
    for (idx, f) in lib.files.iter().enumerate() {
        if is_scene(&f.identity.container) {
            continue;
        }
        for obj in f.table.iter().filter(|o| o.class_id == 23) {
            *counts.entry("non_scene_renderer".into()).or_default() += 1;
            let r = renderer::parse(23, raw::slice(&f.data, obj.offset, obj.size)?)?;
            let materials = r["materials"]
                .as_array()
                .context("missing material array")?;
            let [slot] = materials.as_slice() else {
                *counts.entry("non_single_slot".into()).or_default() += 1;
                continue;
            };
            let Some(m) = binding(lib, idx, ptr(slot)?, 21) else {
                *counts.entry("unresolved_material".into()).or_default() += 1;
                continue;
            };
            let Ok(program) = shader(lib, m) else {
                *counts.entry("unresolved_shader".into()).or_default() += 1;
                continue;
            };
            if program.sha256 != DIFFUSE {
                *counts.entry("other_shader".into()).or_default() += 1;
                continue;
            }
            *counts.entry("diffuse".into()).or_default() += 1;
            let (file, owner) = ptr(&r["game_object"])?;
            ensure!(file == 0, "external owner");
            let id = stable(lib, f, owner)?;
            let kind = lib.assets.get(&id).map_or("internal", |a| a.category);
            *counts.entry(kind.into()).or_default() += 1;
            let refs = component_refs(body(f, owner, 1)?)?;
            let mut classes = refs
                .iter()
                .map(|p| {
                    if p.0 == 0 {
                        f.object(p.1).map_or(-1, |o| o.class_id)
                    } else {
                        -1
                    }
                })
                .collect::<Vec<_>>();
            classes.sort();
            if classes != [4, 23, 33] || !refs.contains(&(0, obj.path_id)) {
                *counts.entry("other_components".into()).or_default() += 1;
                continue;
            }
            *counts.entry("clean_components".into()).or_default() += 1;
            let class = |cls| {
                refs.iter()
                    .find(|p| f.object(p.1).is_some_and(|o| o.class_id == cls))
                    .map(|p| p.1)
                    .context("missing component")
            };
            let t = node(lib, f, class(4)?)?;
            if t.parent != 0
                || !t.children.is_empty()
                || !t.active
                || t.owner != owner
                || r["flags"][0] != 1
            {
                *counts.entry("not_active_isolated_root".into()).or_default() += 1;
                continue;
            }
            let Some(mesh) = binding(lib, idx, filter_mesh(f, &[class(33)?], owner)?, 43) else {
                *counts.entry("unresolved_mesh".into()).or_default() += 1;
                continue;
            };
            ensure!(kind == "prefab", "non-prefab isolated diffuse root");
            let row = authored(
                lib,
                lib.assets.get(&id).context("missing independent root")?,
            )?;
            ensure!(
                row["renderer_id"] == stable(lib, f, obj.path_id)?
                    && row["mesh_id"] == mesh.id
                    && row["material_ids"][0] == m.id,
                "prefab binding disagreement"
            );
            found.push(row);
        }
    }
    found.sort_by(|a, b| a["owner_id"].as_str().cmp(&b["owner_id"].as_str()));
    Ok((counts, found))
}

pub(crate) fn prefab_proof(source: &Path) -> Result<Value> {
    let lib = Library::open(source)?;
    let (counts, roots) = discover(&lib)?;
    Ok(
        json!({"schema":"gdatb.prefab_hierarchy.v2","game_id":GAME,"build_id":lib.build,
        "runtime_verified":false,"verified_sources":lib.sources,"counts":counts,"roots":roots}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[ignore = "requires the pinned local Source files in GDATB_TEST_SOURCE"]
    fn pinned_source_static_roots() -> Result<()> {
        let root = std::env::var_os("GDATB_TEST_SOURCE").context("set GDATB_TEST_SOURCE")?;
        let lib = Library::open(Path::new(&root))?;
        let (counts, found) = discover(&lib)?;
        assert_eq!(found.len(), 11);
        assert_eq!(
            found.iter().filter(|v| v["texture_id"].is_string()).count(),
            1
        );
        assert!(found
            .iter()
            .all(|v| v["source_scope"] == "prefab" && v["verified_sources"] == 77));
        let n = |k: &str| counts.get(k).copied().unwrap_or(0);
        assert_eq!(
            n("non_scene_renderer"),
            n("non_single_slot")
                + n("unresolved_material")
                + n("unresolved_shader")
                + n("other_shader")
                + n("diffuse")
        );
        assert_eq!(n("diffuse"), n("other_components") + n("clean_components"));
        assert_eq!(
            n("clean_components"),
            n("not_active_isolated_root") + n("unresolved_mesh") + found.len()
        );
        for row in found {
            let owner = row["owner_id"].as_str().unwrap();
            let renderer = row["renderer_id"].as_str().unwrap();
            assert!(checked_prefab(&lib, owner, owner).is_err());
            assert_eq!(
                checked_prefab(&lib, owner, renderer).is_ok(),
                row["texture_id"].is_string()
            );
        }
        Ok(())
    }
}
