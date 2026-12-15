use anyhow::{anyhow, bail, ensure, Result};
use serde::Serialize;
use serde_json::{json, Value};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct PPtr {
    pub file_id: i32,
    pub path_id: i64,
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct Aabb24 {
    pub center: [f32; 3],
    pub extent: [f32; 3],
}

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
        ensure!(
            len <= self.remaining(),
            "unexpected end of input at offset {}: requested {} bytes, {} remaining",
            self.pos,
            len,
            self.remaining()
        );
        let slice = &self.data[self.pos..self.pos + len];
        self.pos += len;
        Ok(slice)
    }

    fn align4(&mut self) -> Result<()> {
        let rem = self.pos % 4;
        if rem != 0 {
            let pad = 4 - rem;
            self.take(pad)?;
        }
        Ok(())
    }

    fn read_bool(&mut self) -> Result<bool> {
        let b = self.take(1)?[0];
        Ok(b != 0)
    }

    fn read_u16(&mut self) -> Result<u16> {
        let bytes = self.take(2)?;
        Ok(u16::from_le_bytes([bytes[0], bytes[1]]))
    }

    fn read_i16(&mut self) -> Result<i16> {
        let bytes = self.take(2)?;
        Ok(i16::from_le_bytes([bytes[0], bytes[1]]))
    }

    fn read_u32(&mut self) -> Result<u32> {
        let bytes = self.take(4)?;
        Ok(u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]))
    }

    fn read_i32(&mut self) -> Result<i32> {
        let bytes = self.take(4)?;
        Ok(i32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]))
    }

    fn read_i64(&mut self) -> Result<i64> {
        let bytes = self.take(8)?;
        Ok(i64::from_le_bytes([
            bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[6], bytes[7],
        ]))
    }

    fn read_f32(&mut self) -> Result<f32> {
        let bytes = self.take(4)?;
        Ok(f32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]))
    }

    fn read_float4(&mut self) -> Result<[f32; 4]> {
        Ok([
            self.read_f32()?,
            self.read_f32()?,
            self.read_f32()?,
            self.read_f32()?,
        ])
    }

    fn read_pptr(&mut self) -> Result<PPtr> {
        let file_id = self.read_i32()?;
        let path_id = self.read_i64()?;
        Ok(PPtr { file_id, path_id })
    }

    fn read_count(&mut self, elem_size: usize) -> Result<usize> {
        let raw_count = self.read_u32()?;
        let count = usize::try_from(raw_count).map_err(|_| anyhow!("array count overflow"))?;
        let needed = count
            .checked_mul(elem_size)
            .ok_or_else(|| anyhow!("array byte length overflow"))?;
        ensure!(
            needed <= self.remaining(),
            "array length {} ({} bytes) exceeds remaining {} bytes at offset {}",
            count,
            needed,
            self.remaining(),
            self.pos
        );
        Ok(count)
    }

    fn read_pptr_array(&mut self) -> Result<Vec<PPtr>> {
        let count = self.read_count(12)?;
        let mut items = Vec::with_capacity(count);
        for _ in 0..count {
            items.push(self.read_pptr()?);
        }
        Ok(items)
    }

    fn read_f32_array(&mut self) -> Result<Vec<f32>> {
        let count = self.read_count(4)?;
        let mut items = Vec::with_capacity(count);
        for _ in 0..count {
            items.push(self.read_f32()?);
        }
        Ok(items)
    }

    fn read_aabb24(&mut self) -> Result<Aabb24> {
        let center = [self.read_f32()?, self.read_f32()?, self.read_f32()?];
        let extent = [self.read_f32()?, self.read_f32()?, self.read_f32()?];
        Ok(Aabb24 { center, extent })
    }
}

