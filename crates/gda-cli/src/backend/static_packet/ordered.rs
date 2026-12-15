//! New, opt-in ordered-slot packet, kept distinct from the legacy single
//! and dual PNG profiles. No implicit material sharing by name or geometry.
use super::{texture_ids, texture_png, Library, Packet, CORE_MATERIAL, CORE_SHADER, GAME};
use anyhow::{bail, ensure, Context, Result};
use gda_core::sha256_bytes;
use gda_unity::texture;
use serde_json::{json, Value};
use std::collections::BTreeMap;

pub(super) const DIFFUSE_SHADER: &str =
    "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143";
pub(super) const NOFOG_SHADER: &str =
    "5abfbecfcbb3071f1418e77bca5133a4283a3cbc8b1863be1eddf278e59d0482";
pub(super) const NOFOG_MATERIAL: &str =
    "c22d10c4aaecff8ae66cad8837d8568cb6298bc1c49c30679c247975630e69f1";
const EMISSION: &str = "_EmissivieTexture";
const CORE_KEYWORDS: &str = "_DISSOLVEINVERT_OFF _DISSOLVE_OFF _EMISSION _FOG _RIM_OFF _SPECULAR_OFF _TRIPLANARFROMTOP_OFF _VIEWPORT_RIM";
const NOFOG_KEYWORDS: &str = "_DISSOLVEINVERT_OFF _DISSOLVE_OFF _EMISSION _FOG_OFF _RIM_OFF _SPECULAR_OFF _TRIPLANARFROMTOP_OFF _VIEWPORTRIM_OFF";
const AO_SHADER: &str = "6d92cac9f8b3fa9f858957353e10d3b364b9b6db166c49a9e3bb1d927bdcac89";
const AO_BASE: &str = "8768005333b66c73a654b1e9d02b3dc663c6bf4557e04bb674cb9634ea325830";
const AO_GLOW: &str = "680b67cadb10d7378b680f98a3bf2962536fe1b74e1320e644183bccf28e6bf2";

// Only two BC7 variants passed all CPU controls. Three more BC7 and four
// BC4 variants stay on hold pending independent evidence.
fn ao_recipe(material: &str) -> Result<(f64, &'static str)> {
    Ok(match material {
        "b788008bb8bd2d759be005bc773fcdaf0763453976a5bf6418389f9f9cfec6bb" => (
            1.0,
            "dd360377204070eae0fdca3a3a84bb44976dc8869d1dff41f0d645d874a72a02",
        ),
        "ceeac95e8941ec070184af5028a47176d9b3354dc0af8b7d278e3f63805f515a" => (
            1.0,
            "9165092ebacb0a06ea24435ad9f397ed811fc59c3720e33b6c60e7664cb770d7",
        ),
        _ => bail!("unreviewed AO material"),
    })
}

const BUDGET: usize = 256 << 20;

pub(super) fn sampler(mode: i32, u: i32, v: i32) -> Result<&'static str> {
    // LOD zero proof only. Trilinear mode bilinearly samples this level.
    ensure!(matches!(mode, 1 | 2), "unreviewed texture filter");
    match (u, v) {
        (0, 0) => Ok("repeat"),
        (1, 1) => Ok("clamp"),
        _ => bail!("unreviewed texture wrap modes"),
    }
}

pub(super) fn reviewed_roles(shader: &str, material: &str) -> Result<(&'static str, Option<f64>)> {
    match (shader, material) {
        (AO_SHADER, id) if ao_recipe(id).is_ok() => Ok(("", Some(1.0))),
        (DIFFUSE_SHADER, _) => Ok(("", None)),
        (CORE_SHADER, CORE_MATERIAL) => Ok((CORE_KEYWORDS, Some(1.7999999523162842))),
        (NOFOG_SHADER, NOFOG_MATERIAL) => Ok((NOFOG_KEYWORDS, Some(6.0))),
        _ => bail!("unreviewed shader and material pair"),
    }
}

