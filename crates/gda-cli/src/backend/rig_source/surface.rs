//! One material slot per reviewed body or attachment. Only the authored,
//! local LOD0 configuration; no runtime resolver or remapping by name.
use super::{binary::Reader, *};
use gda_graph::material;
use gda_unity::{decode, geometry, mesh, texture};

const MAIN: &str = "_MainTex";
const EMISSION: &str = "_EmissivieTexture"; // serialized spelling
const MASK: &str = "_BloodTexture";
const DISSOLVE: &str = "_DissolveTexture";

pub(super) fn rule(
    material: &str,
    shader: &str,
) -> Result<(&'static str, &'static [&'static str])> {
    match (material, shader) {
        (
            "f963d05d9a240204b6af50234fffb15111f291fa88dd3a9ec327008169658473",
            "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a",
        ) => Ok(("core", &[MAIN, EMISSION])),
        (
            "5d5408606130e0bf0cf918ff9fd320b61551f347b3b13fae18f454233f6bd901"
            | "1f58e1c02791212bb5a0f8b6031fbceddde7979b1e9fb34858c8022b474d573d",
            "4f36bb1446bfe49c86dbde5e8768ca7c6474dfba26353302ab93616cb89721ac",
        ) => Ok(("wrapped", &[MAIN])),
        (
            "f3cfd00182df77cc5b76f2cfd38d1c451f59bc14c8aa8c406b8279ff9d662b0c",
            "cff963c666121db2432acf4fd5bb9b534680dfcfd4c867e746232b2ae9601e59",
        ) => Ok(("awake", &[MAIN])),
        (
            "fc846671a6c93cd8492a1dd829f27bfbe171c612bf3bebd14e0627e93df500cf",
            "91a04edceab258590cec963cb8e0c53e0ce81a46fc021a97749d3f2d4af1dabe",
        ) => Ok(("worm", &[MAIN, EMISSION, MASK, DISSOLVE])),
        _ => anyhow::bail!("unreviewed material/shader combination"),
    }
}

fn hex(bytes: &[u8]) -> String {
    const TABLE: &[u8] = b"0123456789abcdef";
    let mut out = String::with_capacity(2 * bytes.len());
    for &b in bytes {
        out.push(TABLE[(b >> 4) as usize] as char);
        out.push(TABLE[(b & 15) as usize] as char);
    }
    out
}

// The reviewed skin layout has a separate stream of three float2 UVs.
// The rigid parts instead interleave position, normal and one or three UVs.
fn geometry_data(raw: &[u8], body: bool) -> Result<Value> {
    let m = mesh::parse(raw)?;
    let g = geometry::decode(&m, m.vertex_data)?;
    ensure!(
        g.groups.len() == 1 && !g.groups[0].is_empty(),
        "expected one triangle list"
    );
    let n = g.positions.len();
    let count = if m.channels.get(5).is_some_and(|c| c.dimension != 0) {
        3
    } else {
        1
    };
    let mut uv = Vec::new();
    for j in 0..count {
        let c = m.channels.get(4 + j).context("missing source UV")?;
        let offset = if body { j * 8 } else { 24 + j * 8 };
        ensure!(
            c.format == 0
                && c.dimension == 2
                && c.offset as usize == offset
                && c.stream == u8::from(body),
            "wrong UV layout"
        );
        let start = if body { (24 * n + 15) & !15 } else { 0 };
        let stride = if body { 24 } else { 24 + count * 8 };
        let mut data = Vec::with_capacity(n);
        for i in 0..n {
            let mut r = Reader::new(
                m.vertex_data
                    .get(start + i * stride + offset..)
                    .context("truncated UV")?,
            );
            data.push([r.scalar()?, r.scalar()?]);
        }
        uv.push(data);
    }
    ensure!(
        g.uv.context("no UV0")?
            .iter()
            .zip(&uv[0])
            .all(|(a, b)| a.map(f64::from) == *b),
        "UV decode mismatch"
    );
    Ok(
        json!({"name":m.name,"positions":g.positions,"normals":g.normals.context("no normals")?,
       "faces":g.groups[0],"uv":uv}),
    )
}

// Ordinary rigid props reuse the general typed mesh stream reader,
// without assuming the original character attachment's three-UV stride.
fn rigid_prop_geometry(raw: &[u8]) -> Result<Value> {
    let m = mesh::parse(raw)?;
    let g = geometry::decode(&m, m.vertex_data)?;
    ensure!(
        g.groups.len() == 1 && !g.groups[0].is_empty(),
        "rigid prop triangles"
    );
    let mut layers = Vec::new();
    for i in 0..8 {
        if let Some(uv) = geometry::uv_layer(&m, m.vertex_data, i)? {
            ensure!(i == layers.len(), "non-contiguous prop UV layers");
            layers.push(uv);
        }
    }
    ensure!(
        g.uv.as_ref() == layers.first() && !layers.is_empty(),
        "rigid prop UV0"
    );
    Ok(
        json!({"name":m.name,"positions":g.positions,"normals":g.normals.context("no prop normals")?,
             "faces":g.groups[0],"uv":layers}),
    )
}

impl Source<'_> {
    pub(super) fn palette(&self, root: Object) -> Result<Value> {
        let setter = (self.file(CITY)?, 155308465621496193);
        let raw = self.raw(setter, 114)?;
        ensure!(
            self.components(root)?.contains(&setter)
                && sha256_bytes(raw)
                    == "bf24d7658ff8544bff89f9dd8a315be0ed379ef51908527df8a0bf87d67d5a6f",
            "authored palette owner"
        );
        let mut r = Reader::new(raw);
        ensure!(
            r.ptr()? == (0, root.1) && r.word()? == 1,
            "disabled source palette"
        );
        let script = self.resolve(setter.0, r.ptr()?, &[115])?;
        ensure!(
            sha256_bytes(self.raw(script, 115)?)
                == "3eab5b0310e33105d2f9ece884d37a827dccf42c4b9cd6285b9d06c15313052b"
                && r.string()?.is_empty()
                && r.word()? == 16,
            "palette schema"
        );
        let mut colors = vec![];
        for _ in 0..16 {
            let row = [r.scalar()?, r.scalar()?, r.scalar()?, r.scalar()?];
            ensure!(
                row.iter().all(|c| (0.0..=1.0).contains(c)),
                "invalid palette component"
            );
            colors.push(row);
        }
        ensure!(r.word()? == 1 && r.word()? == 1, "unexpected palette flags");
        r.align()?;
        ensure!(r.end(), "palette tail");
        Ok(
            json!({"setter":self.reference(setter)?,"script":self.reference(script)?,"colors":colors}),
        )
    }
    fn image(&self, key: Object, mask: bool) -> Result<Value> {
        let a = self
            .0
            .asset(&self.id(key)?)
            .context("uncatalogued texture")?;
        let t = texture::parse(self.raw(key, 28)?)?;
        ensure!(
            t.color_space == i32::from(!mask),
            "wrong texture data space"
        );
        let payload = self.0.payload(a)?;
        let bytes = decode::texture_rgba(&t, payload)?;
        let rgba_sha = sha256_bytes(&bytes);
        let png = crate::convert_preview::png_bytes(t.width, t.height, bytes)?;
        Ok(json!({"source":self.reference(key)?,"name":t.name,
            "payload_sha256":sha256_bytes(payload),"source_rgba_sha256":rgba_sha,
            "width":t.width,"height":t.height,"format":t.format,"mips":t.mips,
            "color_space":if mask {"Non-Color"} else {"sRGB"},"orientation":"identity",
            "encoding":"png","output_sha256":sha256_bytes(&png),"png_hex":hex(&png)}))
    }
    fn mat(&self, root: Object, k: Object, images: &mut BTreeMap<String, Value>) -> Result<Value> {
        let bytes = self.raw(k, 21)?;
        let m = material::parse(bytes)?;
        let shader = self.ptr(k, &m["shader"], &[48])?;
        let (kind, required) = rule(&sha256_bytes(bytes), &sha256_bytes(self.raw(shader, 48)?))?;
        let mut bindings = BTreeMap::new();
        for slot in array(&m["textures"])? {
            if slot["texture"]["path_id"] == 0 {
                continue;
            }
            let prop = slot["property"].as_str().context("texture property")?;
            ensure!(
                required.contains(&prop)
                    && !bindings.contains_key(prop)
                    && slot["scale"] == json!([1., 1.])
                    && slot["offset"] == json!([0., 0.]),
                "unsupported texture/ST"
            );
            let t = self.ptr(k, &slot["texture"], &[28])?;
            let id = self.id(t)?;
            let used = prop != DISSOLVE;
            if used {
                if !images.contains_key(&id) {
                    images.insert(id.clone(), self.image(t, prop == MASK)?);
                }
            } else {
                ensure!(
                    kind == "worm" && m["floats"]["_DISSOLVE"] == 0.0,
                    "active dissolve"
                );
            }
            bindings.insert(
                prop,
                json!({"texture_id":id,"active":used,"uv":usize::from(prop==MASK),
                "scale":slot["scale"],"offset":slot["offset"]}),
            );
        }
        ensure!(bindings.len() == required.len(), "missing bound map");
        Ok(
            json!({"source":self.reference(k)?,"shader":self.reference(shader)?,
            "name":m["name"],"kind":kind,"bindings":bindings,"keywords":m["keywords"],
            "colors":m["colors"],"floats":m["floats"],
            "palette":(kind=="awake").then(||self.palette(root)).transpose()?}),
        )
    }
    pub(super) fn surfaces(
        &self,
        p: &Profile<'_>,
        root: Object,
        listing: &[(Object, Value)],
        discovered_parts: Option<&[i64]>,
        report: &mut Value,
    ) -> Result<()> {
        let pieces: &[i64] = match p.name {
            "ruby-springfield" => &[15583, 15471, 15494],
            "genericman-a" => &[7093301148379970586, -3599934489235736250],
            "rusty" => &[8052934426957541951],
            "worm" => &[],
            _ => discovered_parts.context("unsupported actor")?,
        };
        self.selected_surfaces(
            root,
            listing,
            std::iter::once(p.renderer)
                .chain(pieces.iter().copied())
                .map(|pid| ((root.0, pid), pid == p.renderer)),
            false,
            report,
        )
    }

    pub(super) fn selected_surfaces(
        &self,
        root: Object,
        listing: &[(Object, Value)],
        parts: impl IntoIterator<Item = (Object, bool)>,
        rigid_prop: bool,
        report: &mut Value,
    ) -> Result<()> {
        let mut surfaces = vec![];
        let mut materials = BTreeMap::new();
        let mut images = BTreeMap::new();
        for (key, is_body) in parts {
            let class = if is_body { 137 } else { 23 };
            let r = renderer::parse(class, self.raw(key, class)?)?;
            let owner = self.ptr(key, &r["game_object"], &[1])?;
            let tr = self.component(owner, 4)?;
            ensure!(
                self.component(owner, class)? == key
                    && r["flags"][0] == 1
                    && listing.iter().any(|(k, t)| *k == tr && t["active"] == true),
                "wrong part owner or visibility"
            );
            let mesh = if is_body {
                self.ptr(key, &r["mesh"], &[43])?
            } else {
                let filter = self.component(owner, 33)?;
                let refs = pptr::references(33, self.raw(filter, 33)?)?;
                ensure!(
                    refs.len() == 2
                        && self.resolve(filter.0, (refs[0].file_id, refs[0].path_id), &[1])?
                            == owner,
                    "MeshFilter owner"
                );
                self.resolve(filter.0, (refs[1].file_id, refs[1].path_id), &[43])?
            };
            let raw = self.raw(mesh, 43)?;
            let mut geo = if rigid_prop {
                ensure!(!is_body, "rigid prop cannot carry a skin");
                rigid_prop_geometry(raw)?
            } else {
                geometry_data(raw, is_body)?
            };
            let slots = array(&r["materials"])?;
            ensure!(slots.len() == 1, "expected a single material");
            let mat = self.ptr(key, &slots[0], &[21])?;
            let id = self.id(mat)?;
            if !materials.contains_key(&id) {
                materials.insert(id.clone(), self.mat(root, mat, &mut images)?);
            }
            geo["renderer"] = self.reference(key)?;
            geo["owner_id"] = json!(self.id(owner)?);
            geo["transform_id"] = json!(self.id(tr)?);
            geo["mesh"] = self.reference(mesh)?;
            geo["material_id"] = json!(id);
            geo["skinned"] = json!(is_body);
            surfaces.push(geo);
        }
        report["surfaces"] = Value::Array(surfaces);
        report["materials"] = Value::Object(materials.into_iter().collect());
        report["images"] = Value::Object(images.into_iter().collect());
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn shader_identity_cannot_be_replaced_by_a_name_or_another_material() {
        let m = "fc846671a6c93cd8492a1dd829f27bfbe171c612bf3bebd14e0627e93df500cf";
        let s = "91a04edceab258590cec963cb8e0c53e0ce81a46fc021a97749d3f2d4af1dabe";
        assert_eq!(rule(m, s).unwrap().0, "worm");
        assert!(rule(m, "WzZombieBat").is_err());
        assert!(rule(s, m).is_err());
    }
}
