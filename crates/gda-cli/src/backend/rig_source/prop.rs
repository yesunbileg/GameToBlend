//! Exact authored standalone rigid Actions for independently reviewed local props.
use super::*;

pub(super) struct Profile {
    name: &'static str,
    member: &'static str,
    animator_path: i64,
    animator: &'static str,
    root: &'static str,
    target: &'static str,
    sibling: Option<&'static str>,
    occurrences: usize,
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
    sibling: None,
    occurrences: 1,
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
    sibling: None,
    occurrences: 1,
    renderer: "10228820d3731f2aff3fdd1fd97ed6aff354e95c843f7c096bd5112a0eeaad35",
    mesh: "7449676a724843cc767be00f4a1ac9a53521b61d5ac40dcb32ee651bfc11c1a0",
    clip: "9a9531cada23fddd0d120e98f5f5b8299d9b5861bf020144388a0bee89413afe",
    controller: "d6786d83f9aed819f51e1dc44831d3a1d95164cecd8052600808f328b5dd31c6",
    crc: 718797587,
    attrs: &[1],
    stop: 1.5,
};

const TRAIN: Profile = Profile {
    name: "train-wagon-door-v2",
    member: "BuildPlayer-TrainStation",
    animator_path: 15395,
    animator: "a4ef763738724bd8567c6f2d23fc4f61b09d5c6c954f3561e1c97aae594ebc76",
    root: "287ebf62c699926d7a91f8d56de7a9d1852213480f824482bcefc4d265c5972d",
    target: "b1b740a61f8daf43c61f292869aeef448a5af1d38b98b9d1fbff746c527218bd",
    // Preserve the non-rendering portal Transform, not its runtime behavior.
    sibling: Some("989ff76524a840245972de49978c8cd4f295f20e88ea81f4c0330b389501941a"),
    occurrences: 2,
    renderer: "9cceef88a0d282138e98a31147449b03cdf85b97d195ec6745862ae2deecccfc",
    mesh: "cf127681e1af2e66236b08d7f65080a9fa9a3c8721e362b067c797f02a4f049f",
    clip: "5bcf8955a4d5f69f30d3956393e3857d46829b8ad77de6c4df7f9e67fec9ef27",
    controller: "9a5fc8d5c08e1e085dad6cc7eaf00566f6965f421453625c6ed2730073477c65",
    crc: 718797587,
    attrs: &[1],
    stop: 1.,
};

pub(super) fn profile(name: &str) -> Option<&'static Profile> {
    [&GATE, &DESERT, &TRAIN]
        .into_iter()
        .find(|p| p.name == name)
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
            nodes.len() == 2 + usize::from(p.sibling.is_some())
                && nodes[0].1["id"] == p.root
                && nodes[1].1["id"] == p.target
                && nodes.get(2).and_then(|(_, n)| n["id"].as_str()) == p.sibling
                && nodes.iter().skip(1).all(|(_, n)| n["parent_id"] == p.root)
                && nodes.iter().all(|(_, n)| n["active"] == true),
            "rigid prop hierarchy"
        );
        let root = nodes[0].0;
        let owners = nodes
            .iter()
            .map(|(key, _)| {
                self.ptr(
                    *key,
                    &transform::parse(self.raw(*key, 4)?)?["game_object"],
                    &[1],
                )
            })
            .collect::<Result<Vec<_>>>()?;
        let (root_owner, target_owner) = (owners[0], owners[1]);
        let mut surfaces = vec![];
        for go in owners {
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
            !clips.is_empty()
                && clips.len() == p.occurrences
                && clips.iter().all(|&k| k == clips[0])
                && controller["source"]["id"] == p.controller
                && controller["override"].is_null()
                && self.id(clips[0])? == p.clip,
            "rigid prop controller table"
        );
        for (_, n) in nodes.iter().skip(1) {
            let path = n["name"].as_str().context("rigid child path")?;
            ensure!(
                (crc32(path) == p.crc) == (n["id"] == p.target),
                "ambiguous rigid prop binding path"
            );
        }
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
        // Two controller references to one source take still yield one Action.
        clip["controller_positions"] = json!((0..clips.len()).collect::<Vec<_>>());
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
            "controller":controller,"clip_ids":vec![p.clip; clips.len()],"clip":clip,"ancestors":ancestry,
            "nodes":nodes.iter().map(|(_,n)|n.clone()).collect::<Vec<_>>()
        });
        self.selected_surfaces(root, &nodes, surfaces, true, &mut report)?;
        report["mesh"] = report["surfaces"][0]["mesh"].clone();
        report["mesh_id"] = report["mesh"]["id"].clone();
        ensure!(report["mesh_id"] == p.mesh, "rigid prop mesh ID");
        Ok(report)
    }
}