pub(super) fn review(meta: &Value, shader: &str, material: &str) -> Result<bool> {
    let (keywords, strength) = reviewed_roles(shader, material)?;
    ensure!(
        meta["keywords"] == keywords
            && meta["render_queue"] == -1
            && meta["disabled_passes"] == json!([])
            && meta["colors"]["_StandaloneColor"]
                .as_array()
                .is_some_and(|t| {
                    t.len() == 4
                        && t.iter()
                            .all(|v| v.as_f64().is_some_and(|x| (0.0..=1.0).contains(&x)))
                }),
        "unsupported shader variant, pass or tint"
    );
    if let Some(strength) = strength {
        ensure!(
            meta["colors"]["_EmisColor"].as_array().is_some_and(|v| {
                v.len() == 4 && v.iter().all(|channel| channel.as_f64() == Some(1.0))
            }) && meta["floats"]["_EmissiveIntensity"].as_f64() == Some(strength),
            "unsupported emission parameters"
        );
    }
    if shader == AO_SHADER {
        let (power, _) = ao_recipe(material)?;
        ensure!(
            meta["floats"]["_AOIntensity"].as_f64() == Some(power),
            "unreviewed AO power"
        );
    }
    Ok(strength.is_some())
}

fn descriptor(lib: &Library, id: &str) -> Result<(Value, Vec<u8>)> {
    let tex = lib.asset(id).context("missing texture")?;
    let t = texture::parse(lib.raw(tex)?)?;
    ensure!(
        t.width > 0
            && t.height > 0
            && u64::from(t.width) * u64::from(t.height) <= 16_777_216
            && t.mips > 0
            && t.image_count == 1
            && t.dimension == 2,
        "unsupported texture dimensions"
    );
    let filter = sampler(t.filter_mode, t.wrap_u, t.wrap_v)?;
    let (old, png) = texture_png(lib, id)?;
    let descriptor = json!({
        "schema":"gdatb.texture.v1","game_id":GAME,"build_id":lib.build,"texture_id":id,
        "payload_sha256":old["payload_sha256"],"source_path":old["source"],"source_format":t.format,
        "source":{"game_id":GAME,"build_id":lib.build,"source_sha256":tex.key.sha(),
                  "member":tex.key.file(),"path_id":tex.key.id().to_string()},
        "source_channels":if t.format == 3 {"RGB"} else {"RGBA"},"file_mip_count":1,
        "width":t.width,"height":t.height,"mip_count":t.mips,"encoding":"PNG",
        "color_space":if t.color_space == 1 {"sRGB"} else {"Non-Color"},
        "alpha":"STRAIGHT","orientation":"identity","file":format!("{id}.png"),
        "sha256":sha256_bytes(&png),"filter_mode":t.filter_mode,"wrap_u":t.wrap_u,"wrap_v":t.wrap_v,
        "sampler":filter
    });
    Ok((descriptor, png))
}

