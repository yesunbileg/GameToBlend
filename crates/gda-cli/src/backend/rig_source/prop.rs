//! Exact authored standalone rigid Actions for two independently reviewed local props.
use super::*;

pub(super) struct Profile {
    name: &'static str,
    member: &'static str,
    animator_path: i64,
    animator: &'static str,
    root: &'static str,
    target: &'static str,
    renderer: &'static str,
    mesh: &'static str,
    clip: &'static str,
    controller: &'static str,
    crc: u32,
    attrs: &'static [u64],
    stop: f64,
}

const GATE: Profile = Profile {
    name: "garage-slider-v2",
    member: "BuildPlayer-DeadZone",
    animator_path: 16023,
    animator: "8065f5fae0270f524057db6358da99d0373901d7d3395852009e3e29588f8fba",
    root: "bb168e17d8badb3b0d4a1f79a98368274f83a363d25ec0a3c40c9b8d20434c34",
    target: "2f803faf8077d2387b483586a793cf164a6174246990c84411e575dd238b49c1",
    renderer: "cffb67fe0d97fdc9f9027e4a5fc9f953cf8b5c036974ebbe7cd1edff13a5e630",
    mesh: "5827c5ce39016eab460f73ee4b401c47078f82f153ab72da64aaacb2d071c487",
    clip: "a0b45c58c097027b6413fe7ef0bb90ca9a28de9408e639df91587d36e65a053d",
    controller: "493fef4738613f661f66e2b2447093d53fe53fc04d74fc1da6785e8a0403e782",
    crc: 367113056,
    attrs: &[1, 3],
    stop: 3.,
};

const DESERT: Profile = Profile {
    name: "desert-wagon-door-v2",
    member: "BuildPlayer-Desert",
    animator_path: 19419,
    animator: "f709c30dd0b8200f8fa2dbe8a47e6e871edab30046d06221c31208bca0159322",
    root: "5e2e74192df6908906c91f67ed5da3f4c24d2f9b31e6e2758236d5896ab96b8c",
    target: "f8665150f873bf1859c0a3dee9c9422616f8b2b8e5741a33910203a10cf1d9bb",
    renderer: "10228820d3731f2aff3fdd1fd97ed6aff354e95c843f7c096bd5112a0eeaad35",
    mesh: "7449676a724843cc767be00f4a1ac9a53521b61d5ac40dcb32ee651bfc11c1a0",
    clip: "9a9531cada23fddd0d120e98f5f5b8299d9b5861bf020144388a0bee89413afe",
    controller: "d6786d83f9aed819f51e1dc44831d3a1d95164cecd8052600808f328b5dd31c6",
    crc: 718797587,
    attrs: &[1],
    stop: 1.5,
};

pub(super) fn profile(name: &str) -> Option<&'static Profile> {
    [&GATE, &DESERT].into_iter().find(|p| p.name == name)
}

impl Source<'_> {
    pub(super) fn rigid_prop(&self, p: &Profile) -> Result<Value> {
        let file = self.file(p.member)?;
        let anim = (file, p.animator_path);
        ensure!(self.id(anim)? == p.animator, "rigid prop Animator ID");
        let a = animator::parse(95, self.raw(anim, 95)?)?;
        ensure!(
            a["enabled"] == 1 && a["apply_root_motion"] == false && a["avatar"]["path_id"] == 0,
            "expected an enabled avatarless local prop"
        );
        let nodes = self.animator_tree(anim, &a)?;
        ensure!(
            nodes.len() == 2
                && nodes[0].1["id"] == p.root
                && nodes[1].1["id"] == p.target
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
                && self.id(surfaces[0].0)? == p.renderer
                && self.component(target_owner, 23)? == surfaces[0].0,
            "rigid prop renderer coverage"
        );
        let (clips, controller) = self.controller_clips(anim, &a)?;
        ensure!(
            clips.len() == 1
                && controller["source"]["id"] == p.controller
                && controller["override"].is_null()
                && self.id(clips[0])? == p.clip,
            "rigid prop controller table"
        );
        let prefix = format!("{}/", nodes[0].1["path"].as_str().context("root path")?);
        let path = nodes[1].1["path"]
            .as_str()
            .and_then(|p| p.strip_prefix(&prefix))
            .context("relative path")?;
        ensure!(crc32(path) == p.crc, "rigid prop binding path");
        let mut clip =
            clip::Clip::read(self.raw(clips[0], 74)?)?.extra(&[(p.crc, p.target.to_owned())])?;
        let binds = array(&clip["bindings"])?;
        ensure!(
            clip["sample_rate"] == 60.
                && clip["start"] == 0.
                && clip["stop"] == p.stop
                && clip["opaque_count"] == 0
                && clip["loop_time"] == false
                && binds.len() == p.attrs.len()
                && binds.iter().zip(p.attrs).all(|(b, a)| b["attribute"] == *a)
                && array(&clip["streamed"])?.len() == 3 * p.attrs.len(),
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
            "profile":p.name,"scene":true,"ready":false,"runtime_verified":false,
            "root_motion_replayed":false,"apply_root_motion":false,"avatar":null,"joint_ids":[],
            "root":self.reference(root_owner)?,"placement_root":self.reference(root)?,
            "renderer":self.reference(surfaces[0].0)?,"renderer_id":p.renderer,
            "owner_id":self.id(target_owner)?,"renderer_owner":self.reference(target_owner)?,
            "animator":self.reference(anim)?,"animator_owner_id":self.id(root_owner)?,
            "animator_transform_id":p.root,"transform_id":p.target,
            "controller":controller,"clip_ids":[p.clip],"clip":clip,"ancestors":ancestry,
            "nodes":nodes.iter().map(|(_,n)|n.clone()).collect::<Vec<_>>()
        });
        self.selected_surfaces(root, &nodes, surfaces, true, &mut report)?;
        report["mesh"] = report["surfaces"][0]["mesh"].clone();
        report["mesh_id"] = report["mesh"]["id"].clone();
        ensure!(report["mesh_id"] == p.mesh, "rigid prop mesh ID");
        Ok(report)
    }
}
