use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use std::io::{Cursor, Read};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PPtr {
    pub file_id: i32,
    pub path_id: i64,
}

impl PPtr {
    fn to_json(&self) -> Value {
        json!({
            "file_id": self.file_id,
            "path_id": self.path_id,
        })
    }
}

struct Reader<'a> {
    cursor: Cursor<&'a [u8]>,
    len: u64,
}

impl<'a> Reader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self {
            cursor: Cursor::new(data),
            len: data.len() as u64,
        }
    }

    fn pos(&self) -> u64 {
        self.cursor.position()
    }

    fn remaining(&self) -> u64 {
        self.len.saturating_sub(self.pos())
    }

    fn read_u8(&mut self) -> Result<u8> {
        let mut buf = [0u8; 1];
        self.cursor
            .read_exact(&mut buf)
            .context("failed to read u8")?;
        Ok(buf[0])
    }

    fn read_bool(&mut self) -> Result<bool> {
        let v = self.read_u8()?;
        if v > 1 {
            bail!("invalid bool byte: {v} at offset {}", self.pos() - 1);
        }
        Ok(v != 0)
    }

    fn read_i32(&mut self) -> Result<i32> {
        let mut buf = [0u8; 4];
        self.cursor
            .read_exact(&mut buf)
            .context("failed to read i32")?;
        Ok(i32::from_le_bytes(buf))
    }

    fn read_u32(&mut self) -> Result<u32> {
        let mut buf = [0u8; 4];
        self.cursor
            .read_exact(&mut buf)
            .context("failed to read u32")?;
        Ok(u32::from_le_bytes(buf))
    }

    fn read_i64(&mut self) -> Result<i64> {
        let mut buf = [0u8; 8];
        self.cursor
            .read_exact(&mut buf)
            .context("failed to read i64")?;
        Ok(i64::from_le_bytes(buf))
    }

    fn read_pptr(&mut self) -> Result<PPtr> {
        let file_id = self.read_i32().context("failed to read PPtr.file_id")?;
        let path_id = self.read_i64().context("failed to read PPtr.path_id")?;
        if file_id < 0 {
            bail!("negative file ID");
        }
        Ok(PPtr { file_id, path_id })
    }

    fn align4(&mut self) -> Result<()> {
        let rem = (self.pos() % 4) as usize;
        if rem != 0 {
            let pad = 4 - rem;
            if self.remaining() < pad as u64 {
                bail!("unexpected EOF during align4 at offset {}", self.pos());
            }
            let mut buf = [0u8; 4];
            self.cursor
                .read_exact(&mut buf[..pad])
                .context("failed align4 read")?;
        }
        Ok(())
    }

    fn read_aligned_string(&mut self) -> Result<String> {
        let str_len = self.read_u32().context("failed to read string length")? as usize;
        if self.remaining() < str_len as u64 {
            bail!(
                "string length {str_len} exceeds remaining {} bytes",
                self.remaining()
            );
        }
        let mut buf = vec![0u8; str_len];
        if str_len > 0 {
            self.cursor
                .read_exact(&mut buf)
                .context("failed to read string bytes")?;
        }
        self.align4()?;
        String::from_utf8(buf).context("invalid UTF-8 in aligned string")
    }

    fn finish(self) -> Result<()> {
        if self.remaining() != 0 {
            bail!(
                "unconsumed trailing bytes: {} remaining at offset {}",
                self.remaining(),
                self.pos()
            );
        }
        Ok(())
    }
}

pub fn parse(class_id: i32, raw: &[u8]) -> Result<Value> {
    let mut r = Reader::new(raw);
    let val = match class_id {
        95 => parse_class95(&mut r)?,
        221 => parse_class221(&mut r)?,
        _ => bail!("unsupported class_id: {class_id}"),
    };
    r.finish()?;
    Ok(val)
}

fn parse_class95(r: &mut Reader<'_>) -> Result<Value> {
    let game_object = r.read_pptr()?;
    let enabled = r.read_u8()?;
    r.align4()?;
    let avatar = r.read_pptr()?;
    let controller = r.read_pptr()?;
    let culling = r.read_i32()?;
    let update = r.read_i32()?;
    let apply_root_motion = r.read_bool()?;
    let linear_velocity_blending = r.read_bool()?;
    r.align4()?;
    let has_transform_hierarchy = r.read_bool()?;
    let allow_constant_clip_sampling_optimization = r.read_bool()?;
    let keep_controller_state_on_disable = r.read_bool()?;
    r.align4()?;

    Ok(json!({
        "game_object": game_object.to_json(),
        "enabled": enabled,
        "avatar": avatar.to_json(),
        "controller": controller.to_json(),
        "culling": culling,
        "update": update,
        "apply_root_motion": apply_root_motion,
        "linear_velocity_blending": linear_velocity_blending,
        "has_transform_hierarchy": has_transform_hierarchy,
        "allow_constant_clip_sampling_optimization": allow_constant_clip_sampling_optimization,
        "keep_controller_state_on_disable": keep_controller_state_on_disable,
    }))
}