pub(super) fn packet(
    lib: &Library,
    selection: &Value,
    authored: &Value,
    mut mesh: Value,
    obj: Vec<u8>,
) -> Result<Packet> {
    let mut files = vec![
        ("mesh.obj".to_owned(), obj),
        ("selection.json".to_owned(), serde_json::to_vec(selection)?),
        ("authored.json".to_owned(), serde_json::to_vec(authored)?),
    ];
    let mut size: usize = files.iter().map(|(_, b)| b.len()).sum();
    ensure!(size <= BUDGET, "packet byte budget");
    let renderer = &authored["renderer_id"];
    let mut seen = BTreeMap::new();
    let mut textures: Vec<Value> = Vec::new();
    let mut materials = Vec::new();
    let mut material_ids = Vec::new();
    let mut uses_uv1 = false;
    let mut texture_ids_ordered = Vec::new();
    let slots = authored["slots"].as_array().context("missing slots")?;
    for (index, slot) in slots.iter().enumerate() {
        ensure!(slot["slot"] == index, "unordered source slots");
        let lookup = |key: &str| {
            slot[key]
                .as_str()
                .and_then(|id| lib.asset(id))
                .context("unresolved or unbound material dependency")
        };
        let material = lookup("material_id")?;
        let shader = lookup("shader_id")?;
        let node = selection["objects"]
            .as_array()
            .context("missing objects")?
            .iter()
            .find(|n| n["id"] == slot["material_id"] && n["class_id"] == 21)
            .context("material missing from selection")?;
        let meta = &node["metadata"];
        let core = review(meta, &shader.sha256, &material.sha256)?;
        let ambient = shader.sha256 == AO_SHADER;
        material_ids.push(&slot["material_id"]);
        let roles = if ambient {
            uses_uv1 = true;
            let (_, ao) = ao_recipe(&material.sha256)?;
            let roles = vec![
                ("_MainTex", AO_BASE, "Base Color"),
                (EMISSION, AO_GLOW, "Emission Color"),
                ("_AO", ao, "Ambient Occlusion"),
            ];
            let all = slot["textures"].as_array().context("no AO texture table")?;
            ensure!(
                all.iter().filter(|t| t["texture_id"] != "unbound").count() == roles.len()
                    && roles.iter().all(|&(prop, id, _)| all
                        .iter()
                        .any(|t| t["property"] == prop && t["texture_id"] == id)),
                "unreviewed AO texture bindings"
            );
            roles
        } else {
            let (base, glow) = texture_ids(slot, core)?;
            let mut roles = vec![("_MainTex", base, "Base Color")];
            if let Some(id) = glow {
                roles.push((EMISSION, id, "Emission Color"));
            }
            roles
        };
        for (prop, id, node) in roles {
            let source = meta["textures"]
                .as_array()
                .context("texture list")?
                .iter()
                .find(|t| t["property"] == prop)
                .context("missing UV binding")?;
            let position = if let Some(&position) = seen.get(id) {
                position
            } else {
                let (row, png) = descriptor(lib, id)?;
                ensure!(png.len() <= BUDGET - size, "packet byte budget");
                size += png.len();
                files.push((
                    row["file"]
                        .as_str()
                        .context("missing file name")?
                        .to_owned(),
                    png,
                ));
                let position = textures.len();
                textures.push(row);
                seen.insert(id, position);
                texture_ids_ordered.push(id);
                position
            };
            let image = &textures[position];
            ensure!(
                !core
                    || (image["source_format"] == 25
                        && image["color_space"] == "sRGB"
                        && ((ambient && prop != "_AO") || source["texture"]["file_id"] == 0)),
                "unsupported emission texture profile"
            );
            materials.push(json!({
                "schema":"gdatb.material.v1","game_id":GAME,"build_id":lib.build,
                "renderer_id":renderer,"slot":index,"material_id":slot["material_id"],
                "shader_sha256":shader.sha256,"property":prop,"texture_id":id,
                "uv_set":u8::from(prop == "_AO"),"scale":source["scale"],"offset":source["offset"],
                "sampler":image["sampler"],"channel":if prop=="_AO" {"R"} else {"RGB"},"node":node
            }));
        }
    }
    let payloads = files
        .iter()
        .map(|(name, bytes)| {
            json!({
                "file":name,"type":name.rsplit('.').next(),"sha256":sha256_bytes(bytes)
            })
        })
        .collect::<Vec<_>>();
    let owner = &selection["root"]["id"];
    let mesh_id = super::mesh_id(selection)?;
    if uses_uv1 {
        let geo = lib.asset(mesh_id).context("AO geometry missing")?;
        let m = gda_unity::mesh::parse(lib.raw(geo)?)?;
        ensure!(m.vertex_count <= 100_000, "AO UV budget");
        let data = lib.payload(geo)?;
        let uv = gda_unity::geometry::uv_layer(&m, data, 1)?.context("required UV1 absent")?;
        let packed = uv
            .iter()
            .flatten()
            .flat_map(|v| v.to_le_bytes())
            .collect::<Vec<_>>();
        mesh["uv1"] = json!({
            "schema":"gdatb.uv.v1", "game_id":GAME, "build_id":lib.build,
            "member":geo.key.file(), "source_sha256":geo.key.sha(), "mesh_id":mesh_id,
            "payload_sha256":sha256_bytes(data), "layer":1, "vertices":m.vertex_count,
            "uv":uv, "uv_sha256":sha256_bytes(&packed)
        });
    }
    let manifest = json!({
        "schema":"gdatb.manifest.v1","profile":"gdatb.static.slots.v1",
        "game_id":GAME,"build_id":lib.build,"owner_id":owner,"renderer_id":renderer,
        "mesh_id":mesh_id,"mesh":mesh,"materials":materials,"textures":textures,
        "files":payloads,"runtime_verified":false
    });
    let bytes = serde_json::to_vec_pretty(&manifest)?;
    ensure!(bytes.len() <= 8 << 20, "slot manifest budget");
    let receipt = json!({
        "status":"STATIC_INPUT","manifest_sha256":sha256_bytes(&bytes),"owner_id":owner,
        "renderer_id":renderer,"mesh_id":mesh_id,"material_ids":material_ids,
        "texture_ids":texture_ids_ordered,"runtime_verified":false
    });
    files.push(("manifest.json".to_owned(), bytes));
    Ok(Packet { files, receipt })
}

