//! Exact local rigid Action for the reviewed DeadZone garage shutter.
use super::*;

pub(super) const PROP_PROFILE: &str = "garage-slider-v2";
const ANIMATOR: &str = "8065f5fae0270f524057db6358da99d0373901d7d3395852009e3e29588f8fba";
const ROOT: &str = "bb168e17d8badb3b0d4a1f79a98368274f83a363d25ec0a3c40c9b8d20434c34";
const TARGET: &str = "2f803faf8077d2387b483586a793cf164a6174246990c84411e575dd238b49c1";
const RENDERER: &str = "cffb67fe0d97fdc9f9027e4a5fc9f953cf8b5c036974ebbe7cd1edff13a5e630";
const CLIP: &str = "a0b45c58c097027b6413fe7ef0bb90ca9a28de9408e639df91587d36e65a053d";
const CONTROLLER: &str = "493fef4738613f661f66e2b2447093d53fe53fc04d74fc1da6785e8a0403e782";

impl Source<'_> {
    pub(super) fn garage_slider(&self) -> Result<Value> {
        let file = self.file("BuildPlayer-DeadZone")?;
        let anim = (file, 16023);
        ensure!(self.id(anim)? == ANIMATOR, "garage slider animator ID");
        let a = animator::parse(95, self.raw(anim, 95)?)?;
        ensure!(
            a["enabled"] == 1 && a["apply_root_motion"] == false && a["avatar"]["path_id"] == 0,
            "garage slider not an enabled avatarless local prop"
        );
        let nodes = self.animator_tree(anim, &a)?;
        ensure!(
            nodes.len() == 2
                && nodes[0].1["id"] == ROOT
                && nodes[1].1["id"] == TARGET
                && nodes.iter().all(|(_, n)| n["active"] == true),
            "rigid prop hierarchy"
        );
        let root = nodes[0].0;
        let root_owner = self.ptr(
            root,
            &transform::parse(self.raw(root, 4)?)?["game_object"],
            &[1],
        )?;
        let target = nodes[1].0;
        let target_owner = self.ptr(
            target,
            &transform::parse(self.raw(target, 4)?)?["game_object"],
            &[1],
        )?;
        let mut surfaces = vec![];
        for go in [root_owner, target_owner] {
            for component in self.components(go)? {
                let cl = self.row(component)?.class_id;
                ensure!(
                    cl != 137 && (cl != 95 || component == anim),
                    "unexpected animator or skin"
                );
                if cl == 23 {
                    let r = renderer::parse(23, self.raw(component, 23)?)?;
                    ensure!(
                        self.ptr(component, &r["game_object"], &[1])? == go,
                        "orphan prop renderer"
                    );
                    if r["flags"][0] == 1 {
                        surfaces.push((component, false));
                    }
                }
            }
        }
        ensure!(
            surfaces.len() == 1
                && self.id(surfaces[0].0)? == RENDERER
                && self.component(target_owner, 23)? == surfaces[0].0,
            "rigid prop renderer coverage"
        );
        let (clips, controller) = self.controller_clips(anim, &a)?;
        ensure!(
            clips.len() == 1
                && controller["source"]["id"] == CONTROLLER
                && controller["override"].is_null()
                && self.id(clips[0])? == CLIP,
            "rigid prop controller table"
        );
        let prefix = format!("{}/", nodes[0].1["path"].as_str().context("root path")?);
        let path = nodes[1].1["path"]
            .as_str()
            .and_then(|p| p.strip_prefix(&prefix))
            .context("relative path")?;
        let mut clip = clip::Clip::read(self.raw(clips[0], 74)?)?
            .extra(&[(crc32(path), TARGET.to_owned())])?;
        ensure!(
            clip["sample_rate"] == 60.
                && clip["stop"] == 3.
                && clip["opaque_count"] == 0
                && clip["loop_time"] == false
                && array(&clip["bindings"])?.len() == 2
                && array(&clip["streamed"])?.len() == 6,
            "rigid prop Action scope"
        );
        clip["source"] = self.reference(clips[0])?;
        clip["controller_positions"] = json!([0]);
        let ancestry = self
            .0
            .ancestors(root.0, &transform::parse(self.raw(root, 4)?)?)?;
        ensure!(
            ancestry["active_in_hierarchy"] == true,
            "inactive prop placement"
        );
        let mut report = json!({
            "schema":"gdatb.rigid-prop-source.v1","game_id":GAME,"build_id":self.0.build,
            "profile":PROP_PROFILE,"scene":true,"ready":false,"runtime_verified":false,
            "root_motion_replayed":false,"apply_root_motion":false,"avatar":null,"joint_ids":[],
            "root":self.reference(root_owner)?,"placement_root":self.reference(root)?,
            "renderer":self.reference(surfaces[0].0)?,"renderer_id":RENDERER,
            "owner_id":self.id(target_owner)?,"renderer_owner":self.reference(target_owner)?,
            "animator":self.reference(anim)?,"animator_owner_id":self.id(root_owner)?,
            "animator_transform_id":ROOT,"transform_id":TARGET,
            "controller":controller,"clip_ids":[CLIP],"clip":clip,"ancestors":ancestry,
            "nodes":nodes.iter().map(|(_,n)|n.clone()).collect::<Vec<_>>()
        });
        self.selected_surfaces(root, &nodes, surfaces, true, &mut report)?;
        report["mesh"] = report["surfaces"][0]["mesh"].clone();
        report["mesh_id"] = report["mesh"]["id"].clone();
        Ok(report)
    }
}
