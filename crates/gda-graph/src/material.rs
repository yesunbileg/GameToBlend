use anyhow::{bail, Context, Result};
use serde_json::{json, Map, Number, Value};

struct Reader<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, pos: 0 }
    }

    fn remaining(&self) -> usize {
        self.data.len().saturating_sub(self.pos)
    }

    fn take(&mut self, len: usize) -> Result<&'a [u8]> {
        let end = self.pos.checked_add(len).context("byte offset overflow")?;
        if end > self.data.len() {
            bail!(
                "unexpected EOF: need {} bytes at offset {}, only {} available",
                len,
                self.pos,
                self.remaining()
            );
        }
        let slice = &self.data[self.pos..end];
        self.pos = end;
        Ok(slice)
    }

    fn align4(&mut self) -> Result<()> {
        let rem = self.pos % 4;
        if rem != 0 {
            let pad = 4 - rem;
            let _ = self.take(pad).context("alignment padding out of bounds")?;
        }
        Ok(())
    }

    fn read_u8(&mut self) -> Result<u8> {
        let b = self.take(1)?[0];
        Ok(b)
    }

    fn read_bool(&mut self) -> Result<bool> {
        let b = self.read_u8()?;
        match b {
            0 => Ok(false),
            1 => Ok(true),
            _ => bail!("invalid bool byte {} at offset {}", b, self.pos - 1),
        }
    }

    fn read_u32(&mut self) -> Result<u32> {
        let bytes = self.take(4)?;
        Ok(u32::from_le_bytes(bytes.try_into().unwrap()))
    }

    fn read_i32(&mut self) -> Result<i32> {
        let bytes = self.take(4)?;
        Ok(i32::from_le_bytes(bytes.try_into().unwrap()))
    }

    fn read_i64(&mut self) -> Result<i64> {
        let bytes = self.take(8)?;
        Ok(i64::from_le_bytes(bytes.try_into().unwrap()))
    }

    fn read_f32(&mut self) -> Result<f32> {
        let bytes = self.take(4)?;
        Ok(f32::from_le_bytes(bytes.try_into().unwrap()))
    }

    fn read_aligned_string(&mut self) -> Result<String> {
        let len = self.read_u32()? as usize;
        let bytes = self.take(len)?;
        let s = std::str::from_utf8(bytes)
            .context("invalid UTF-8 in aligned string")?
            .to_owned();
        self.align4()?;
        Ok(s)
    }

    fn read_pptr(&mut self) -> Result<Value> {
        let file_id = self.read_i32()?;
        let path_id = self.read_i64()?;
        anyhow::ensure!(file_id >= 0, "negative file ID");
        Ok(json!({
            "file_id": file_id,
            "path_id": path_id,
        }))
    }

    fn read_float2(&mut self) -> Result<Value> {
        let x = self.read_f32()?;
        let y = self.read_f32()?;
        Ok(json!([f32_to_json(x), f32_to_json(y)])) // Note: non-finite floats preserve as null
    }

    fn read_float4(&mut self) -> Result<Value> {
        let r = self.read_f32()?;
        let g = self.read_f32()?;
        let b = self.read_f32()?;
        let a = self.read_f32()?;
        Ok(json!([
            f32_to_json(r),
            f32_to_json(g),
            f32_to_json(b),
            f32_to_json(a)
        ]))
    }
}

fn f32_to_json(v: f32) -> Value {
    if !v.is_finite() {
        return Value::Null;
    }
    let n = Number::from_f64(v as f64);
    match n {
        Some(num) => Value::Number(num),
        None => Value::Null,
    }
}

