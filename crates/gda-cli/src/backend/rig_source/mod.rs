//! Version-pinned, offline player evidence. Not gameplay or READY certification.
#![forbid(unsafe_code)]
mod binary;
mod clip;
mod discovery;
mod prop;
mod surface;
mod takes;
#[cfg(test)]
mod tests;
use super::*;
use gda_graph::{animator, pptr, renderer, transform};
use gda_unity::skin;
use std::collections::HashSet;

const CITY: &str = "CAB-6c8ca290717211f4e29460929bba8cb9";
const BASE: &str = "CAB-402b8a2afe05cda8cb99607455efc87b";
const ENEMIES: &str = "CAB-6e775b8e51749402fec05c7c80d7493b";
// Review of this exact visible GasStation renderer proves one in-range
// single-frame Eye_Closed default. Other non-neutral profiles remain held.
const AUTHORED_MORPH_RENDERER: &str =
    "b672991733a1559d577d7fec4f6b2c49c68257dc09d8ef7955dc849f6c5a82e7";
const STRIDE: i64 = -6228981631371845295;

struct Profile<'a> {
    name: &'a str,
    member: &'a str,
    root: i64,
    renderer: i64,
    animator: i64,
    mesh: i64,
    raw_renderer: &'a str,
}
const PROFILES: [Profile<'static>; 4] = [
    Profile {
        name: "ruby-springfield",
        member: "BuildPlayer-Springfield",
        root: 2401,
        renderer: 21364,
        animator: 20905,
        mesh: 405341088720657556,
        raw_renderer: "e64a5bae03687a6311b63c7d3f50452ccbc0ecbd0e4866c7c2ff4f31bbe801dd",
    },
    Profile {
        name: "genericman-a",
        member: CITY,
        root: -750620414108137809,
        renderer: 6078151150677369583,
        animator: -6605347065447170739,
        mesh: 3547654836310425599,
        raw_renderer: "641b6eca77c4e32c9511cd300c7bbdef1613668f5121742f0dbccda02eeb03f3",
    },
    Profile {
        name: "rusty",
        member: CITY,
        root: 1947668777166322497,
        renderer: 4288727846603495043,
        animator: 198550115063189095,
        mesh: -2162981036631115842,
        raw_renderer: "66c409d3052a69b663fe737436c49e104564385878817a85c251f686f91ad016",
    },
    Profile {
        name: "worm",
        member: ENEMIES,
        root: -8860596164607388248,
        renderer: 3697294442300071851,
        animator: -3924447513013784342,
        mesh: -4215437478270852668,
        raw_renderer: "05832bdd9df7d46d1cbaa677fa7ec5253b5a85790243fae0ce10943bb7a95e55",
    },
];

pub(crate) fn inspect(root: &Path, name: &str) -> Result<Value> {
    let selected_actor = name.strip_prefix("takes-v2:");
    if let Some(id) = selected_actor {
        ensure!(
            id.len() == 64
                && id
                    .bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)),
            "expected full Animator source ID"
        );
    }
    let rigid_prop = prop::profile(name);
    ensure!(
        matches!(name, "all" | "census" | "takes-v2" | "discovery-v2")
            || rigid_prop.is_some()
            || selected_actor.is_some()
            || PROFILES.iter().any(|p| p.name == name),
        "unsupported rig-source profile"
    );
    let library = Library::open(root).context("verified rig-source player")?;
    let ctx = Source(&library);
    if let Some(p) = rigid_prop {
        return ctx.rigid_prop(p);
    }
    if let Some(id) = selected_actor {
        let rows = ctx.additional_actors(Some(id))?;
        ensure!(
            rows.len() == 1,
            "Animator source ID has no admitted standalone rig"
        );
        return Ok(Value::Array(rows));
    }
    if name == "takes-v2" {
        let mut rows = vec![];
        for p in &PROFILES {
            let mut row = ctx.rig(p, true)?;
            ctx.extend_takes(&mut row)?;
            rows.push(row);
        }
        rows.extend(ctx.additional_actors(None)?);
        return Ok(Value::Array(rows));
    }
    if name == "discovery-v2" {
        return ctx.discovery();
    }
    if name == "census" {
        return ctx.census();
    }
    let mut result = vec![];
    for p in PROFILES.iter().filter(|p| name == "all" || name == p.name) {
        result.push(
            ctx.rig(p, true)
                .with_context(|| format!("rig-source {}", p.name))?,
        );
    }
    if name == "all" {
        Ok(Value::Array(result))
    } else {
        result.pop().context("missing rig")
    }
}

