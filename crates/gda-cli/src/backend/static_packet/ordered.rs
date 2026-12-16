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

const TINT_MATERIAL: &str = "6c644215e4393f3e1196d274b1770e49ddd6ab1ec949675922a9a089c9c86390";
const TINT_ID: &str = "500ec7dbfdada8f10420d4fb018b8d3a56f66c3a9692490352dae94b30dc5b17";
const TINT_MAIN: &str = "878d9b7c31f2130357cae9c4232e1f611dead23aebec9050270d0ff6ac970653";
const PREFAB_MATERIAL: &str = "df7035d8e5049f27007f374b7ff495a736aba4b7cc818a6c710b2aa72a152855";
const PREFAB_OWNER_ID: &str = "3d291e28bde3ba6db449e989603d5aba37a35b5bbcfdfa0f0673e4399898cd3e";
const PREFAB_RENDERER_ID: &str = "ffae5b568446843f52744b9f3bb3e400136ec1040a056a8ca64e0f5b7413ce24";
const PREFAB_MESH_ID: &str = "7bc29967fad3c4b1251509471bdca2da3c4fe45076dbc4e101c7f399b62bcfaa";
const PREFAB_MATERIAL_ID: &str = "fb4dd766b7702a9fe25f27cd1568d29aae763ccf1fc16cd49a21d031741ee868";
const PREFAB_SHADER_ID: &str = "2934d1a6e711463f73e0f41c124525c927da0ddbfe23cd72e527f4a825981a1d";
const PREFAB_TEXTURE_ID: &str = "4e3d698b26ae23b0c4b7b25cf0f2eb3994f89de573d939a8990e00fe435d4ce5";