pub fn parse(raw: &[u8]) -> Result<Value> {
    let mut r = Reader::new(raw);

    let name = r.read_aligned_string().context("reading material name")?;
    let shader = r.read_pptr().context("reading shader PPtr")?;
    let keywords = r.read_aligned_string().context("reading keywords")?;
    let lightmap_flags = r.read_u32().context("reading lightmapFlags")?;

    let instancing = r.read_bool().context("reading bool 0")?;
    let double_sided_gi = r.read_bool().context("reading bool 1")?;
    r.align4().context("aligning after 2 bools")?;

    let render_queue = r.read_i32().context("reading renderQueue")?;

    let tag_count = r.read_u32().context("reading tag map count")? as usize;
    let mut tags = Vec::new();
    for i in 0..tag_count {
        let k = r
            .read_aligned_string()
            .with_context(|| format!("reading tag key {i}"))?;
        let v = r
            .read_aligned_string()
            .with_context(|| format!("reading tag value {i}"))?;
        tags.push(json!([k, v]));
    }

    let disabled_pass_count = r
        .read_u32()
        .context("reading disabled shader passes count")? as usize;
    let mut disabled_passes = Vec::new();
    for i in 0..disabled_pass_count {
        let p = r
            .read_aligned_string()
            .with_context(|| format!("reading disabled pass {i}"))?;
        disabled_passes.push(p);
    }

    let tex_count = r.read_u32().context("reading texture count")? as usize;
    let mut textures = Vec::with_capacity(tex_count.min(1024));
    for i in 0..tex_count {
        let property = r
            .read_aligned_string()
            .with_context(|| format!("reading texture property {i}"))?;
        let texture = r
            .read_pptr()
            .with_context(|| format!("reading texture PPtr {i}"))?;
        let scale = r
            .read_float2()
            .with_context(|| format!("reading texture scale {i}"))?;
        let offset = r
            .read_float2()
            .with_context(|| format!("reading texture offset {i}"))?;
        textures.push(json!({
            "property": property,
            "texture": texture,
            "scale": scale,
            "offset": offset,
        }));
    }

    let float_count = r.read_u32().context("reading float count")? as usize;
    let mut floats_map = Map::new();
    for i in 0..float_count {
        let prop = r
            .read_aligned_string()
            .with_context(|| format!("reading float property {i}"))?;
        let val = r
            .read_f32()
            .with_context(|| format!("reading float value {i}"))?;
        anyhow::ensure!(
            floats_map.insert(prop, f32_to_json(val)).is_none(),
            "duplicate float property"
        );
    }

    let color_count = r.read_u32().context("reading color count")? as usize;
    let mut colors_map = Map::new();
    for i in 0..color_count {
        let prop = r
            .read_aligned_string()
            .with_context(|| format!("reading color property {i}"))?;
        let rgba = r
            .read_float4()
            .with_context(|| format!("reading color float4 {i}"))?;
        anyhow::ensure!(
            colors_map.insert(prop, rgba).is_none(),
            "duplicate color property"
        );
    }

    if r.remaining() != 0 {
        bail!(
            "trailing unconsumed bytes: {} remaining at offset {}",
            r.remaining(),
            r.pos
        );
    }

    Ok(json!({
        "name": name,
        "shader": shader,
        "keywords": keywords,
        "lightmap_flags":lightmap_flags,"instancing":instancing,"double_sided_gi":double_sided_gi,"render_queue":render_queue,"tags":tags,"disabled_passes":disabled_passes,
        "textures": textures,
        "floats": Value::Object(floats_map),
        "colors": Value::Object(colors_map),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn push_aligned_str(buf: &mut Vec<u8>, s: &str) {
        buf.extend_from_slice(&(s.len() as u32).to_le_bytes());
        buf.extend_from_slice(s.as_bytes());
        while buf.len() % 4 != 0 {
            buf.push(0);
        }
    }

    fn push_pptr(buf: &mut Vec<u8>, file_id: i32, path_id: i64) {
        buf.extend_from_slice(&file_id.to_le_bytes());
        buf.extend_from_slice(&path_id.to_le_bytes());
    }

    fn push_f32(buf: &mut Vec<u8>, v: f32) {
        buf.extend_from_slice(&v.to_le_bytes());
    }

    fn build_valid_material() -> Vec<u8> {
        let mut buf = Vec::new();
        // name: "MatA" (4 bytes -> already aligned)
        push_aligned_str(&mut buf, "MatA");
        // shader PPtr
        push_pptr(&mut buf, 0, 123456789);
        // keywords: "_EMISSION" (9 bytes -> +3 pad = 12)
        push_aligned_str(&mut buf, "_EMISSION");
        // lightmapFlags: u32
        buf.extend_from_slice(&4u32.to_le_bytes());
        // 2 bools + align4 (2 bytes + 2 pad = 4 bytes)
        buf.push(1);
        buf.push(0);
        buf.extend_from_slice(&[0, 0]);
        // renderQueue: i32
        buf.extend_from_slice(&2000i32.to_le_bytes());
        // tag map count = 1: "RenderType" -> "Opaque"
        buf.extend_from_slice(&1u32.to_le_bytes());
        push_aligned_str(&mut buf, "RenderType");
        push_aligned_str(&mut buf, "Opaque");
        // disabled shader passes count = 1: "ShadowCaster"
        buf.extend_from_slice(&1u32.to_le_bytes());
        push_aligned_str(&mut buf, "ShadowCaster");
        // textures count = 1
        buf.extend_from_slice(&1u32.to_le_bytes());
        push_aligned_str(&mut buf, "_MainTex");
        push_pptr(&mut buf, 2, -9876543210);
        // scale float2
        push_f32(&mut buf, 1.5);
        push_f32(&mut buf, 2.0);
        // offset float2
        push_f32(&mut buf, 0.25);
        push_f32(&mut buf, -0.5);
        // floats count = 1: "_Glossiness" = 0.75
        buf.extend_from_slice(&1u32.to_le_bytes());
        push_aligned_str(&mut buf, "_Glossiness");
        push_f32(&mut buf, 0.75);
        // colors count = 1: "_Color" = [1.0, 0.5, 0.0, 1.0]
        buf.extend_from_slice(&1u32.to_le_bytes());
        push_aligned_str(&mut buf, "_Color");
        push_f32(&mut buf, 1.0);
        push_f32(&mut buf, 0.5);
        push_f32(&mut buf, 0.0);
        push_f32(&mut buf, 1.0);
        buf
    }

    #[test]
    fn parses_valid_material_and_exact_consumption() {
        let raw = build_valid_material();
        let val = parse(&raw).expect("expected valid parse");
        assert_eq!(val["name"], "MatA");
        assert_eq!(val["keywords"], "_EMISSION");
        assert_eq!(val["shader"]["file_id"], 0);
        assert_eq!(val["shader"]["path_id"], 123456789i64);
        assert_eq!(val["textures"][0]["property"], "_MainTex");
        assert_eq!(val["textures"][0]["texture"]["file_id"], 2);
        assert_eq!(val["textures"][0]["texture"]["path_id"], -9876543210i64);
        assert_eq!(val["textures"][0]["scale"][0], 1.5);
        assert_eq!(val["textures"][0]["scale"][1], 2.0);
        assert_eq!(val["textures"][0]["offset"][0], 0.25);
        assert_eq!(val["textures"][0]["offset"][1], -0.5);
        assert_eq!(val["floats"]["_Glossiness"], 0.75);
        assert_eq!(val["colors"]["_Color"][0], 1.0);
        assert_eq!(val["colors"]["_Color"][3], 1.0);
    }

    #[test]
    fn rejects_trailing_bytes() {
        let mut raw = build_valid_material();
        raw.push(0xFF);
        let err = parse(&raw).unwrap_err();
        assert!(err.to_string().contains("trailing unconsumed bytes"));
    }

    #[test]
    fn rejects_truncated_buffer() {
        let raw = build_valid_material();
        for cut in 0..raw.len() {
            assert!(parse(&raw[..cut]).is_err(), "expected error at cut {cut}");
        }
    }

    #[test]
    fn preserves_nulls_for_non_finite_floats() {
        let mut buf = Vec::new();
        push_aligned_str(&mut buf, "NaNMat");
        push_pptr(&mut buf, 0, 0);
        push_aligned_str(&mut buf, "");
        buf.extend_from_slice(&0u32.to_le_bytes());
        buf.extend_from_slice(&[0, 0, 0, 0]);
        buf.extend_from_slice(&2000i32.to_le_bytes());
        // 0 tags, 0 passes, 0 textures
        buf.extend_from_slice(&0u32.to_le_bytes());
        buf.extend_from_slice(&0u32.to_le_bytes());
        buf.extend_from_slice(&0u32.to_le_bytes());
        // 1 float = NaN
        buf.extend_from_slice(&1u32.to_le_bytes());
        push_aligned_str(&mut buf, "_BadFloat");
        push_f32(&mut buf, f32::NAN);
        // 1 color with INF
        buf.extend_from_slice(&1u32.to_le_bytes());
        push_aligned_str(&mut buf, "_BadColor");
        push_f32(&mut buf, f32::INFINITY);
        push_f32(&mut buf, 0.0);
        push_f32(&mut buf, 0.0);
        push_f32(&mut buf, 1.0);

        let val = parse(&buf).expect("expected parse with nulls");
        assert!(val["floats"]["_BadFloat"].is_null());
        assert!(val["colors"]["_BadColor"][0].is_null());
        assert_eq!(val["colors"]["_BadColor"][3], 1.0);
    }
}