fn crc32(path: &str) -> u32 {
    let mut crc = u32::MAX;
    for byte in path.as_bytes() {
        crc ^= u32::from(*byte);
        for _ in 0..8 {
            crc = (crc >> 1) ^ if crc & 1 == 1 { 0xedb88320 } else { 0 };
        }
    }
    !crc
}
fn unique_target(paths: &[(u32, String)], hash: u32) -> Result<&str> {
    let mut matched = paths.iter().filter(|(h, _)| *h == hash);
    let (_, id) = matched.next().context("missing hierarchy target")?;
    ensure!(
        hash != 0 && matched.next().is_none(),
        "ambiguous or root binding"
    );
    Ok(id)
}
fn validate_joints(bones: &[Object], nodes: &[Object], n: usize) -> Result<()> {
    ensure!(
        bones.len() == n && bones.iter().collect::<HashSet<_>>().len() == n,
        "joint count or duplicate"
    );
    ensure!(
        bones.iter().all(|b| nodes.contains(b)),
        "joint not in selected hierarchy"
    );
    Ok(())
}
fn array(v: &Value) -> Result<&[Value]> {
    Ok(v.as_array().context("expected array")?)
}

struct Source<'a>(&'a Library);
impl<'a> Source<'a> {
    fn file(&self, name: &str) -> Result<usize> {
        let mut matches = self
            .0
            .files
            .iter()
            .enumerate()
            .filter(|(_, m)| m.identity.container == name);
        let (i, _) = matches.next().context("missing serialized member")?;
        ensure!(matches.next().is_none(), "duplicate serialized member");
        Ok(i)
    }
    fn row(&self, (file, pid): Object) -> Result<&'a ObjectInfo> {
        self.0.files[file].object(pid).context("missing object")
    }
    fn raw(&self, k: Object, class: i32) -> Result<&'a [u8]> {
        let row = self.row(k)?;
        ensure!(
            row.class_id == class,
            "wrong object type: {} != {}",
            row.class_id,
            class
        );
        raw::slice(&self.0.files[k.0].data, row.offset, row.size)
    }
    fn id(&self, k: Object) -> Result<String> {
        let f = &self.0.files[k.0];
        Ok(asset_id(
            &AssetKey::new(GAME, &self.0.build, &f.sha, &f.identity.container, k.1)?,
            None,
        ))
    }
    fn reference(&self, k: Object) -> Result<Value> {
        let f = &self.0.files[k.0];
        let class = self.row(k)?.class_id;
        Ok(
            json!({"id":self.id(k)?,"member":f.identity.container,"source_sha256":f.sha,"path_id":k.1.to_string(),
            "class_id":class,"sha256":sha256_bytes(self.raw(k,class)?)}),
        )
    }
    fn resolve(&self, idx: usize, (file, pid): (i32, i64), classes: &[i32]) -> Result<Object> {
        ensure!(file >= 0 && pid != 0, "bad reference");
        let k = self.0.target(idx, file, pid).map_err(anyhow::Error::msg)?;
        ensure!(
            classes.contains(&self.row(k)?.class_id),
            "wrong reference class"
        );
        Ok(k)
    }
    fn ptr(&self, from: Object, ptr: &Value, classes: &[i32]) -> Result<Object> {
        let file = i32::try_from(ptr["file_id"].as_i64().context("file ID")?)?;
        self.resolve(
            from.0,
            (file, ptr["path_id"].as_i64().context("path ID")?),
            classes,
        )
    }
    fn components(&self, owner: Object) -> Result<Vec<Object>> {
        let mut comps = vec![];
        for ptr in pptr::references(1, self.raw(owner, 1)?)? {
            ensure!(ptr.file_id == 0, "external component");
            let k = (owner.0, ptr.path_id);
            self.row(k)?;
            ensure!(!comps.contains(&k), "duplicate owner component");
            comps.push(k);
        }
        Ok(comps)
    }
    fn component(&self, owner: Object, class: i32) -> Result<Object> {
        let mut found = None;
        for k in self.components(owner)? {
            if self.row(k)?.class_id == class {
                ensure!(
                    found.replace(k).is_none(),
                    "multiple components of type {class}"
                );
            }
        }
        found.with_context(|| format!("missing component {class}"))
    }
    fn hierarchy(&self, root: Object) -> Result<Vec<(Object, Value)>> {
        let mut todo = vec![(root, None, String::new(), true)];
        let mut seen = HashSet::new();
        let mut out = vec![];
        while let Some((key, parent, prefix, active)) = todo.pop() {
            ensure!(
                seen.insert(key) && seen.len() <= 512 && prefix.len() <= 4096,
                "cycle or oversized skeleton"
            );
            let t = transform::parse(self.raw(key, 4)?)?;
            let owner = self.ptr(key, &t["game_object"], &[1])?;
            ensure!(self.component(owner, 4)? == key, "Transform owner mismatch");
            let go = self.raw(owner, 1)?;
            let name = names::name(1, go)?.context("missing node name")?;
            ensure!(!name.contains('/'), "ambiguous hierarchy path");
            let active = active && names::active_self(go)?;
            let path = if prefix.is_empty() {
                name.to_string()
            } else {
                format!("{prefix}/{name}")
            };
            let parent_id = if let Some(p) = parent {
                ensure!(
                    self.ptr(key, &t["father"], &[4])? == p,
                    "nonreciprocal parent"
                );
                Some(self.id(p)?)
            } else {
                None
            };
            for ptr in array(&t["children"])?.iter().rev() {
                let child = self.ptr(key, ptr, &[4])?;
                todo.push((child, Some(key), path.clone(), active));
            }
            out.push((
                key,
                json!({"id":self.id(key)?,"path_id":key.1.to_string(),"owner_id":self.id(owner)?,
                "parent_id":parent_id,"name":name,"path":path,"active":active,
                "position":t["position"],"rotation":t["rotation"],"scale":t["scale"]}),
            ));
        }
        Ok(out)
    }
    fn controller_clips(&self, anim: Object, data: &Value) -> Result<(Vec<Object>, Value)> {
        let first = self.ptr(anim, &data["controller"], &[91, 221])?;
        self.controller_table(first)
    }
    fn controller_table(&self, first: Object) -> Result<(Vec<Object>, Value)> {
        let mut overrides = BTreeMap::new();
        let controller = if self.row(first)?.class_id == 221 {
            let data = animator::parse(221, self.raw(first, 221)?)?;
            for pair in array(&data["overrides"])? {
                let original = self.ptr(first, &pair["original"], &[74])?;
                let selected = self.ptr(first, &pair["override"], &[74])?;
                ensure!(
                    overrides.insert(original, selected).is_none(),
                    "duplicate override"
                );
            }
            self.ptr(first, &data["controller"], &[91])?
        } else {
            first
        };
        let refs =
            binary::controller(self.raw(controller, 91)?).context("typed AnimatorController")?;
        let mut originals = vec![];
        let mut selected = vec![];
        for p in refs {
            let k = self.resolve(controller.0, p, &[74])?;
            selected.push(*overrides.get(&k).unwrap_or(&k));
            originals.push(k);
        }
        ensure!(
            overrides.keys().all(|k| originals.contains(k)),
            "orphan override"
        );
        let info = json!({"source":self.reference(controller)?,
            "override":(first!=controller).then(||self.reference(first)).transpose()?,
            "originals":originals.iter().map(|&k|self.id(k)).collect::<Result<Vec<_>>>()?});
        Ok((selected, info))
    }
    fn rig(&self, p: &Profile<'_>, include_surfaces: bool) -> Result<Value> {
        self.rig_for(p, include_surfaces, None)
    }
    fn rig_for(
        &self,
        p: &Profile<'_>,
        include_surfaces: bool,
        discovered: Option<(Object, &[i64])>,
    ) -> Result<Value> {
        let i = self.file(p.member)?;
        let root = (i, p.root);
        let rid = (i, p.renderer);
        let anim = (i, p.animator);
        let worm = p.member == ENEMIES;
        let start = self.component(root, 4)?;
        let ancestors = self
            .0
            .ancestors(i, &transform::parse(self.raw(start, 4)?)?)?;
        ensure!(ancestors["active_in_hierarchy"] == true, "inactive root");
        let scene = scene::is_scene(p.member);
        ensure!(
            discovered.is_some() || scene == !array(&ancestors["parents"])?.is_empty(),
            "scene/prefab scope differs"
        );
        let listing = self.hierarchy(start)?;
        let nodes = listing.iter().map(|(k, _)| *k).collect::<Vec<_>>();
        let lookup = |k| {
            listing
                .iter()
                .find(|(v, _)| *v == k)
                .map(|(_, v)| v)
                .context("missing node")
        };
        let r = self.raw(rid, 137)?;
        ensure!(
            sha256_bytes(r) == p.raw_renderer,
            "renderer differs from reviewed bytes"
        );
        let renderer = renderer::parse(137, r)?;
        let owner = self.ptr(rid, &renderer["game_object"], &[1])?;
        let owner_transform = self.component(owner, 4)?;
        ensure!(
            self.component(owner, 137)? == rid
                && lookup(owner_transform)?["active"] == true
                && renderer["flags"][0] == 1,
            "renderer hierarchy"
        );
        let mesh = self.ptr(rid, &renderer["mesh"], &[43])?;
        ensure!(mesh.1 == p.mesh, "wrong reviewed mesh");
        let bytes = self.raw(mesh, 43)?;
        let skin = skin::decode_inline(bytes, "2019.4.26f1")?;
        let shapes = binary::shapes(bytes, skin.vertices.len())?;
        let weights = array(&renderer["blendshape_weights"])?;
        let shape_count = array(&shapes["channels"])?.len();
        ensure!(
            weights
                .iter()
                .all(|w| w.as_f64().is_some_and(|n| n.is_finite()))
                && match p.name {
                    _ if discovered.is_some() => {
                        binary::static_shape_defaults(&self.id(rid)?, &shapes, weights, false)?;
                        true
                    }
                    "genericman-a" => weights.is_empty() && shape_count == 7,
                    "rusty" =>
                        shape_count == 0
                            && weights.len() == 7
                            && weights.iter().all(|w| w.as_f64() == Some(0.)),
                    _ => weights.len() == shape_count,
                },
            "source shape weight mismatch"
        );
        let joints = array(&renderer["bones"])?
            .iter()
            .map(|ptr| self.ptr(rid, ptr, &[4]))
            .collect::<Result<Vec<_>>>()?;
        validate_joints(&joints, &nodes, skin.inverse_binds.len())?;
        let root_bone = self.ptr(rid, &renderer["root_bone"], &[4])?;
        lookup(root_bone)?;
        let a = animator::parse(95, self.raw(anim, 95)?)?;
        let animator_owner = self.ptr(anim, &a["game_object"], &[1])?;
        let base = self.component(animator_owner, 4)?;
        ensure!(
            self.component(animator_owner, 95)? == anim
                && lookup(base)?["active"] == true
                && a["enabled"] == 1
                && a["has_transform_hierarchy"] == true,
            "Animator scope differs"
        );
        let avatar = self.ptr(anim, &a["avatar"], &[90])?;
        let (clips, controller) = self.controller_clips(anim, &a)?;
        let target = if let Some((key, _)) = discovered {
            key
        } else if worm {
            (i, -2080061739177405686)
        } else {
            (self.file(BASE)?, STRIDE)
        };
        let positions = clips
            .iter()
            .enumerate()
            .filter_map(|(n, &k)| (k == target).then_some(n))
            .collect::<Vec<_>>();
        ensure!(
            if discovered.is_some() {
                !positions.is_empty()
            } else if worm {
                positions == [1, 2] && clips.len() == 4
            } else {
                positions == [8] && clips.len() == 35
            },
            "wrong controller membership"
        );
        let take = self.raw(target, 74)?;
        ensure!(
            discovered.is_some()
                || sha256_bytes(take)
                    == if worm {
                        "09283955014d663e57c8ad175f483bf7aac73fbeed123216fdf2d62a6534e605"
                    } else {
                        "2aeaa81d337c0b3d9d28d7c7990558a4bdccd8ad5e295e7142912026c5a39899"
                    },
            "clip digest mismatch"
        );
        let prefix = format!(
            "{}/",
            lookup(base)?["path"]
                .as_str()
                .context("animator hierarchy")?
        );
        let mut paths = vec![];
        for (k, t) in &listing {
            if let Some(path) = t["path"].as_str().and_then(|s| s.strip_prefix(&prefix)) {
                paths.push((crc32(path), self.id(*k)?));
            }
        }
        let decoded = clip::Clip::read(take)?;
        let mut clip = if discovered.is_some() {
            decoded.extra(&paths)?
        } else {
            decoded.bind(&paths, worm)?
        };
        clip["source"] = self.reference(target)?;
        clip["controller_positions"] = json!(positions);
        let joint_ids = joints
            .iter()
            .map(|&k| self.id(k))
            .collect::<Result<Vec<_>>>()?;
        ensure!(
            joint_ids.iter().all(|j| clip["bindings"]
                .as_array()
                .is_some_and(|b| b.iter().any(|v| v["node"] == *j))),
            "joint lacks a local binding"
        );
        let vertex_records = skin
            .vertices
            .iter()
            .map(|v| json!([v.weights, v.joint_indices]))
            .collect::<Vec<_>>();
        let mut report = json!({
          "schema":"gdatb.rig.v1","game_id":GAME,"build_id":self.0.build,"profile":p.name,
          "root":self.reference(root)?,"scene":scene,"ancestors":ancestors,
          "owner_id":self.id(owner)?,"renderer_id":self.id(rid)?,"renderer":self.reference(rid)?,
          "transform_id":self.id(owner_transform)?,"mesh_id":self.id(mesh)?,"mesh":self.reference(mesh)?,
          "animator_owner_id":self.id(animator_owner)?,"animator":self.reference(anim)?,"avatar":self.reference(avatar)?,
          "animator_transform_id":self.id(base)?,"controller":controller,
          "apply_root_motion":a["apply_root_motion"],"root_motion_replayed":false,
          "joint_ids":joint_ids,"root_bone_id":self.id(root_bone)?,
          "clip_ids":clips.into_iter().map(|k|self.id(k)).collect::<Result<Vec<_>>>()?,
          "shape_weights":weights,"ready":false,"runtime_verified":false,
          "scope":"single_pass_authored_local_transforms_lod0"
        });
        if include_surfaces {
            self.surfaces(
                p,
                root,
                &listing,
                discovered.map(|(_, parts)| parts),
                &mut report,
            )?;
        }
        report["nodes"] = Value::Array(listing.into_iter().map(|(_, v)| v).collect());
        report["clip"] = clip;
        report["morphs"] = shapes;
        report["skin"] = json!({"inverse_binds":skin.inverse_binds,"vertex_records":vertex_records,
            "bone_name_hashes":skin.bone_name_hashes,"inverse_binds_sha256":sha256_bytes(skin.inverse_bind_bytes),
            "vertex_records_sha256":sha256_bytes(skin.weight_stream_bytes)});
        Ok(report)
    }
    fn census(&self) -> Result<Value> {
        // Count actual scoped successes separately from generic support.
        // A standalone Avatar is not proof of an owner, a skin or an Action.
        let mut profiles = BTreeMap::<String, Vec<&str>>::new();
        for p in &PROFILES {
            let scoped = self.rig(p, false)?;
            for key in [&scoped["avatar"]["id"], &scoped["clip"]["source"]["id"]] {
                profiles
                    .entry(key.as_str().context("source ID")?.to_owned())
                    .or_default()
                    .push(p.name);
            }
        }
        let mut by_avatar = BTreeMap::<String, Vec<String>>::new();
        let mut controller_refs = BTreeMap::<String, usize>::new();
        let mut accepted_refs = BTreeMap::<String, usize>::new();
        let mut controller_failures = BTreeMap::<String, usize>::new();
        let mut effective_links = BTreeMap::<String, usize>::new();
        let mut unresolved = 0;
        for (idx, file) in self.0.files.iter().enumerate() {
            for row in file.table.iter().filter(|o| o.class_id == 95) {
                let k = (idx, row.path_id);
                let a = animator::parse(95, self.raw(k, 95)?)?;
                if a["avatar"]["path_id"] == 0 {
                    continue;
                }
                match self.ptr(k, &a["avatar"], &[90]) {
                    Ok(avatar) => {
                        let key = self.id(avatar)?;
                        by_avatar.entry(key.clone()).or_default().push(self.id(k)?);
                        if a["controller"]["path_id"] == 0 {
                            continue;
                        }
                        *controller_refs.entry(key.clone()).or_default() += 1;
                        match self.controller_clips(k, &a) {
                            Ok((clips, _)) => {
                                if !clips.is_empty() {
                                    *accepted_refs.entry(key).or_default() += 1;
                                }
                                for clip in clips {
                                    *effective_links.entry(self.id(clip)?).or_default() += 1;
                                }
                            }
                            Err(err) => {
                                *controller_failures.entry(err.to_string()).or_default() += 1
                            }
                        }
                    }
                    Err(_) => unresolved += 1,
                }
            }
        }
        let mut avatars = vec![];
        let mut clips = vec![];
        for a in self.0.assets.values() {
            if !matches!(a.category, "rig" | "action") {
                continue;
            }
            let mut row = self.reference((a.member, a.key.id()))?;
            row["ready"] = json!(false);
            row["name"] = json!(a.name);
            let scoped = profiles.remove(&a.id).unwrap_or_default();
            row["reviewed_profiles"] = json!(scoped);
            if a.category == "rig" {
                let mut animators = by_avatar.remove(&a.id).unwrap_or_default();
                animators.sort();
                let linked = controller_refs.get(&a.id).copied().unwrap_or_default();
                let typed = accepted_refs.get(&a.id).copied().unwrap_or_default();
                row["animators_with_controller"] = json!(linked);
                row["animators_with_verified_clip_table"] = json!(typed);
                row["reason"] = json!(if !scoped.is_empty() {
                    "scoped_skin_and_local_take_only"
                } else if animators.is_empty() {
                    "no_direct_animator_reference"
                } else if linked == 0 {
                    "avatar_reference_without_controller"
                } else if typed == 0 {
                    "unverified_or_empty_controller"
                } else {
                    "typed_animator_table_not_skin_proof"
                });
                row["animator_ids"] = json!(animators);
                avatars.push(row);
            } else {
                match clip::Clip::read(self.0.raw(a)?) {
                    Ok(c) => {
                        row["curves"] = c.summary();
                        row["reason"] = json!(c.support());
                    }
                    Err(e) => {
                        row["reason"] = json!(e.to_string());
                    }
                }
                row["typed_clip_occurrences_via_avatar"] =
                    json!(effective_links.get(&a.id).copied().unwrap_or_default());
                if !scoped.is_empty() {
                    row["reason"] = json!("scoped_local_take_only");
                }
                clips.push(row);
            }
        }
        ensure!(
            avatars.len() == 555
                && clips.len() == 2538
                && by_avatar.is_empty()
                && profiles.is_empty(),
            "catalog drift"
        );
        Ok(
            json!({"schema":"gdatb.rig-census.v1","game_id":GAME,"build_id":self.0.build,
          "avatars":avatars,"clips":clips,"controller_failures":controller_failures,"unresolved_avatar_references":unresolved,"runtime_verified":false}),
        )
    }
}