// Five BC7 maps passed at fixed 16 spp. Four BC4 variants remain unverified.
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
        "2f2eeb5271b950f144e27af6b0104bbd2eef27813cd969d099c6bb4235b91267" => (
            1.0,
            "b4214c6e5651ba30c6f452566057029a1afc240ede14acd2a9a674debe48db4d",
        ),
        "7cdfddb44e96b72243f0fb2e0af23098476f143b4c1b33c35f7ee14b187250bc" => (
            1.149999976158142,
            "eece45c96db52a1351b50354eed495b3ac7dd920b396121d1631dc307250d49e",
        ),
        "83bf372a27b1deeadcf78eb61c7d91ec30775c38dd477eb09c2ca3e7f0e49e06" => (
            1.149999976158142,
            "e78f12208be5a53a0bc8ef727454f99c2b6afc1b77285dfa325a4c280ecf8b47",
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
        // Only the exact non-scene closure below can use this exception.
        (DIFFUSE_SHADER, PREFAB_MATERIAL) => Ok((CORE_KEYWORDS, None)),
        (DIFFUSE_SHADER, _) => Ok(("", None)),
        (CORE_SHADER, TINT_MATERIAL) => Ok((CORE_KEYWORDS, Some(1.2000000476837158))),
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
        let tint = if material == TINT_MATERIAL {
            [1., 0.7556890249252319, 0.20392155647277832, 1.]
        } else {
            [1.; 4]
        };
        ensure!(
            meta["colors"]["_EmisColor"].as_array().is_some_and(|v| {
                v.len() == 4
                    && v.iter()
                        .zip(tint)
                        .all(|(channel, expected)| channel.as_f64() == Some(expected))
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
        let prefab = selection["root"]["type"] == "prefab";
        if prefab || material.sha256 == PREFAB_MATERIAL {
            // All 202 pinned WzDiffuse subprograms have disjoint keyword
            // tables from the eight saved tokens. Never infer this elsewhere.
            ensure!(
                prefab
                    && selection["root"]["id"] == PREFAB_OWNER_ID
                    && renderer.as_str() == Some(PREFAB_RENDERER_ID)
                    && slots.len() == 1
                    && slot["material_id"] == PREFAB_MATERIAL_ID
                    && slot["shader_id"] == PREFAB_SHADER_ID
                    && shader.sha256 == DIFFUSE_SHADER
                    && material.sha256 == PREFAB_MATERIAL
                    && meta["floats"]["_EmissiveIntensity"].as_f64() == Some(0.)
                    && texture_ids(slot, false)? == (PREFAB_TEXTURE_ID, None),
                "unsupported prefab shader, owner or texture"
            );
        }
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
            if material.sha256 == TINT_MATERIAL {
                ensure!(
                    slot["material_id"] == TINT_ID && base == TINT_MAIN && glow == Some(AO_GLOW),
                    "wrong Core tinted maps"
                );
            }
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
    let mut manifest = json!({
        "schema":"gdatb.manifest.v1","profile":"gdatb.static.slots.v1",
        "game_id":GAME,"build_id":lib.build,"owner_id":owner,"renderer_id":renderer,
        "mesh_id":mesh_id,"mesh":mesh,"materials":materials,"textures":textures,
        "files":payloads,"runtime_verified":false
    });
    if selection["root"]["type"] == "prefab" {
        ensure!(mesh_id == PREFAB_MESH_ID, "unexpected prefab mesh");
        manifest["source_scope"] = json!("prefab");
    }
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
        (
            "ao-3d5e40",
            "fe43b17b330166724592e845feb47b4f95e0af4132991dd600c7e9383e4e72e3",
            "9ad4b8d26ac1f052d01297278ca1fe3581815544b923f23dfbf96cd0707a0316",
            AO_SHADER,
            3,
        ),
        (
            "ao-5228d3",
            "b82afaee92fa1e3ca94bdec033c4aa2a2d87edfe33369b80d892274fc06494a4",
            "3af85c282c1e782648a5ce4de68e68e6d6bf4235173d8b6258cbff15954b14c3",
            AO_SHADER,
            3,
        ),
        (
            "ao-b39771",
            "02f10f13a26cf8ca09e7b65edbc30fe042a6a6e8561387cbb3531cdd77544fe6",
            "f16145cc6db09011c8a4cec13f21e7f1ae40270f908ed65d5143b954d7a76a43",
            AO_SHADER,
            3,
        ),
        (
            "core-tint",
            "b6c2a405af0808470a75253ffca8f2a9e9a86d53bb2bcc50f569f8f8b2882326",
            "048d0f459ff955e652dd9f0f6fa9b4744fd15964de250bef1d4ec5863b9cb1bc",
            CORE_SHADER,
            2,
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

#[test]
fn ao_secondary_cases_keep_source_exponent() {
    for (material, power, texture) in [
        (
            "2f2eeb5271b950f144e27af6b0104bbd2eef27813cd969d099c6bb4235b91267",
            1.0,
            "b4214c6e5651ba30c6f452566057029a1afc240ede14acd2a9a674debe48db4d",
        ),
        (
            "7cdfddb44e96b72243f0fb2e0af23098476f143b4c1b33c35f7ee14b187250bc",
            1.149999976158142,
            "eece45c96db52a1351b50354eed495b3ac7dd920b396121d1631dc307250d49e",
        ),
        (
            "83bf372a27b1deeadcf78eb61c7d91ec30775c38dd477eb09c2ca3e7f0e49e06",
            1.149999976158142,
            "e78f12208be5a53a0bc8ef727454f99c2b6afc1b77285dfa325a4c280ecf8b47",
        ),
    ] {
        assert_eq!(ao_recipe(material).unwrap(), (power, texture));
    }
    assert!(ao_recipe(CORE_MATERIAL).is_err());
}

#[test]
fn tinted_core_needs_its_exact_multiplier() {
    let mut meta = json!({
        "keywords":CORE_KEYWORDS, "disabled_passes":[], "render_queue":-1,
        "colors":{"_StandaloneColor":[0.53,0.53,0.53,1.0],"_EmisColor":[1.,0.7556890249252319,0.20392155647277832,1.]},
        "floats":{"_EmissiveIntensity":1.2000000476837158},
    });
    assert!(review(&meta, CORE_SHADER, TINT_MATERIAL).unwrap());
    meta["colors"]["_EmisColor"] = json!([1., 1., 1., 1.]);
    assert!(review(&meta, CORE_SHADER, TINT_MATERIAL).is_err());
    assert!(review(&meta, CORE_SHADER, CORE_MATERIAL).is_err());
    assert!(review(&meta, DIFFUSE_SHADER, CORE_MATERIAL).is_err());
}