#[test]
#[ignore = "requires the pinned local Source files in GDATB_TEST_SOURCE"]
fn pinned_slot_samples() -> Result<()> {
    use std::path::PathBuf;
    let root =
        PathBuf::from(std::env::var_os("GDATB_TEST_SOURCE").context("source")?).canonicalize()?;
    let lib = Library::open(&root)?;
    // The test is read-only unless the caller opts into *new*, private packet
    // directories for Blender. Never create these under the source directory.
    let examples = std::env::var_os("GDATB_SLOT_EXAMPLES").map(PathBuf::from);
    let cases = [
        (
            "diffuse",
            "e329a8176b0b61d9160993a5ef70b1f308935c2374a2ac34bb122b44d5f3ce5b",
            "efc230f1103dd7f5f37f001fb931cf33d442aa17e8653487283cd3ccdd7fcd19",
            DIFFUSE_SHADER,
            1,
        ),
        (
            "trainstation",
            "26c87d9e0218bf4d90d99005ea575f8321e5e23de8cc2c7941908a86ed64324a",
            "600b086b067f5c55cf80e3c2f9b320fdbf4c38f3bcf83265c68abc1cabd0f686",
            CORE_SHADER,
            2,
        ),
        (
            "nofog",
            "f5a820c28259719af27f1fa1a4848ef2cb1ac876e3fb2ab6ca5e2924495bb1c9",
            "b18ef75bb2e379cdb01e5ec4ae51100e97070703ad8c74a94f28bdef9410800d",
            NOFOG_SHADER,
            2,
        ),
        (
            "ao-30ca66",
            "a1f86932e3262d97ace1054b0e4bda88518f388caccea8d52717aef3b67f72da",
            "79a461121a6a3d4e5c67909f8107833d39efff73b377af3355a09860842a6429",
            AO_SHADER,
            3,
        ),
        (
            "ao-172012",
            "5bc14cbd09ee40254caaf3ac8c44cebf9c1a4ec3caf87be1b8f2920fc420a96e",
            "1c370820f4f2c76902a6a7d6fc280cd65800e84da43522f36f1853c5b7d9823f",
            AO_SHADER,
            3,
        ),
    ];
    for (tag, owner, renderer, shader, maps) in cases {
        let packet = super::prepare_profile(&lib, owner, renderer, true).context(tag)?;
        let (name, bytes) = packet.files.last().context("no manifest")?;
        assert_eq!(name, "manifest.json");
        let data: Value = serde_json::from_slice(bytes)?;
        assert_eq!(data["profile"], "gdatb.static.slots.v1");
        assert_eq!(data["materials"][0]["shader_sha256"], shader);
        assert_eq!(data["materials"][0]["property"], "_MainTex");
        assert_eq!(data["textures"].as_array().unwrap().len(), maps);
        if maps == 3 {
            assert_eq!(data["materials"][2]["property"], "_AO");
            assert_eq!(data["materials"][2]["channel"], "R");
            assert_eq!(data["materials"][2]["uv_set"], 1);
            assert_eq!(data["mesh"]["uv1"]["vertices"], data["mesh"]["vertices"]);
        }
        if maps >= 2 {
            assert_eq!(data["materials"][1]["property"], EMISSION);
            assert_ne!(
                data["textures"][0]["texture_id"],
                data["textures"][1]["texture_id"]
            );
        }
        if let Some(base) = &examples {
            let out = super::destination(&root, &base.join(tag))?;
            packet.publish(&out)?;
        }
    }
    Ok(())
}

#[test]
fn ao_uses_its_own_pinned_material_and_exponent() {
    let material = "ceeac95e8941ec070184af5028a47176d9b3354dc0af8b7d278e3f63805f515a";
    assert!(reviewed_roles(AO_SHADER, material).is_ok());
    assert!(reviewed_roles(AO_SHADER, CORE_MATERIAL).is_err());
    let mut meta = json!({"keywords":"", "render_queue":-1, "disabled_passes":[],
        "colors":{"_StandaloneColor":[0.5,0.5,0.5,1.0], "_EmisColor":[1.0,1.0,1.0,1.0]},
        "floats":{"_EmissiveIntensity":1.0,"_AOIntensity":1.0}});
    assert!(review(&meta, AO_SHADER, material).unwrap());
    meta["floats"]["_AOIntensity"] = json!(0.8);
    assert!(review(&meta, AO_SHADER, material).is_err());
}
