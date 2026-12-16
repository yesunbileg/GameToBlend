//! Exhaustive typed controller and Animator census. Names are never join keys.
use super::*;

type Layout = Vec<(u32, u32)>;
type Rows = Vec<(Object, Value)>;

fn positions(table: &[Object]) -> BTreeMap<Object, Vec<usize>> {
    let mut result = BTreeMap::<Object, Vec<usize>>::new();
    for (i, &key) in table.iter().enumerate() {
        result.entry(key).or_default().push(i);
    }
    result
}

fn bind_paths(layout: &Layout, tree: &Rows) -> Result<HashSet<String>> {
    let root = tree.first().context("missing_root")?;
    let prefix = format!("{}/", root.1["path"].as_str().context("missing_root_path")?);
    let paths = tree
        .iter()
        .skip(1)
        .map(|(_, node)| {
            let relative = node["path"]
                .as_str()
                .and_then(|p| p.strip_prefix(&prefix))
                .context("path_outside_animator")?;
            Ok((
                crc32(relative),
                node["id"].as_str().context("missing_node_id")?.to_owned(),
            ))
        })
        .collect::<Result<Vec<_>>>()?;
    layout
        .iter()
        .map(|(path, _)| Ok(unique_target(&paths, *path)?.to_owned()))
        .collect()
}

// An edit bone's rest basis has direction and roll but not authored scale
// or shear. The decoder separately rejects reflections. Ignore markers
// with no positive influence but retain their source binds in the ledger.
fn rigid_deform_binds(binds: &[[[f32; 4]; 4]], vertices: &[skin::SkinVertex]) -> Result<()> {
    let mut used = vec![false; binds.len()];
    for v in vertices {
        for (&w, index) in v.weights.iter().zip(v.joint_indices) {
            if w > 0. {
                *used
                    .get_mut(index as usize)
                    .context("invalid_joint_ordinal")? = true;
            }
        }
    }
    for (bind, active) in binds.iter().zip(used) {
        if !active {
            continue;
        }
        for i in 0..3 {
            for j in i..3 {
                let dot: f64 = bind[..3]
                    .iter()
                    .map(|r| f64::from(r[i]) * f64::from(r[j]))
                    .sum();
                let want = if i == j { 1. } else { 0. };
                ensure!((dot - want).abs() < 1e-5, "nonrigid_positive_weight_bind");
            }
        }
    }
    Ok(())
}

