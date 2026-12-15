//! Compare serialized renderer slots with a *reported* snapshot. A delta does
//! not prove who produced either input, which script ran or what was visible.
//! IDs are GDATB's 64-character lowercase hex IDs, not path IDs or names.
//! null/omission = no evidence. "unbound" = explicitly empty reference.
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const MAX_INPUT: usize = 1_048_576;
const MAX_SLOTS: usize = 256;
const MAX_FIELDS: usize = 4096;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Snapshot {
    schema: String,
    provenance: String,
    session: String,
    frame: u64,
    authored: Side,
    observed: Side,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Side {
    game: String,
    build: String,
    renderer_id: String,
    slots: Vec<Slot>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Slot {
    slot: u16,
    material_id: Option<String>,
    #[serde(default)]
    shader_id: Shader,
    #[serde(default)]
    colors: Vec<Color>,
    #[serde(default)]
    floats: Vec<Float>,
    #[serde(default)]
    textures: Vec<Texture>,
}

// An unrequested shader should not affect a material-only comparison.
// An explicitly unknown shader (null) must yield an unknown field.
#[derive(Default)]
struct Shader(Option<Option<String>>);

impl<'de> Deserialize<'de> for Shader {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        Ok(Self(Some(Option::<String>::deserialize(d)?)))
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Color {
    property: String,
    rgba: Option<[f32; 4]>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Float {
    property: String,
    value: Option<f32>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Texture {
    property: String,
    texture_id: Option<String>,
}

fn digest(s: &str) -> bool {
    s.len() == 64
        && s.bytes()
            .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
}

fn identifier(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 128
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._:-".contains(&c))
}

fn reference(id: Option<&str>) -> Result<Value, String> {
    match id {
        None => Ok(Value::Null),
        Some(id) if id == "unbound" || digest(id) => Ok(json!(id)),
        _ => Err("expected a GDATB asset ID, unbound or null".into()),
    }
}

type Key<'a> = (u16, &'static str, Option<&'a str>);
type Fields<'a> = BTreeMap<Key<'a>, Value>;

fn fields<'a>(side: &'a Side) -> Result<Fields<'a>, String> {
    let mut out = Fields::new();
    for s in &side.slots {
        let slot = s.slot;
        if usize::from(slot) >= MAX_SLOTS {
            return Err("material slot index exceeds limit".into());
        }
        let id = reference(s.material_id.as_deref())?;
        if out.insert((slot, "material_id", None), id).is_some() {
            return Err("duplicate material slot".into());
        }
        if let Some(shader) = &s.shader_id.0 {
            out.insert((slot, "shader_id", None), reference(shader.as_deref())?);
        }
        let mut props = BTreeSet::new();
        let mut add = |name: &'a str, kind: &'static str, value: Value| -> Result<(), String> {
            if name.is_empty()
                || name.len() > 256
                || name.chars().any(char::is_control)
                || !props.insert(name)
            {
                return Err("empty, invalid or duplicate material property".into());
            }
            out.insert((slot, kind, Some(name)), value);
            Ok(())
        };
        for p in &s.colors {
            if p.rgba
                .is_some_and(|rgba| rgba.iter().any(|v| !v.is_finite()))
            {
                return Err("nonfinite color".into());
            }
            add(p.property.as_str(), "color", json!(p.rgba))?;
        }
        for p in &s.floats {
            if p.value.is_some_and(|x| !x.is_finite()) {
                return Err("nonfinite material float".into());
            }
            add(p.property.as_str(), "float", json!(p.value))?;
        }
        for p in &s.textures {
            add(
                p.property.as_str(),
                "texture_id",
                reference(p.texture_id.as_deref())?,
            )?;
        }
        if out.len() > MAX_FIELDS {
            return Err("too many material fields".into());
        }
    }
    Ok(out)
}

/// The two sides must identify the same game, build and renderer. A slot is
/// addressed by its explicit index, not by vector order or by material name.
/// A proven field delta is still useful when other fields are unknown.
pub fn compare_json(bytes: &[u8]) -> Result<Value, String> {
    if bytes.len() > MAX_INPUT {
        return Err("material snapshot exceeds 1 MiB".into());
    }
    let s: Snapshot =
        serde_json::from_slice(bytes).map_err(|e| format!("invalid material snapshot: {e}"))?;
    let (a, b) = (&s.authored, &s.observed);
    if s.schema != "gdatb.materials.v1"
        || !matches!(s.provenance.as_str(), "fixture" | "provider_report")
        || !identifier(&s.session)
        || !identifier(&a.game)
        || !digest(&a.build)
        || !digest(&a.renderer_id)
        || (a.game.as_str(), &a.build, &a.renderer_id)
            != (b.game.as_str(), &b.build, &b.renderer_id)
    {
        return Err("invalid snapshot provenance or mismatched renderer identity".into());
    }
    let (left, right) = (fields(a)?, fields(b)?);
    let keys: BTreeSet<_> = left.keys().chain(right.keys()).copied().collect();
    let mut comparisons = Vec::new();
    let (mut changed, mut unknown) = (0usize, 0usize);
    for key @ (slot, field, property) in keys {
        let before = left.get(&key).unwrap_or(&Value::Null);
        let after = right.get(&key).unwrap_or(&Value::Null);
        let bound = [&left, &right].iter().all(|map| {
            map.get(&(slot, "material_id", None))
                .and_then(Value::as_str)
                .is_some_and(digest)
        });
        let status = if before.is_null() || after.is_null() || (field != "material_id" && !bound) {
            unknown += 1;
            "UNKNOWN"
        } else if before == after {
            "UNCHANGED"
        } else {
            changed += 1;
            "CHANGED"
        };
        comparisons.push(json!({"slot":slot,"field":field,"property":property,
            "authored":before,"observed":after,"status":status}));
    }
    let status = if changed > 0 {
        "CHANGED"
    } else if unknown > 0 || comparisons.is_empty() {
        "UNKNOWN"
    } else {
        "UNCHANGED"
    };
    Ok(json!({"schema":"gdatb.materials.diff.v1","status":status,
        "game":a.game,"build":a.build,"renderer_id":a.renderer_id,
        "session":s.session,"frame":s.frame,"provenance":s.provenance,
        "scope":"REPORTED_FIELDS_ONLY","verified_runtime":false,
        "changed":changed,"unknown":unknown,"comparisons":comparisons}))
}

// Only consume native Library::selection output, never resolve by name.
// The backend has already resolved external file IDs against member tables.
struct Graph<'a> {
    nodes: BTreeMap<&'a str, &'a Value>,
    edges: BTreeMap<&'a str, BTreeMap<&'a str, &'a str>>,
}

fn array(v: &Value) -> Result<&Vec<Value>, String> {
    v.as_array()
        .ok_or_else(|| "missing array in selection".into())
}

fn text(v: &Value) -> Result<&str, String> {
    v.as_str()
        .ok_or_else(|| "missing string in selection".into())
}

impl<'a> Graph<'a> {
    fn index(v: &'a Value, renderer: &str) -> Result<Self, String> {
        if v["evidence"] != "SERIALIZED_REFERENCES"
            || v["truncated"] != false
            || !array(&v["unresolved"])?.is_empty()
        {
            return Err("not a complete serialized selection".into());
        }
        let mut graph = Self {
            nodes: BTreeMap::new(),
            edges: BTreeMap::new(),
        };
        for node in array(&v["objects"])? {
            let id = text(&node["id"])?;
            if !digest(id) || graph.nodes.insert(id, node).is_some() {
                return Err("invalid or duplicate selection node".into());
            }
        }
        let mut owners = 0;
        for link in array(&v["links"])? {
            let from = text(&link["from"])?;
            let to = text(&link["to"])?;
            let rel = text(&link["relation"])?;
            let source = graph.nodes.get(from).ok_or("missing edge source")?;
            if !graph.nodes.contains_key(to) {
                return Err("missing edge target".into());
            }
            if rel == "m_Component" && to == renderer && source["class_id"] == 1 {
                if v["root"]["type"] == "instance" && v["root"]["id"] != from {
                    return Err("renderer does not belong to selected placement".into());
                }
                owners += 1;
            }
            if (rel == "shader" || rel.starts_with("materials[") || rel.starts_with("textures["))
                && graph
                    .edges
                    .entry(from)
                    .or_default()
                    .insert(rel, to)
                    .is_some()
            {
                return Err("ambiguous material edge".into());
            }
        }
        if owners != 1 {
            return Err("expected exactly one renderer owner".into());
        }
        Ok(graph)
    }

    fn resolve(
        &self,
        from: &str,
        rel: &str,
        ptr: &Value,
        classes: &[i64],
    ) -> Result<&'a str, String> {
        let file = ptr["file_id"]
            .as_i64()
            .filter(|n| (0..=i32::MAX as i64).contains(n))
            .ok_or("invalid file ID")?;
        let path = text(&ptr["path_id"])?;
        let signed = path.parse::<i64>().map_err(|_| "invalid signed path ID")?;
        if path != signed.to_string() {
            return Err("noncanonical signed path ID".into());
        }
        let edge = self.edges.get(from).and_then(|map| map.get(rel));
        if signed == 0 {
            if file != 0 || edge.is_some() {
                return Err("inconsistent empty reference".into());
            }
            return Ok("unbound");
        }
        let id = *edge.ok_or("missing typed material reference")?;
        let target = self.nodes[id];
        if !target["class_id"]
            .as_i64()
            .is_some_and(|c| classes.contains(&c))
            || target["path_id"] != path
        {
            return Err("reference type or path mismatch".into());
        }
        if file == 0 {
            let origin = self.nodes[from];
            for key in ["source_sha256", "member"] {
                if text(&origin[key])? != text(&target[key])? {
                    return Err("local reference crosses serialized member".into());
                }
            }
        }
        Ok(id)
    }

    fn check_count(&self, id: &str, count: usize) -> Result<(), String> {
        if self.edges.get(id).map_or(0, BTreeMap::len) != count {
            return Err("extra or missing material dependency".into());
        }
        Ok(())
    }
}

/// Convert a backend selection into a normalized authored side. Opaque IDs
/// and metadata are taken only from the verified local Library selection.
pub fn authored_slots(
    selection: &Value,
    game: &str,
    build: &str,
    renderer_id: &str,
) -> Result<Value, String> {
    if !identifier(game) || !digest(build) || !digest(renderer_id) {
        return Err("invalid source scope".into());
    }
    let graph = Graph::index(selection, renderer_id)?;
    let renderer = graph
        .nodes
        .get(renderer_id)
        .ok_or("renderer not in selection")?;
    if !matches!(renderer["class_id"].as_i64(), Some(23 | 137)) {
        return Err("expected mesh renderer or skinned mesh renderer".into());
    }
    let pointers = array(&renderer["metadata"]["materials"])?;
    if pointers.len() > MAX_SLOTS {
        return Err("too many material slots".into());
    }
    let mut slots = Vec::new();
    let mut total = 0usize;
    let mut bound_count = 0;
    for (slot, ptr) in pointers.iter().enumerate() {
        let id = graph.resolve(renderer_id, &format!("materials[{slot}]"), ptr, &[21])?;
        let mut item = json!({"slot":slot,"material_id":id});
        total += 1;
        if id != "unbound" {
            bound_count += 1;
            let meta = &graph.nodes[id]["metadata"];
            let shader = graph.resolve(id, "shader", &meta["shader"], &[48])?;
            item["shader_id"] = json!(shader);
            let mut count = usize::from(shader != "unbound");
            total += 1;
            for (key, field) in [("colors", "rgba"), ("floats", "value")] {
                let map = meta[key]
                    .as_object()
                    .ok_or("missing material property table")?;
                total += map.len();
                if total > MAX_FIELDS {
                    return Err("too many material fields".into());
                }
                item[key] = Value::Array(
                    map.iter()
                        .map(|(property, value)| json!({"property":property,(field):value}))
                        .collect(),
                );
            }
            let textures = array(&meta["textures"])?;
            total += textures.len();
            if total > MAX_FIELDS {
                return Err("too many material fields".into());
            }
            let mut entries = Vec::new();
            for (index, tex) in textures.iter().enumerate() {
                let target = graph.resolve(
                    id,
                    &format!("textures[{index}].texture"),
                    &tex["texture"],
                    &[28, 89],
                )?;
                count += usize::from(target != "unbound");
                entries.push(json!({"property":text(&tex["property"])?,"texture_id":target}));
            }
            graph.check_count(id, count)?;
            item["textures"] = Value::Array(entries);
        }
        slots.push(item);
    }
    graph.check_count(renderer_id, bound_count)?;
    let side = json!({"game":game,"build":build,"renderer_id":renderer_id,"slots":slots});
    let validated: Side = serde_json::from_value(side.clone())
        .map_err(|e| format!("invalid material metadata: {e}"))?;
    fields(&validated)?;
    Ok(side)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Value {
        let side = json!({
            "game":"wz2", "build":"b".repeat(64), "renderer_id":"a".repeat(64),
            "slots":[{"slot":0, "material_id":"c".repeat(64)}]
        });
        json!({"schema":"gdatb.materials.v1","provenance":"fixture",
            "session":"demo","frame":9,"authored":side,"observed":side})
    }

    fn run(s: &Value) -> Result<Value, String> {
        compare_json(&serde_json::to_vec(s).unwrap())
    }

    #[test]
    fn equivalent_ids_do_not_claim_render_or_runtime_verification() {
        let mut s = sample();
        let out = run(&s).unwrap();
        assert_eq!(out["status"], "UNCHANGED");
        assert_eq!(out["scope"], "REPORTED_FIELDS_ONLY");
        assert_eq!(out["verified_runtime"], false);
        assert_eq!(out["session"], "demo");
        assert_eq!(out["frame"], 9);
        s["provenance"] = json!("provider_report");
        s["observed"]["slots"][0]["material_id"] = json!("d".repeat(64));
        let changed = run(&s).unwrap();
        assert_eq!(changed["status"], "CHANGED");
        assert_eq!(changed["provenance"], "provider_report");
        assert_eq!(changed["verified_runtime"], false);
        assert_eq!(changed["comparisons"][0]["field"], "material_id");
        assert_eq!(changed["comparisons"][0]["observed"], "d".repeat(64));
    }

    #[test]
    fn same_material_can_override_black_color_or_empty_texture() {
        let mut s = sample();
        let before = &mut s["authored"]["slots"][0];
        before["textures"] = json!([{"property":"_MainTex","texture_id":"unbound"}]);
        before["colors"] = json!([{"property":"_Color","rgba":[1,1,1,1]}]);
        let after = &mut s["observed"]["slots"][0];
        after["textures"] = json!([{"property":"_MainTex","texture_id":"e".repeat(64)}]);
        after["colors"] = json!([{"property":"_Color","rgba":[0,0,0,1]}]);
        let output = run(&s).unwrap();
        assert_eq!(output["changed"], 2);
        assert_eq!(output["unknown"], 0);
        let rows = output["comparisons"].as_array().unwrap();
        assert!(rows
            .iter()
            .any(|r| r["property"] == "_Color" && r["status"] == "CHANGED"));
        assert!(rows
            .iter()
            .any(|r| r["property"] == "_MainTex" && r["status"] == "CHANGED"));
    }

    #[test]
    fn omitted_slot_or_property_is_not_removal_or_a_match() {
        let mut s = sample();
        s["observed"]["slots"] = json!([]);
        assert_eq!(run(&s).unwrap()["status"], "UNKNOWN");
        s["authored"]["slots"] = json!([]);
        assert_eq!(run(&s).unwrap()["status"], "UNKNOWN");
        let mut s = sample();
        s["authored"]["slots"][0]["floats"] = json!([{"property":"Metallic","value":0.5}]);
        let out = run(&s).unwrap();
        assert_eq!(out["status"], "UNKNOWN");
        assert_eq!(out["unknown"], 1);
        s["observed"]["slots"][0]["material_id"] = json!("d".repeat(64));
        let out = run(&s).unwrap();
        assert_eq!(out["status"], "CHANGED");
        assert_eq!(out["unknown"], 1);
    }

    #[test]
    fn unknown_ids_or_unavailable_values_are_not_evidence() {
        let mut s = sample();
        s["authored"]["slots"][0]["material_id"] = Value::Null;
        assert_eq!(run(&s).unwrap()["status"], "UNKNOWN");
        let mut s = sample();
        for side in ["authored", "observed"] {
            s[side]["slots"][0]["textures"] = json!([{"property":"_MainTex","texture_id":null}]);
        }
        assert_eq!(run(&s).unwrap()["status"], "UNKNOWN");
    }

    #[test]
    fn slot_order_is_by_explicit_index_not_array_position() {
        let mut s = sample();
        for side in ["authored", "observed"] {
            s[side]["slots"].as_array_mut().unwrap().push(json!({
                "slot":1,"material_id":"d".repeat(64),
                "shader_id":"e".repeat(64),"floats":[{"property":"_Scale","value":0.125}]
            }));
        }
        let expected = run(&s).unwrap();
        s["observed"]["slots"].as_array_mut().unwrap().reverse();
        assert_eq!(run(&s).unwrap(), expected);
        s["observed"]["slots"][0]["slot"] = json!(0);
        assert!(run(&s).is_err());
    }

    #[test]
    fn reject_ambiguous_or_cross_build_inputs() {
        for key in ["renderer_id", "build", "game"] {
            let mut s = sample();
            s["observed"][key] = json!("f".repeat(64));
            assert!(run(&s).is_err());
        }
        for id in ["", "name", "../path", "UNBOUND"] {
            let mut s = sample();
            s["observed"]["slots"][0]["material_id"] = json!(id);
            assert!(run(&s).is_err());
        }
        let mut s = sample();
        s["observed"]["slots"][0]["colors"] = json!([
            {"property":"_Color","rgba":[1,1,1,1]},
            {"property":"_Color","rgba":[0,0,0,1]}]);
        assert!(run(&s).is_err());
        let mut s = sample();
        s["observed"]["slots"][0]["floats"] = json!([{"property":"_Gain","value":1e99}]);
        assert!(run(&s).is_err());
        assert!(compare_json(&vec![b' '; 1_048_577]).is_err());
        let mut s = sample();
        s["provenance"] = json!("trusted_game");
        assert!(run(&s).is_err());
        let s = sample()
            .to_string()
            .replace("\"frame\":9", "\"frame\":1,\"frame\":9");
        assert!(compare_json(s.as_bytes()).is_err());
    }

    fn selection() -> Value {
        let (o, r, m, t) = (
            "1".repeat(64),
            "a".repeat(64),
            "c".repeat(64),
            "d".repeat(64),
        );
        json!({
            "evidence":"SERIALIZED_REFERENCES", "truncated":false, "unresolved":[],
            "root":{"id":o,"type":"instance"},
            "objects":[
                {"id":o,"class_id":1,"path_id":"1","source_sha256":"2".repeat(64),"member":"scene"},
                {"id":r,"class_id":137,"path_id":"2","source_sha256":"2".repeat(64),"member":"scene",
                   "metadata":{"materials":[{"file_id":0,"path_id":"-7"},{"file_id":0,"path_id":"0"}]}},
                {"id":m,"class_id":21,"path_id":"-7","source_sha256":"2".repeat(64),"member":"scene",
                   "metadata":{"colors":{"_Color":[0,0,0,1]},"floats":{"_Scale":2.0},
                        "shader":{"file_id":0,"path_id":"0"},
                        "textures":[{"property":"_MainTex","texture":{"file_id":1,"path_id":"9223372036854775807"}}]}},
                {"id":t,"class_id":28,"path_id":"9223372036854775807","source_sha256":"3".repeat(64),"member":"other"}
            ],
            "links":[{"from":o,"to":r,"relation":"m_Component"},
                    {"from":r,"to":m,"relation":"materials[0]"},
                    {"from":m,"to":t,"relation":"textures[0].texture"}]
        })
    }

    fn from_selection(s: &Value) -> Result<Value, String> {
        authored_slots(s, "wz2", &"b".repeat(64), &"a".repeat(64))
    }

    #[test]
    fn selection_preserves_slot_indices_signed_paths_and_explicit_unbound() {
        let mut input = sample();
        let side = from_selection(&selection()).unwrap();
        assert_eq!(side["slots"][0]["material_id"], "c".repeat(64));
        assert_eq!(
            side["slots"][0]["textures"][0]["texture_id"],
            "d".repeat(64)
        );
        assert_eq!(side["slots"][0]["colors"][0]["rgba"], json!([0, 0, 0, 1]));
        assert_eq!(side["slots"][1]["material_id"], "unbound");
        input["authored"] = side.clone();
        input["observed"] = side;
        assert_eq!(run(&input).unwrap()["status"], "UNCHANGED");
        input["observed"]["slots"][0]["colors"][0]["rgba"] = json!([1, 1, 1, 1]);
        assert_eq!(run(&input).unwrap()["changed"], 1);
    }

    #[test]
    fn reject_truncated_wrong_or_ambiguous_selection_links() {
        for (p, bad) in [
            ("/truncated", json!(true)),
            ("/unresolved", json!([{"reason":"missing mesh"}])),
            ("/objects/1/class_id", json!(1)),
            ("/objects/2/class_id", json!(28)),
            ("/objects/2/member", json!("other")),
            ("/objects/3/path_id", json!("9223372036854775806")),
            ("/links/1/relation", json!("materials[1]")),
        ] {
            let mut v = selection();
            *v.pointer_mut(p).unwrap() = bad;
            assert!(from_selection(&v).is_err(), "{p}");
        }
        let mut v = selection();
        let duplicate = v["links"][1].clone();
        v["links"].as_array_mut().unwrap().push(duplicate);
        assert!(from_selection(&v).is_err());
    }
}
