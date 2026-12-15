use super::*;
use crate::native_graph;
use std::collections::{HashSet, VecDeque};

const MAX_NODES: usize = 32768;
const MAX_EDGES: usize = 65536;

// Enter the child's GameObject from its Transform. Never follow the parent,
// renderer owner, scripts' other objects, root bones or probe anchors.
pub(super) fn follow(class: i32, relation: &str) -> bool {
    match class {
        1 => relation == "m_Component",
        4 => relation == "game_object" || relation.starts_with("children["),
        21 => {
            relation == "shader"
                || (relation.starts_with("textures[") && relation.ends_with("].texture"))
        }
        23 | 137 => relation == "mesh" || relation.starts_with("materials["),
        33 => relation == "m_Mesh",
        95 => matches!(relation, "avatar" | "controller"),
        221 => relation == "controller" || relation.starts_with("overrides["),
        _ => false,
    }
}

// Keep pointer integers exact for consumers that use JavaScript numbers.
fn stringify_paths(value: &mut Value) {
    match value {
        Value::Array(items) => items.iter_mut().for_each(stringify_paths),
        Value::Object(fields) => {
            for (k, v) in fields {
                if k == "path_id" && v.is_number() {
                    *v = Value::String(v.to_string());
                } else {
                    stringify_paths(v);
                }
            }
        }
        _ => {}
    }
}

impl Library {
    fn node_id(&self, (index, path): Object) -> Result<String> {
        if let Some(id) = self.objects.get(&(index, path)) {
            return Ok(id.clone());
        }
        let file = &self.files[index];
        Ok(asset_id(
            &AssetKey::new(GAME, &self.build, &file.sha, &file.identity.container, path)?,
            None,
        ))
    }

    pub(super) fn target(&self, source: usize, file_id: i32, path: i64) -> Result<Object, String> {
        let index = if file_id == 0 {
            source
        } else {
            *self.files[source]
                .targets
                .get(file_id as usize - 1)
                .ok_or("unknown external file")?
                .as_ref()
                .map_err(Clone::clone)?
        };
        self.files[index].object(path).ok_or("absent path ID")?;
        Ok((index, path))
    }

    pub(super) fn selection(&self, root: &Asset) -> Result<Value> {
        let mut linked = Vec::new();
        let mut objects = Vec::new();
        let mut links = Vec::new();
        let mut unresolved = Vec::new();
        let mut unexpanded = BTreeMap::<i32, usize>::new();
        let mut queue = VecDeque::new();
        let mut seen = HashSet::new();
        if root.media_id.is_none() {
            let first = (root.member, root.key.id());
            seen.insert(first);
            queue.push_back(first);
        }
        let mut truncated = false;
        'walk: while let Some(node @ (index, path)) = queue.pop_front() {
            let file = &self.files[index];
            let obj = file.object(path).context("missing object")?;
            let id = self.node_id(node)?;
            if id != root.id {
                if let Some(asset) = self.assets.get(&id) {
                    linked.push(asset.info());
                }
            }
            let class = obj.class_id;
            let mut record = json!({"id":id,"class_id":class,"path_id":path.to_string(),"member":file.identity.container,"source_sha256":file.sha});
            if extract_native::builtin(&file.identity.source)
                || !native_graph::supported(class)
                || class == 114
            {
                if !self.assets.contains_key(&id) || matches!(class, 48 | 89 | 91 | 114) {
                    *unexpanded.entry(class).or_default() += 1;
                }
                objects.push(record);
                continue;
            }
            let bytes = raw::slice(&file.data, obj.offset, obj.size)?;
            let mut meta = match native_graph::metadata(class, bytes) {
                Ok(v) => v,
                Err(_) => {
                    unresolved.push(json!({"from":id,"reason":"unsupported layout"}));
                    objects.push(record);
                    continue;
                }
            };
            if class == 1 {
                meta["active_self"] = json!(names::active_self(bytes).ok());
            }
            if root.category == "instance" && class == 4 {
                // No sibling or child renderers in this instance's selection.
                meta.as_object_mut()
                    .context("transform")?
                    .remove("children");
                record["initial_hierarchy"] = match self.ancestors(index, &meta) {
                    Ok(v) => v,
                    Err(_) => {
                        unresolved
                            .push(json!({"from":id,"reason":"incomplete transform hierarchy"}));
                        Value::Null
                    }
                };
            }
            let mut refs = Vec::new();
            native_graph::collect_refs(&meta, "", &mut refs)?;
            stringify_paths(&mut meta);
            record["metadata"] = meta;
            objects.push(record);
            for (relation, file_id, path_id) in refs {
                if !follow(class, &relation) {
                    continue;
                }
                if links.len() + unresolved.len() >= MAX_EDGES {
                    truncated = true;
                    break 'walk;
                }
                match self.target(index,file_id,path_id) {
                    Ok(next)=>{
                        if !seen.contains(&next) && seen.len()>=MAX_NODES {truncated=true;break 'walk;}
                        if seen.insert(next){queue.push_back(next);}
                        links.push(json!({"from":id,"to":self.node_id(next)?,"relation":relation}));
                    }
                    Err(reason)=>unresolved.push(json!({"from":id,"relation":relation,"file_id":file_id,"path_id":path_id.to_string(),"reason":reason}))
                }
            }
        }
        Ok(
            json!({"root":root.info(),"evidence":"SERIALIZED_REFERENCES","linked":linked,
            "objects":objects,"links":links,"unresolved":unresolved,"truncated":truncated,
            "unexpanded_classes":unexpanded}),
        )
    }
}