impl Source<'_> {
    pub(super) fn visual_scope(&self, anim: Object, tree: &Rows) -> Result<Value> {
        let root = tree[0].0;
        let ancestors = self
            .0
            .ancestors(root.0, &transform::parse(self.raw(root, 4)?)?)?;
        ensure!(
            ancestors["active_in_hierarchy"] == true,
            "inactive_animator_ancestry"
        );
        let mut skins = vec![];
        let mut parts = vec![];
        for (node, meta) in tree {
            if meta["active"] != true {
                continue;
            }
            let t = transform::parse(self.raw(*node, 4)?)?;
            let owner = self.ptr(*node, &t["game_object"], &[1])?;
            for k in self.components(owner)? {
                let class = self.row(k)?.class_id;
                ensure!(class != 95 || k == anim, "nested_animator");
                if class != 23 && class != 137 {
                    continue;
                }
                let r = renderer::parse(class, self.raw(k, class)?)?;
                ensure!(
                    self.ptr(k, &r["game_object"], &[1])? == owner,
                    "orphan_renderer"
                );
                if r["flags"][0] != 1 {
                    continue;
                }
                if class == 137 {
                    skins.push((k, r));
                } else {
                    parts.push((k, r));
                }
            }
        }
        ensure!(skins.len() == 1, "missing_or_multiple_visible_skins");
        let mut kinds = vec![];
        for (key, part) in skins.iter().chain(parts.iter()) {
            let slots = array(&part["materials"])?;
            ensure!(slots.len() == 1, "unreviewed_material_slots");
            let material = self.ptr(*key, &slots[0], &[21])?;
            let bytes = self.raw(material, 21)?;
            let parsed = gda_graph::material::parse(bytes)?;
            let shader = self.ptr(material, &parsed["shader"], &[48])?;
            let (kind, _) =
                surface::rule(&sha256_bytes(bytes), &sha256_bytes(self.raw(shader, 48)?))?;
            if kind == "awake" {
                let owner = self.ptr(
                    root,
                    &transform::parse(self.raw(root, 4)?)?["game_object"],
                    &[1],
                )?;
                self.palette(owner)?;
            }
            kinds.push(kind);
        }
        let rid = skins[0].0;
        let mesh = self.ptr(rid, &skins[0].1["mesh"], &[43])?;
        let data = skin::decode_inline(self.raw(mesh, 43)?, "2019.4.26f1")?;
        rigid_deform_binds(&data.inverse_binds, &data.vertices)?;
        Ok(
            json!({"renderer_id":self.id(rid)?,"renderer_path_id":rid.1.to_string(),
            "rigid_paths":parts.iter().map(|(k,_)|k.1.to_string()).collect::<Vec<_>>(),
            "material_recipes":kinds,"reason":"direct_visible_surface_match"}),
        )
    }

    fn inspect_skin(
        &self,
        rid: Object,
        owner: Object,
        nodes: &[Object],
        bound: &HashSet<String>,
    ) -> Result<Value> {
        let r = renderer::parse(137, self.raw(rid, 137)?)?;
        ensure!(
            self.ptr(rid, &r["game_object"], &[1])? == owner && self.component(owner, 137)? == rid,
            "nonreciprocal_skin_owner"
        );
        ensure!(r["flags"][0] == 1, "disabled_renderer");
        let mesh = self.ptr(rid, &r["mesh"], &[43])?;
        let bytes = self.raw(mesh, 43)?;
        let skin = skin::decode_inline(bytes, "2019.4.26f1")?;
        let joints = array(&r["bones"])?
            .iter()
            .map(|p| self.ptr(rid, p, &[4]))
            .collect::<Result<Vec<_>>>()?;
        validate_joints(&joints, nodes, skin.inverse_binds.len())?;
        let root = self.ptr(rid, &r["root_bone"], &[4])?;
        ensure!(nodes.contains(&root), "root_bone_outside_animator");
        for joint in &joints {
            ensure!(
                bound.contains(&self.id(*joint)?),
                "joint_missing_local_binding"
            );
        }
        let shapes = binary::shapes(bytes, skin.vertices.len())?;
        let count = array(&shapes["channels"])?.len();
        let weights = array(&r["blendshape_weights"])?;
        ensure!(
            weights.is_empty() || weights.len() == count || count == 0,
            "mismatched_shape_defaults"
        );
        ensure!(
            weights.iter().all(|v| v.as_f64() == Some(0.)),
            "non_neutral_shape_defaults"
        );
        let slots = array(&r["materials"])?;
        ensure!(slots.len() == 1, "multiple_or_absent_material_slots");
        let mat = self.ptr(rid, &slots[0], &[21])?;
        Ok(
            json!({"renderer_id":self.id(rid)?,"mesh_id":self.id(mesh)?,"material_id":self.id(mat)?,
              "joints":joints.len(),"records":skin.vertices.len(),"morphs":count,
              "renderer_path_id":rid.1.to_string(),"mesh_path_id":mesh.1.to_string(),
              "inverse_binds_sha256":sha256_bytes(skin.inverse_bind_bytes),
              "vertex_records_sha256":sha256_bytes(skin.weight_stream_bytes)}),
        )
    }
    fn skins(&self, tree: &Rows, bound: &HashSet<String>) -> Result<Vec<Value>> {
        let mut seen = HashSet::new();
        let mut skins = vec![];
        let nodes = tree.iter().map(|r| r.0).collect::<Vec<_>>();
        for (node, meta) in tree {
            let t = transform::parse(self.raw(*node, 4)?)?;
            let owner = self.ptr(*node, &t["game_object"], &[1])?;
            for rid in self.components(owner)? {
                if self.row(rid)?.class_id != 137 {
                    continue;
                }
                ensure!(seen.insert(rid), "repeated_skin_renderer");
                let result = if meta["active"] == true {
                    self.inspect_skin(rid, owner, &nodes, bound)
                } else {
                    Err(anyhow::anyhow!("inactive_renderer_owner"))
                };
                match result {
                    Ok(mut value) => {
                        value["reason"] = json!("typed_skin_local_binding_only");
                        skins.push(value);
                    }
                    Err(error) => {
                        skins.push(json!({"renderer_id":self.id(rid)?,"reason":error.to_string()}))
                    }
                }
            }
        }
        Ok(skins)
    }
    pub(super) fn animator_tree(&self, k: Object, a: &Value) -> Result<Rows> {
        let owner = self.ptr(k, &a["game_object"], &[1])?;
        ensure!(self.component(owner, 95)? == k, "animator_owner_mismatch");
        ensure!(
            a["has_transform_hierarchy"] == true,
            "no_transform_hierarchy"
        );
        self.hierarchy(self.component(owner, 4)?)
    }
    pub(super) fn discovery(&self) -> Result<Value> {
        let mut census = self.census()?;
        census["schema"] = json!("gdatb.rig-census.v2");
        let mut reviewed = BTreeMap::new();
        for p in &PROFILES {
            let rig = self.rig(p, false)?;
            let attr =
                |v: &Value| -> Result<String> { Ok(v.as_str().context("source ID")?.to_owned()) };
            reviewed.insert(
                (
                    attr(&rig["animator"]["id"])?,
                    attr(&rig["clip"]["source"]["id"])?,
                    attr(&rig["renderer_id"])?,
                ),
                p.name,
            );
        }
        // Legacy actors have exact, previously reviewed LOD and attachment
        // scopes. The same link is valid only for the exact owner and skin.
        let mut scopes = BTreeMap::new();
        for ((aid, _, skin), name) in &reviewed {
            ensure!(
                scopes.insert((aid.clone(), skin.clone()), *name).is_none(),
                "duplicate reviewed skin"
            );
        }
        let mut layouts = BTreeMap::new();
        let mut support = BTreeMap::new();
        let mut tables = BTreeMap::new();
        let mut controllers = vec![];
        for a in self.0.assets.values() {
            let k = (a.member, a.key.id());
            if a.category == "action" {
                match clip::Clip::read(self.0.raw(a)?).and_then(|c| c.local_layout()) {
                    Ok(layout) => {
                        layouts.insert(k, layout);
                        support.insert(a.id.clone(), "local_layout".to_string());
                    }
                    Err(e) => {
                        support.insert(a.id.clone(), e.to_string());
                    }
                }
            } else if a.category == "controller" {
                let mut entry = self.reference(k)?;
                entry["ready"] = json!(false);
                match self.controller_table(k) {
                    Ok((clips, info)) => {
                        entry["reason"] = json!(if clips.is_empty() {
                            "empty_controller"
                        } else {
                            "typed_table_only"
                        });
                        entry["base_id"] = info["source"]["id"].clone();
                        entry["clip_ids"] = json!(clips
                            .iter()
                            .map(|&k| self.id(k))
                            .collect::<Result<Vec<_>>>()?);
                        if !info["override"].is_null() {
                            entry["original_ids"] = info["originals"].clone();
                        }
                        tables.insert(k, clips);
                    }
                    Err(e) => entry["reason"] = json!(e.to_string()),
                }
                controllers.push(entry);
            }
        }
        ensure!(
            controllers.len() == 609 && support.len() == 2538,
            "source table drift"
        );
        let mut animators = vec![];
        let mut candidates = vec![];
        let mut occurrences = BTreeMap::<String, usize>::new();
        let mut linked = BTreeMap::<String, usize>::new();
        for (idx, file) in self.0.files.iter().enumerate() {
            for obj in file.table.iter().filter(|o| o.class_id == 95) {
                let k = (idx, obj.path_id);
                let a = animator::parse(95, self.raw(k, 95)?)?;
                let mut entry = self.reference(k)?;
                let aid = self.id(k)?;
                let avatar = if a["avatar"]["path_id"] == 0 {
                    None
                } else {
                    Some(self.ptr(k, &a["avatar"], &[90])?)
                };
                entry["avatar_id"] = json!(avatar.map(|v| self.id(v)).transpose()?);
                entry["enabled"] = json!(a["enabled"] == 1);
                entry["apply_root_motion"] = a["apply_root_motion"].clone();
                let owner = self.ptr(k, &a["game_object"], &[1])?;
                entry["owner_id"] = json!(self.id(owner)?);
                if a["controller"]["path_id"] == 0 {
                    entry["reason"] = json!("no_controller");
                    animators.push(entry);
                    continue;
                }
                let controller = self.ptr(k, &a["controller"], &[91, 221])?;
                entry["controller_id"] = json!(self.id(controller)?);
                let Some(table) = tables.get(&controller) else {
                    entry["reason"] = json!("unverified_controller_table");
                    animators.push(entry);
                    continue;
                };
                let mut selected = vec![];
                for (key, slots) in positions(table) {
                    *occurrences.entry(self.id(key)?).or_default() += slots.len();
                    if let Some(layout) = layouts.get(&key) {
                        selected.push((key, slots, layout));
                    }
                }
                if selected.is_empty() {
                    entry["reason"] = json!("no_local_clip");
                    animators.push(entry);
                    continue;
                }
                let tree = self.animator_tree(k, &a);
                if let Ok(tree) = &tree {
                    if avatar.is_some() {
                        entry["visual_scope"] = self
                            .visual_scope(k, tree)
                            .unwrap_or_else(|e| json!({"reason":e.to_string()}));
                    }
                }
                let mut bound_count = 0;
                for (key, slots, layout) in selected {
                    let cid = self.id(key)?;
                    let mut item = json!({"animator_id":aid,"avatar_id":entry["avatar_id"],"controller_id":entry["controller_id"],"clip_id":cid,"positions":slots,"bindings":layout.len()});
                    let proof = (|| -> Result<()> {
                        let rows = tree.as_ref().map_err(|err| anyhow::anyhow!("{err}"))?;
                        let bound = bind_paths(layout, rows)?;
                        bound_count += 1;
                        *linked.entry(cid.clone()).or_default() += 1;
                        item["root_id"] = rows[0].1["id"].clone();
                        item["target_count"] = json!(bound.len());
                        ensure!(avatar.is_some(), "local_transforms_without_avatar");
                        let skins = self.skins(rows, &bound)?;
                        for skin in &skins {
                            let renderer = skin["renderer_id"]
                                .as_str()
                                .context("renderer ID")?
                                .to_string();
                            if skin["joints"].is_number() {
                                if let Some(name) = scopes.get(&(aid.clone(), renderer.clone())) {
                                    item["reviewed_skin"] = json!(name);
                                }
                            }
                            if let Some(name) =
                                reviewed.remove(&(aid.clone(), cid.clone(), renderer))
                            {
                                ensure!(
                                    skin["joints"].is_number(),
                                    "reviewed skin changed: {skin}"
                                );
                                item["reviewed_profile"] = json!(name);
                                item["joints"] = skin["joints"].clone();
                            }
                        }
                        item["skins"] = Value::Array(skins);
                        ensure!(a["enabled"] == 1, "disabled_animator");
                        ensure!(
                            array(&item["skins"])?
                                .iter()
                                .any(|s| s["joints"].is_number()),
                            "no_verified_skin"
                        );
                        if item["reviewed_skin"].is_null() {
                            let scope = &entry["visual_scope"];
                            ensure!(
                                scope["reason"] == "direct_visible_surface_match",
                                "{}",
                                scope["reason"].as_str().context("missing visual gate")?
                            );
                            ensure!(
                                array(&item["skins"])?
                                    .iter()
                                    .any(|s| s["joints"].is_number()
                                        && s["renderer_id"] == scope["renderer_id"]),
                                "no_skin_for_visible_surface"
                            );
                        }
                        Ok(())
                    })();
                    item["reason"] = json!(match proof {
                        Ok(()) if item["reviewed_profile"].is_string() =>
                            "reviewed_local_profile".to_string(),
                        Ok(()) if item["reviewed_skin"].is_string() =>
                            "reviewed_skin_local_candidate".to_string(),
                        Ok(()) => "surface_and_blender_proof_required".to_string(),
                        Err(e) => e.to_string(),
                    });
                    candidates.push(item);
                }
                entry["matched_local_clips"] = json!(bound_count);
                entry["reason"] = json!(if bound_count == 0 {
                    "no_exact_hierarchy_binding"
                } else {
                    "local_binding_only"
                });
                animators.push(entry);
            }
        }
        ensure!(
            reviewed.is_empty(),
            "reviewed owner/clip evidence lost: {reviewed:?}"
        );
        for row in census["clips"].as_array_mut().context("clips")? {
            let id = row["id"].as_str().context("clip ID")?.to_owned();
            let candidate = support.remove(&id).context("unindexed clip")?;
            let count = occurrences.remove(&id).unwrap_or_default();
            let exact = linked.remove(&id).unwrap_or_default();
            row["typed_clip_occurrences"] = json!(count);
            row["matching_animators"] = json!(exact);
            row["local_layout"] = json!(candidate);
            if array(&row["reviewed_profiles"])?.is_empty() {
                row["reason"] = json!(if candidate != "local_layout" {
                    candidate.as_str()
                } else if count == 0 {
                    "no_effective_animator_link"
                } else if exact == 0 {
                    "no_matching_animator_hierarchy"
                } else {
                    "local_binding_needs_skin_surface_or_blender_proof"
                });
            }
        }
        ensure!(
            support.is_empty() && occurrences.is_empty() && linked.is_empty(),
            "unaccounted clip"
        );
        animators.sort_by(|a, b| a["id"].as_str().cmp(&b["id"].as_str()));
        candidates.sort_by(|a, b| {
            (a["animator_id"].as_str(), a["clip_id"].as_str())
                .cmp(&(b["animator_id"].as_str(), b["clip_id"].as_str()))
        });
        census["controllers"] = Value::Array(controllers);
        census["animators"] = Value::Array(animators);
        census["candidates"] = Value::Array(candidates);
        Ok(census)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn scaled_or_sheared_binds_only_allowed_for_zero_use_markers() {
        let id = [
            [1., 0., 0., 0.],
            [0., 1., 0., 0.],
            [0., 0., 1., 0.],
            [0., 0., 0., 1.],
        ];
        let vertex = skin::SkinVertex {
            weights: [1., 0., 0., 0.],
            joint_indices: [0, 1, 1, u32::MAX],
        };
        for column in [0, 1] {
            let mut bad = id;
            bad[0][column] = 0.01;
            let records = std::slice::from_ref(&vertex);
            assert!(rigid_deform_binds(&[id, bad], records).is_ok());
            assert!(rigid_deform_binds(&[bad, id], records).is_err());
        }
    }
    #[test]
    fn duplicates_are_positions_not_additional_assignments() {
        let table = [(1, 20), (2, 20), (1, 20), (1, 21)];
        let slots = positions(&table);
        assert_eq!(slots.len(), 3);
        assert_eq!(slots[&(1, 20)], [0, 2]);
        assert_eq!(slots[&(2, 20)], [1]);
    }
    #[test]
    fn binding_uses_unique_full_relative_path_not_display_name() {
        let row = |i: i64, p: &str| ((0, i), json!({"id":i.to_string(),"path":p}));
        let mut tree = vec![row(1, "root"), row(2, "root/a/L"), row(3, "root/b/L")];
        let layout = vec![(crc32("a/L"), 2)];
        assert_eq!(
            bind_paths(&layout, &tree).unwrap(),
            HashSet::from(["2".into()])
        );
        assert!(bind_paths(&vec![(crc32("L"), 2)], &tree).is_err());
        tree.push(row(4, "root/a/L"));
        assert!(bind_paths(&layout, &tree).is_err());
    }
}