fn parse_class221(r: &mut Reader<'_>) -> Result<Value> {
    let name = r.read_aligned_string()?;
    let controller = r.read_pptr()?;
    let pair_count = r.read_u32()? as usize;
    if pair_count as u64 > r.remaining() / 24 {
        bail!("override count exceeds remaining bytes");
    }
    let mut overrides = Vec::with_capacity(pair_count);
    for _ in 0..pair_count {
        let original = r.read_pptr()?;
        let override_clip = r.read_pptr()?;
        overrides.push(json!({
            "original": original.to_json(),
            "override": override_clip.to_json(),
        }));
    }

    Ok(json!({
        "name": name,
        "controller": controller.to_json(),
        "overrides": overrides,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn push_pptr(buf: &mut Vec<u8>, file_id: i32, path_id: i64) {
        buf.extend_from_slice(&file_id.to_le_bytes());
        buf.extend_from_slice(&path_id.to_le_bytes());
    }

    fn push_aligned_str(buf: &mut Vec<u8>, s: &str) {
        let b = s.as_bytes();
        buf.extend_from_slice(&(b.len() as u32).to_le_bytes());
        buf.extend_from_slice(b);
        while buf.len() % 4 != 0 {
            buf.push(0);
        }
    }

    #[test]
    fn test_class95_exact_consumption() {
        let mut buf = Vec::new();
        push_pptr(&mut buf, 0, 1001); // game_object (offset 0..12)
        buf.push(1); // enabled = 1 (offset 12)
        buf.extend_from_slice(&[0, 0, 0]); // align4 (offset 13..16)
        push_pptr(&mut buf, 0, 2002); // avatar (offset 16..28)
        push_pptr(&mut buf, 1, 3003); // controller (offset 28..40)
        buf.extend_from_slice(&1i32.to_le_bytes()); // culling (offset 40..44)
        buf.extend_from_slice(&2i32.to_le_bytes()); // update (offset 44..48)
        buf.push(1); // applyRootMotion (offset 48)
        buf.push(0); // linearVelocityBlending (offset 49)
        buf.extend_from_slice(&[0, 0]); // align4 (offset 50..52)
        buf.push(1); // hasTransformHierarchy (offset 52)
        buf.push(0); // allowConstantClipSamplingOptimization (offset 53)
        buf.push(1); // keepControllerStateOnDisable (offset 54)
        buf.push(0); // align4 (offset 55..56)

        assert_eq!(buf.len(), 56);
        let v = parse(95, &buf).expect("class 95 should parse");
        assert_eq!(v["game_object"], json!({"file_id": 0, "path_id": 1001}));
        assert_eq!(v["enabled"], json!(1));
        assert_eq!(v["avatar"], json!({"file_id": 0, "path_id": 2002}));
        assert_eq!(v["controller"], json!({"file_id": 1, "path_id": 3003}));
        assert_eq!(v["culling"], json!(1));
        assert_eq!(v["update"], json!(2));
        assert_eq!(v["apply_root_motion"], json!(true));
        assert_eq!(v["linear_velocity_blending"], json!(false));
        assert_eq!(v["has_transform_hierarchy"], json!(true));
        assert_eq!(v["allow_constant_clip_sampling_optimization"], json!(false));
        assert_eq!(v["keep_controller_state_on_disable"], json!(true));
    }

    #[test]
    fn test_class221_exact_consumption_and_overrides() {
        let mut buf = Vec::new();
        push_aligned_str(&mut buf, "OverrideAnim"); // len 12 -> 4 + 12 = 16 (aligned)
        push_pptr(&mut buf, 0, 4004); // controller (16..28)
        buf.extend_from_slice(&2u32.to_le_bytes()); // count = 2 (28..32)
        push_pptr(&mut buf, 0, 10); // original 0 (32..44)
        push_pptr(&mut buf, 2, 20); // override 0 (44..56)
        push_pptr(&mut buf, 0, 30); // original 1 (56..68)
        push_pptr(&mut buf, 2, 40); // override 1 (68..80)

        let v = parse(221, &buf).expect("class 221 should parse");
        assert_eq!(v["name"], json!("OverrideAnim"));
        assert_eq!(v["controller"], json!({"file_id": 0, "path_id": 4004}));
        assert_eq!(
            v["overrides"],
            json!([
                {"original": {"file_id": 0, "path_id": 10}, "override": {"file_id": 2, "path_id": 20}},
                {"original": {"file_id": 0, "path_id": 30}, "override": {"file_id": 2, "path_id": 40}}
            ])
        );
    }

    #[test]
    fn test_trailing_bytes_rejected() {
        let mut buf = Vec::new();
        push_aligned_str(&mut buf, "A"); // len 1 -> 4 + 1 + 3 pad = 8
        push_pptr(&mut buf, 0, 0);
        buf.extend_from_slice(&0u32.to_le_bytes());
        buf.push(0xFF); // extra trailing byte

        assert!(parse(221, &buf).is_err());
    }

    #[test]
    fn test_truncated_and_unknown_class_rejected() {
        assert!(parse(95, &[0u8; 10]).is_err());
        assert!(parse(999, &[]).is_err());
    }
}
