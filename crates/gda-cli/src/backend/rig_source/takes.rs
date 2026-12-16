//! Editable local takes for a typed Animator, never a guessed target or transition.
use super::*;

impl Source<'_> {
    pub(super) fn extend_takes(&self, row: &mut Value) -> Result<()> {
        let file = self.file(
            row["animator"]["member"]
                .as_str()
                .context("animator member")?,
        )?;
        let actor = (
            file,
            row["animator"]["path_id"]
                .as_str()
                .context("animator ID")?
                .parse()?,
        );
        let a = animator::parse(95, self.raw(actor, 95)?)?;
        let (table, _) = self.controller_clips(actor, &a)?;
        let mut additional = vec![];
        let mut held = vec![];
        let mut seen = HashSet::new();
        let nodes = array(&row["nodes"])?;
        let find_node = |id: &Value| -> Result<&Value> {
            nodes
                .iter()
                .find(|n| &n["id"] == id)
                .context("missing transform")
        };
        let node_key = |node: &Value| -> Result<Object> {
            let obj = (file, node["path_id"].as_str().context("node ID")?.parse()?);
            ensure!(self.id(obj)? == node["id"], "transform scope");
            Ok(obj)
        };
        let placement = self.reference(node_key(&nodes[0])?)?;
        let carrier = node_key(find_node(&row["transform_id"])?)?;
        let owner = self.ptr(
            carrier,
            &transform::parse(self.raw(carrier, 4)?)?["game_object"],
            &[1],
        )?;
        ensure!(self.id(owner)? == row["owner_id"], "renderer owner");
        let base = find_node(&row["animator_transform_id"])?;
        let prefix = format!("{}/", base["path"].as_str().context("animator path")?);
        let mut paths = vec![];
        for node in nodes {
            if let Some(path) = node["path"].as_str().and_then(|s| s.strip_prefix(&prefix)) {
                paths.push((
                    crc32(path),
                    node["id"].as_str().context("node ID")?.to_owned(),
                ));
            }
        }
        for &target in &table {
            if !seen.insert(target) || self.id(target)? == row["clip"]["source"]["id"] {
                continue;
            }
            let slots = table
                .iter()
                .enumerate()
                .filter_map(|(index, k)| (*k == target).then_some(index))
                .collect::<Vec<_>>();
            let raw = self.raw(target, 74)?;
            let take = (|| -> Result<Value> {
                let mut c = clip::Clip::read(raw)?.extra(&paths)?;
                ensure!(
                    c["sample_rate"] == row["clip"]["sample_rate"],
                    "different_source_fps"
                );
                let bindings = array(&c["bindings"])?;
                for joint in array(&row["joint_ids"])? {
                    ensure!(
                        bindings.iter().any(|b| &b["node"] == joint),
                        "joint_missing_local_binding"
                    );
                }
                c["source"] = self.reference(target)?;
                c["controller_positions"] = json!(slots);
                Ok(c)
            })();
            match take {
                Ok(v) => additional.push(v),
                Err(e) => held.push(
                    json!({"clip_id":self.id(target)?,"positions":slots,"reason":e.to_string()}),
                ),
            }
        }
        row["placement_root"] = placement;
        row["renderer_owner"] = self.reference(owner)?;
        row["additional_clips"] = Value::Array(additional);
        row["held_clips"] = Value::Array(held);
        Ok(())
    }

    // The first qualifying controller position selects the initially active
    // take, never the only take. Additional actors require full visual scope.
    pub(super) fn additional_actors(&self, only: Option<&str>) -> Result<Vec<Value>> {
        let ledger = self.discovery()?;
        let read = |v: &Value| -> Result<String> {
            Ok(v.as_str().context("required source ID")?.to_owned())
        };
        let mut requests = BTreeMap::<String, (u64, String)>::new();
        for row in array(&ledger["candidates"])? {
            if row["reason"] != "surface_and_blender_proof_required" {
                continue;
            }
            let aid = read(&row["animator_id"])?;
            if only.is_some_and(|id| id != aid) {
                continue;
            }
            let cid = read(&row["clip_id"])?;
            let first = row["positions"][0]
                .as_u64()
                .context("missing controller position")?;
            if requests
                .get(&aid)
                .is_none_or(|(previous, _)| first < *previous)
            {
                requests.insert(aid, (first, cid));
            }
        }
        ensure!(requests.len() <= 12, "bounded actor packet exceeded");
        let mut animators = BTreeMap::new();
        for (file, index) in self.0.files.iter().enumerate() {
            for obj in index.table.iter().filter(|o| o.class_id == 95) {
                let key = (file, obj.path_id);
                ensure!(
                    animators.insert(self.id(key)?, key).is_none(),
                    "ambiguous animator key"
                );
            }
        }
        let mut rows = vec![];
        let mut seen = HashSet::new();
        for (aid, (_, cid)) in requests {
            let actor = animators
                .remove(&aid)
                .context("absent or repeated animator ID")?;
            let a = animator::parse(95, self.raw(actor, 95)?)?;
            let owner = self.ptr(actor, &a["game_object"], &[1])?;
            let tree = self.animator_tree(actor, &a)?;
            let visual = self.visual_scope(actor, &tree)?;
            let rid = (
                actor.0,
                visual["renderer_path_id"]
                    .as_str()
                    .context("skin slot")?
                    .parse()?,
            );
            ensure!(
                seen.insert(rid)
                    && !PROFILES
                        .iter()
                        .any(|p| p.member == self.0.files[rid.0].identity.container
                            && p.renderer == rid.1),
                "duplicate skin"
            );
            let raw = self.raw(rid, 137)?;
            let skin = renderer::parse(137, raw)?;
            let mesh = self.ptr(rid, &skin["mesh"], &[43])?;
            let mut target = None;
            for clip in self.controller_clips(actor, &a)?.0 {
                if self.id(clip)? == cid {
                    ensure!(target.is_none_or(|v| v == clip), "ambiguous clip ID");
                    target = Some(clip);
                }
            }
            let parts = array(&visual["rigid_paths"])?
                .iter()
                .map(|v| Ok(v.as_str().context("rigid reference")?.parse()?))
                .collect::<Result<Vec<i64>>>()?;
            let id = self.id(rid)?;
            let name = format!("actor-{}", &id[..24]);
            let profile = Profile {
                name: &name,
                member: &self.0.files[actor.0].identity.container,
                root: owner.1,
                renderer: rid.1,
                animator: actor.1,
                mesh: mesh.1,
                raw_renderer: &sha256_bytes(raw),
            };
            let mut row = self.rig_for(
                &profile,
                true,
                Some((target.context("clip not in effective controller")?, &parts)),
            )?;
            self.extend_takes(&mut row)?;
            rows.push(row);
        }
        Ok(rows)
    }
}
