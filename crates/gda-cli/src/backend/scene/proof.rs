//! Raw, typed source witnesses. A witness alone cannot grant READY.
use super::*;
use gda_core::valid_sha;
use std::io::{BufRead, Read};

fn owner_ids(mut input: impl BufRead) -> Result<Vec<String>> {
    let mut ids = Vec::new();
    let mut seen = HashSet::new();
    loop {
        let mut line = Vec::new();
        let n = Read::take(&mut input, 66).read_until(b'\n', &mut line)?;
        if n == 0 {
            break;
        }
        ensure!(
            n == 65 && line.pop() == Some(b'\n'),
            "expected one exact owner ID per line"
        );
        let id = String::from_utf8(line)?;
        ensure!(
            valid_sha(&id) && seen.insert(id.clone()) && seen.len() <= 120_000,
            "invalid, repeated or excessive owner requests"
        );
        ids.push(id);
    }
    ensure!(!ids.is_empty(), "empty owner list");
    Ok(ids)
}

// pptr::references intentionally omits null links; absence evidence must not.
pub(super) fn component_refs(data: &[u8]) -> Result<Vec<Ptr>> {
    let n = usize::try_from(i32_at(data, 0)?)?;
    ensure!(
        n <= data.len().saturating_sub(4) / 12 && n <= 65536,
        "component count"
    );
    (0..n).map(|i| raw_ptr(data, 4 + i * 12)).collect()
}

fn component(f: &Member, p: Ptr) -> Result<Value> {
    let mut row = json!({"file_id":p.0,"path_id":p.1.to_string(),"class_id":-1,"owner_path_id":null,"sha256":null});
    if p.0 != 0 || p.1 == 0 {
        return Ok(row);
    }
    if let Some(obj) = f.object(p.1) {
        let data = raw::slice(&f.data, obj.offset, obj.size)?;
        row["class_id"] = json!(obj.class_id);
        row["sha256"] = json!(sha256_bytes(data));
        // Assign ownership only where the class layout is fully understood.
        let parent = match obj.class_id {
            4 => Some(ptr(&transform::parse(data)?["game_object"])?),
            23 | 137 => Some(ptr(&renderer::parse(obj.class_id, data)?["game_object"])?),
            33 if data.len() == 24 => Some(raw_ptr(data, 0)?),
            _ => None,
        };
        if let Some((0, id)) = parent {
            row["owner_path_id"] = json!(id.to_string());
        }
    }
    Ok(row)
}

fn facts(lib: &Library, f: &Member, tid: i64) -> Result<(Node, Value)> {
    let t = node(lib, f, tid)?;
    let original = body(f, t.owner, 1)?;
    let components = component_refs(original)?
        .into_iter()
        .map(|c| component(f, c))
        .collect::<Result<Vec<_>>>()?;
    let mut children = t.children.iter().map(i64::to_string).collect::<Vec<_>>();
    children.sort();
    let mut row = t.data.clone();
    row["children"] = json!(children);
    row["component_count"] = json!(components.len());
    row["components"] = json!(components);
    row["owner_sha256"] = json!(sha256_bytes(original));
    row["transform_sha256"] = json!(sha256_bytes(body(f, tid, 4)?));
    Ok((t, row))
}

fn family(lib: &Library, f: &Member, tid: i64) -> Result<(Value, Vec<Value>, Vec<Value>)> {
    let (root, row) = facts(lib, f, tid)?;
    let mut seen = HashSet::from([tid]);
    let mut ancestors = Vec::new();
    let (mut current, mut child) = (root.parent, tid);
    while current != 0 {
        ensure!(
            seen.insert(current) && seen.len() <= MAX_DEPTH,
            "invalid parent chain"
        );
        let (parent, item) = facts(lib, f, current)?;
        ensure!(parent.children.contains(&child), "non-reciprocal parent");
        ancestors.push(item);
        child = current;
        current = parent.parent;
    }
    let mut descendants = Vec::new();
    let mut stack = root
        .children
        .into_iter()
        .map(|c| (c, tid, 1usize))
        .collect::<Vec<_>>();
    while let Some((next, parent, depth)) = stack.pop() {
        ensure!(
            seen.insert(next) && depth < MAX_DEPTH && seen.len() <= 65536,
            "repeated or excessive descendants"
        );
        if !f.object(next).is_some_and(|o| o.class_id == 4) {
            descendants.push(json!({"path_id":next.to_string(),"unread":true,"parent_path_id":parent.to_string()}));
            continue;
        }
        let (t, item) = facts(lib, f, next)?;
        ensure!(t.parent == parent, "non-reciprocal child");
        descendants.push(item);
        stack.extend(t.children.into_iter().map(|p| (p, next, depth + 1)));
    }
    descendants.sort_by(|a, b| a["path_id"].as_str().cmp(&b["path_id"].as_str()));
    Ok((row, ancestors, descendants))
}

fn mesh_facts(lib: &Library, m: &Asset) -> Result<Value> {
    let raw = lib.raw(m)?;
    let prefix = gda_unity::mesh::parse(raw)?;
    let tail = gda_unity::mesh_tail::parse(raw, prefix.tail_offset)?;
    let counts = gda_unity::mesh::deformation_counts(raw)?;
    Ok(
        json!({"mesh_sha256":m.sha256,"skin":counts.skin,"morph":counts.morph,
              "packed":tail.packed_counts,"compression":prefix.compression,
              "vertices":prefix.vertex_count,"submeshes":prefix.submeshes.len()}),
    )
}