pub fn parse(class_id: i32, raw: &[u8]) -> Result<Value> {
    ensure!(
        class_id == 23 || class_id == 137,
        "unsupported class_id: {class_id}"
    );

    let mut r = Reader::new(raw);

    let game_object = r.read_pptr()?;
    let flags_slice = r.take(8)?;
    let mut flags = [0u8; 8];
    flags.copy_from_slice(flags_slice);

    let mask = r.read_u32()?;
    let priority = r.read_i32()?;
    let lightmap_indexes = [r.read_u16()?, r.read_u16()?];
    let lightmap_scale_offsets = [r.read_float4()?, r.read_float4()?];
    let materials = r.read_pptr_array()?;
    let static_batch_fields = [r.read_u16()?, r.read_u16()?];
    let static_batch_root = r.read_pptr()?;
    let probe_anchor = r.read_pptr()?;
    let light_probe_volume_override = r.read_pptr()?;
    let sorting_layer_id = r.read_i32()?;
    let sorting_layer = r.read_i16()?;
    let sorting_order = r.read_i16()?;

    match class_id {
        23 => {
            let additional_vertex_streams = r.read_pptr()?;
            ensure!(r.remaining() == 0, "unconsumed renderer bytes");
            Ok(json!({
                "class_id": class_id,
                "game_object": game_object,
                "flags": flags,
                "mask": mask,
                "priority": priority,
                "lightmap_indexes": lightmap_indexes,
                "lightmap_scale_offsets": lightmap_scale_offsets,
                "materials": materials,
                "static_batch_fields": static_batch_fields,
                "static_batch_root": static_batch_root,
                "probe_anchor": probe_anchor,
                "light_probe_volume_override": light_probe_volume_override,
                "sorting_layer_id": sorting_layer_id,
                "sorting_layer": sorting_layer,
                "sorting_order": sorting_order,
                "additional_vertex_streams": additional_vertex_streams,
            }))
        }
        137 => {
            let quality = r.read_i32()?;
            let bools = [r.read_bool()?, r.read_bool()?];
            r.align4()?;
            let mesh = r.read_pptr()?;
            let bones = r.read_pptr_array()?;
            let blendshape_weights = r.read_f32_array()?;
            let root_bone = r.read_pptr()?;
            let aabb = r.read_aabb24()?;
            let dirty = r.read_bool()?;
            r.align4()?;

            ensure!(r.remaining() == 0, "unconsumed renderer bytes");
            Ok(json!({
                "class_id": class_id,
                "game_object": game_object,
                "flags": flags,
                "mask": mask,
                "priority": priority,
                "lightmap_indexes": lightmap_indexes,
                "lightmap_scale_offsets": lightmap_scale_offsets,
                "materials": materials,
                "static_batch_fields": static_batch_fields,
                "static_batch_root": static_batch_root,
                "probe_anchor": probe_anchor,
                "light_probe_volume_override": light_probe_volume_override,
                "sorting_layer_id": sorting_layer_id,
                "sorting_layer": sorting_layer,
                "sorting_order": sorting_order,
                "quality": quality,
                "bools": bools,
                "mesh": mesh,
                "bones": bones,
                "blendshape_weights": blendshape_weights,
                "root_bone": root_bone,
                "aabb": aabb,
                "dirty": dirty,
            }))
        }
        _ => bail!("unsupported class_id: {class_id}"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn push_pptr(buf: &mut Vec<u8>, file_id: i32, path_id: i64) {
        buf.extend_from_slice(&file_id.to_le_bytes());
        buf.extend_from_slice(&path_id.to_le_bytes());
    }

    fn push_float4(buf: &mut Vec<u8>, v: [f32; 4]) {
        for x in v {
            buf.extend_from_slice(&x.to_le_bytes());
        }
    }

    fn push_common_renderer(buf: &mut Vec<u8>, materials: &[(i32, i64)]) {
        push_pptr(buf, 1, 1001);
        buf.extend_from_slice(&[1, 1, 0, 1, 2, 3, 4, 5]);
        buf.extend_from_slice(&0x1234_5678u32.to_le_bytes());
        buf.extend_from_slice(&(-7i32).to_le_bytes());
        buf.extend_from_slice(&10u16.to_le_bytes());
        buf.extend_from_slice(&20u16.to_le_bytes());
        push_float4(buf, [1.0, 1.0, 0.0, 0.0]);
        push_float4(buf, [0.5, 0.25, -1.0, 2.0]);
        buf.extend_from_slice(&(materials.len() as u32).to_le_bytes());
        for &(fid, pid) in materials {
            push_pptr(buf, fid, pid);
        }
        buf.extend_from_slice(&3u16.to_le_bytes());
        buf.extend_from_slice(&4u16.to_le_bytes());
        push_pptr(buf, 2, 2002);
        push_pptr(buf, 3, 3003);
        push_pptr(buf, 4, 4004);
        buf.extend_from_slice(&(-999i32).to_le_bytes());
        buf.extend_from_slice(&12i16.to_le_bytes());
        buf.extend_from_slice(&(-5i16).to_le_bytes());
    }

    #[test]
    fn parses_class_23_mesh_renderer() {
        let mut buf = Vec::new();
        push_common_renderer(&mut buf, &[(5, 5005), (6, 6006)]);
        push_pptr(&mut buf, 7, 7007);

        let val = parse(23, &buf).expect("class 23 should parse");
        assert_eq!(val["class_id"], 23);
        assert_eq!(
            val["game_object"],
            serde_json::json!({"file_id": 1, "path_id": 1001})
        );
        assert_eq!(val["flags"], serde_json::json!([1, 1, 0, 1, 2, 3, 4, 5]));
        assert_eq!(val["mask"], 0x1234_5678u32);
        assert_eq!(val["priority"], -7);
        assert_eq!(val["lightmap_indexes"], serde_json::json!([10, 20]));
        assert_eq!(val["materials"].as_array().unwrap().len(), 2);
        assert_eq!(
            val["materials"][1],
            serde_json::json!({"file_id": 6, "path_id": 6006})
        );
        assert_eq!(val["static_batch_fields"], serde_json::json!([3, 4]));
        assert_eq!(val["sorting_layer_id"], -999);
        assert_eq!(val["sorting_layer"], 12);
        assert_eq!(val["sorting_order"], -5);
        assert_eq!(
            val["additional_vertex_streams"],
            serde_json::json!({"file_id": 7, "path_id": 7007})
        );
    }

    #[test]
    fn parses_class_137_skinned_mesh_renderer() {
        let mut buf = Vec::new();
        push_common_renderer(&mut buf, &[(8, 8008)]);

        buf.extend_from_slice(&2i32.to_le_bytes());
        buf.push(1);
        buf.push(0);
        buf.extend_from_slice(&[0xAA, 0xBB]);

        push_pptr(&mut buf, 9, 9009);

        buf.extend_from_slice(&2u32.to_le_bytes());
        push_pptr(&mut buf, 10, 10010);
        push_pptr(&mut buf, 11, 11011);

        buf.extend_from_slice(&3u32.to_le_bytes());
        for w in [0.25f32, 0.5f32, 1.0f32] {
            buf.extend_from_slice(&w.to_le_bytes());
        }

        push_pptr(&mut buf, 12, 12012);

        for f in [1.0f32, 2.0f32, 3.0f32, 4.0f32, 5.0f32, 6.0f32] {
            buf.extend_from_slice(&f.to_le_bytes());
        }

        buf.push(1);
        buf.extend_from_slice(&[0, 0, 0]);

        let val = parse(137, &buf).expect("class 137 should parse");
        assert_eq!(val["class_id"], 137);
        assert_eq!(val["quality"], 2);
        assert_eq!(val["bools"], serde_json::json!([true, false]));
        assert_eq!(
            val["mesh"],
            serde_json::json!({"file_id": 9, "path_id": 9009})
        );
        assert_eq!(val["bones"].as_array().unwrap().len(), 2);
        assert_eq!(
            val["blendshape_weights"],
            serde_json::json!([0.25, 0.5, 1.0])
        );
        assert_eq!(
            val["root_bone"],
            serde_json::json!({"file_id": 12, "path_id": 12012})
        );
        assert_eq!(
            val["aabb"],
            serde_json::json!({"center": [1.0, 2.0, 3.0], "extent": [4.0, 5.0, 6.0]})
        );
        assert_eq!(val["dirty"], true);
    }

    #[test]
    fn rejects_invalid_class_and_bounds() {
        assert!(parse(999, &[]).is_err());
        assert!(parse(23, &[]).is_err());

        let mut overflow_buf = Vec::new();
        push_common_renderer(&mut overflow_buf, &[]);
        let mut bad_materials = Vec::new();
        push_pptr(&mut bad_materials, 1, 1001);
        bad_materials.extend_from_slice(&[1, 0, 0, 0, 0, 0, 0, 0]);
        bad_materials.extend_from_slice(&u32::MAX.to_le_bytes());
        assert!(parse(23, &bad_materials).is_err());
    }
}
