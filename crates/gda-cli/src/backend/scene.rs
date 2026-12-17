//! Automatic enumeration of renderer owners in serialized scenes.
//! These are authored placements. Culling and script changes require an event source.
use super::*;
use gda_graph::{pptr, transform};
use std::collections::HashSet;

pub(super) fn is_scene(name: &str) -> bool {
    matches!(name, "level0" | "level1")
        || (name.starts_with("BuildPlayer-") && !name.ends_with(".sharedAssets"))
}

impl Library {
    pub(super) fn index_scenes(&mut self) -> Result<()> {
        for (index, file) in self.files.iter().enumerate() {
            let name = &file.identity.container;
            if !is_scene(name) {
                continue;
            }
            let mut ids = Vec::new();
            for obj in file.table.iter().filter(|o| o.class_id == 1) {
                let bytes = raw::slice(&file.data, obj.offset, obj.size)?;
                if !pptr::references(1, bytes)?.iter().any(|r| {
                    r.file_id == 0
                        && file
                            .object(r.path_id)
                            .is_some_and(|component| matches!(component.class_id, 23 | 137))
                }) {
                    continue;
                }
                let key = AssetKey::new(GAME, &self.build, &file.sha, name, obj.path_id)?;
                let id = asset_id(&key, None);
                let asset = Asset {
                    id: id.clone(),
                    key,
                    member: index,
                    category: "instance",
                    name: names::name(1, bytes)?.unwrap_or_default().to_owned(),
                    authored: vec![],
                    media_id: None,
                    sha256: sha256_bytes(bytes),
                    offset: obj.offset,
                    size: obj.size,
                };
                ensure!(
                    !self.assets.contains_key(&id)
                        && self.instances.insert(id.clone(), asset).is_none(),
                    "duplicate scene instance"
                );
                ids.push(id);
            }
            ensure!(
                self.scenes.insert(name.clone(), ids).is_none(),
                "duplicate scene"
            );
        }
        Ok(())
    }

    pub(super) fn instances_page(&self, query: &str) -> Result<Value> {
        let (mut offset, mut limit) = (0usize, 8usize);
        let mut scene = None;
        for (key, value) in url::form_urlencoded::parse(query.as_bytes()) {
            match key.as_ref() {
                "scene" => scene = Some(self.scenes.get(value.as_ref()).context("scene")?),
                "offset" => offset = value.parse()?,
                "limit" => limit = value.parse()?,
                _ => anyhow::bail!("unknown parameter"),
            }
        }
        ensure!((1..=32).contains(&limit), "invalid limit");
        let total = scene.map_or(self.instances.len(), Vec::len);
        let ids: Box<dyn Iterator<Item = &String> + '_> = match scene {
            Some(ids) => Box::new(ids.iter()),
            None => Box::new(self.scenes.values().flatten()),
        };
        let items = ids
            .skip(offset)
            .take(limit)
            .map(|id| self.selection(&self.instances[id]))
            .collect::<Result<Vec<_>>>()?;
        Ok(json!({"evidence":"SERIALIZED_SCENE","offset":offset,"total":total,"items":items}))
    }

    // Return local transforms in child-to-root order. Parent transforms do not
    // bring unrelated meshes, siblings or their materials into the selection.
    pub(super) fn ancestors(&self, mut index: usize, local: &Value) -> Result<Value> {
        let mut chain = Vec::new();
        let mut seen = HashSet::new();
        let mut next = local["father"].clone();
        let mut active = true;
        let read = |index: usize, ptr: &Value| -> Result<Object> {
            let file = i32::try_from(ptr["file_id"].as_i64().context("file ID")?)?;
            let path = ptr["path_id"].as_i64().context("path ID")?;
            ensure!(file >= 0, "negative file ID");
            self.target(index, file, path).map_err(anyhow::Error::msg)
        };
        let mut owner = local["game_object"].clone();
        loop {
            let (f, id) = read(index, &owner)?;
            let file = &self.files[f];
            let obj = file.object(id).context("owner")?;
            ensure!(obj.class_id == 1, "owner type");
            active &= names::active_self(raw::slice(&file.data, obj.offset, obj.size)?)?;
            if next["path_id"] == 0 {
                break;
            }
            let parent = read(index, &next)?;
            ensure!(
                seen.insert(parent) && seen.len() <= 256,
                "invalid hierarchy"
            );
            index = parent.0;
            let file = &self.files[index];
            let obj = file.object(parent.1).context("transform")?;
            ensure!(obj.class_id == 4, "unsupported parent");
            let t = transform::parse(raw::slice(&file.data, obj.offset, obj.size)?)?;
            chain.push(
                json!({"member":file.identity.container,"path_id":parent.1.to_string(),
                "position":t["position"],"rotation":t["rotation"],"scale":t["scale"]}),
            );
            next = t["father"].clone();
            owner = t["game_object"].clone();
        }
        Ok(json!({"active_in_hierarchy":active,"parents":chain}))
    }
}

mod census;
pub(super) use census::checked_prefab;
pub(crate) use census::{census, lightmap, prefab_proof, static_proof};