pub(super) fn witness(
    lib: &Library,
    owner: &Asset,
    lod: &HashMap<Object, Vec<Value>>,
) -> Result<Value> {
    let idx = owner.member;
    let f = &lib.files[idx];
    let oid = owner.key.id();
    let refs = component_refs(body(f, oid, 1)?)?;
    let one = |cls: i32| -> Result<i64> {
        let ids: Vec<_> = refs
            .iter()
            .filter(|p| p.0 == 0 && f.object(p.1).is_some_and(|o| o.class_id == cls))
            .collect();
        ensure!(ids.len() == 1, "expected unambiguous class {cls}");
        Ok(ids[0].1)
    };
    let (root, ancestors, children) = family(lib, f, one(4)?)?;
    ensure!(root["owner_id"] == owner.id, "wrong hierarchy owner");
    let rid = one(23)?;
    let raw = body(f, rid, 23)?;
    let r = renderer::parse(23, raw)?;
    ensure!(ptr(&r["game_object"])? == (0, oid), "wrong renderer owner");
    let mesh = binding(lib, idx, filter_mesh(f, &[one(33)?], oid)?, 43).context("missing mesh")?;
    let mut materials = Vec::new();
    for m in r["materials"].as_array().context("material array")? {
        let a = binding(lib, idx, ptr(m)?, 21).context("missing material")?;
        materials.push(a.id.clone());
    }
    let mut extra = Vec::new();
    for k in [
        "probe_anchor",
        "light_probe_volume_override",
        "additional_vertex_streams",
        "static_batch_root",
    ] {
        let p = ptr(&r[k])?;
        if p != (0, 0) {
            extra.push(json!({"role":k,"file_id":p.0,"path_id":p.1.to_string()}));
        }
    }
    for (key, expected) in [
        ("lightmap_indexes", json!([65535, 65535])),
        ("static_batch_fields", json!([0, 0])),
    ] {
        if r[key] != expected {
            extra.push(json!({"role":key,"value":r[key]}));
        }
    }
    let membership = lod.get(&(idx, rid)).map(Vec::as_slice).unwrap_or_default();
    Ok(json!({
      "schema":"gdatb.static_hierarchy.v2","game_id":GAME,"build_id":lib.build,"source_scope":owner.category,
      "member":f.identity.container,"source_sha256":f.sha,"verified_sources":lib.sources,
      "owner_id":owner.id,"renderer_id":stable(lib,f,rid)?,"renderer_path_id":rid.to_string(),"renderer_sha256":sha256_bytes(raw),
      "mesh_id":mesh.id,"material_ids":materials,"mesh_channels":mesh_facts(lib,mesh)?,
      "renderer_dependencies":extra,"enabled":r["flags"][0]==1,"lod":membership,
      "root":root,"ancestors":ancestors,"children":children,"runtime_verified":false
    }))
}

pub(super) fn collect_lod(
    lod: &mut HashMap<Object, Vec<Value>>,
    index: usize,
    f: &Member,
) -> Result<()> {
    for o in f.table.iter().filter(|o| o.class_id == 205) {
        let (enabled, refs) = parse_lod(raw::slice(&f.data, o.offset, o.size)?)?;
        for (rid, level) in refs {
            lod.entry((index, rid)).or_default().push(
                json!({"group_path_id":o.path_id.to_string(),"level":level,"enabled":enabled}),
            );
        }
    }
    Ok(())
}

pub(crate) fn static_proof(source: &Path) -> Result<()> {
    let ids = owner_ids(io::stdin().lock())?;
    let lib = Library::open(source)?;
    let mut lod = HashMap::new();
    for (index, f) in lib
        .files
        .iter()
        .enumerate()
        .filter(|(_, f)| is_scene(&f.identity.container))
    {
        collect_lod(&mut lod, index, f)?;
    }
    let mut out = io::BufWriter::new(io::stdout().lock());
    for key in ids {
        let owner = lib.instances.get(&key).context("not a scene owner")?;
        let row = witness(&lib, owner, &lod).with_context(|| format!("static hierarchy {key}"))?;
        write_row(&mut out, &row)?;
    }
    out.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn owner_requests_are_bounded_terminated_unique_and_canonical() {
        let id = "a".repeat(64);
        let line = format!("{id}\n");
        for bad in [
            String::new(),
            id.clone(),
            line.to_uppercase(),
            line.repeat(2),
            format!("b{line}"),
        ] {
            assert!(owner_ids(bad.as_bytes()).is_err(), "{bad}");
        }
        assert_eq!(owner_ids(line.as_bytes()).unwrap(), [id]);
    }

    #[test]
    fn component_array_preserves_null_entries() {
        let mut b = 2i32.to_le_bytes().to_vec();
        b.extend([0; 12]);
        b.extend(0i32.to_le_bytes());
        b.extend((-12345i64).to_le_bytes());
        assert_eq!(component_refs(&b).unwrap(), [(0, 0), (0, -12345)]);
        b.pop();
        assert!(component_refs(&b).is_err());
    }
}
