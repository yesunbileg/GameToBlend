use anyhow::{bail, ensure, Context, Result};
use serde_json::{json, Value};

const PPTR_BYTES: usize = 12;
const MAX_CHILDREN: usize = 1_000_000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct PPtr {
    file_id: i32,
    path_id: i64,
}

impl PPtr {
    fn to_json(self) -> Value {
        json!({
            "file_id": self.file_id,
            "path_id": self.path_id,
        })
    }
}

struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn new(buf: &'a [u8]) -> Self {
        Self { buf, pos: 0 }
    }

    fn remaining(&self) -> usize {
        self.buf.len().saturating_sub(self.pos)
    }

    fn take(&mut self, len: usize) -> Result<&'a [u8]> {
        ensure!(
            len <= self.remaining(),
            "unexpected EOF: need {len} bytes, have {}",
            self.remaining()
        );
        let start = self.pos;
        let end = start.checked_add(len).context("cursor overflow")?;
        self.pos = end;
        Ok(&self.buf[start..end])
    }

    fn read_i32(&mut self) -> Result<i32> {
        let bytes = self.take(4)?;
        let arr: [u8; 4] = bytes.try_into().context("i32 slice conversion")?;
        Ok(i32::from_le_bytes(arr))
    }

    fn read_i64(&mut self) -> Result<i64> {
        let bytes = self.take(8)?;
        let arr: [u8; 8] = bytes.try_into().context("i64 slice conversion")?;
        Ok(i64::from_le_bytes(arr))
    }

    fn read_f32(&mut self) -> Result<f32> {
        let bytes = self.take(4)?;
        let arr: [u8; 4] = bytes.try_into().context("f32 slice conversion")?;
        let val = f32::from_le_bytes(arr);
        if !val.is_finite() {
            bail!("non-finite f32 value: {val}");
        }
        Ok(val)
    }

    fn read_pptr(&mut self) -> Result<PPtr> {
        let file_id = self.read_i32().context("reading PPtr file_id")?;
        let path_id = self.read_i64().context("reading PPtr path_id")?;
        if file_id < 0 {
            bail!("negative file ID");
        }
        Ok(PPtr { file_id, path_id })
    }

    fn read_f32_vec(&mut self, count: usize, field_name: &str) -> Result<Vec<f32>> {
        let mut out = Vec::with_capacity(count);
        for idx in 0..count {
            let v = self
                .read_f32()
                .with_context(|| format!("reading {field_name}[{idx}]"))?;
            out.push(v);
        }
        Ok(out)
    }
}

pub fn parse(raw: &[u8]) -> Result<Value> {
    let mut r = Reader::new(raw);

    let game_object = r.read_pptr().context("reading game_object PPtr")?;
    let rotation = r.read_f32_vec(4, "rotation")?;
    let position = r.read_f32_vec(3, "position")?;
    let scale = r.read_f32_vec(3, "scale")?;

    let child_count_raw = r.read_i32().context("reading child count")?;
    if child_count_raw < 0 {
        bail!("negative child count: {child_count_raw}");
    }
    let child_count = child_count_raw as usize;
    if child_count > MAX_CHILDREN {
        bail!("child count {child_count} exceeds maximum allowed {MAX_CHILDREN}");
    }

    let required_child_bytes = child_count
        .checked_mul(PPTR_BYTES)
        .context("child array byte length overflow")?;
    ensure!(
        required_child_bytes <= r.remaining(),
        "insufficient bytes for {child_count} children: need {required_child_bytes}, have {}",
        r.remaining()
    );

    let mut children = Vec::with_capacity(child_count);
    for idx in 0..child_count {
        let child = r
            .read_pptr()
            .with_context(|| format!("reading child[{idx}] PPtr"))?;
        children.push(child.to_json());
    }

    let father = r.read_pptr().context("reading father PPtr")?;

    if r.remaining() != 0 {
        bail!("unexpected trailing bytes: {} remaining", r.remaining());
    }

    Ok(json!({
        "game_object": game_object.to_json(),
        "rotation": rotation,
        "position": position,
        "scale": scale,
        "children": children,
        "father": father.to_json(),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn push_pptr(buf: &mut Vec<u8>, file_id: i32, path_id: i64) {
        buf.extend_from_slice(&file_id.to_le_bytes());
        buf.extend_from_slice(&path_id.to_le_bytes());
    }

    fn push_f32s(buf: &mut Vec<u8>, vals: &[f32]) {
        for &v in vals {
            buf.extend_from_slice(&v.to_le_bytes());
        }
    }

    fn build_valid_transform(children: &[(i32, i64)]) -> Vec<u8> {
        let mut buf = Vec::new();
        push_pptr(&mut buf, 0, 42);
        push_f32s(&mut buf, &[0.0, 0.25, 0.5, 0.8291562]);
        push_f32s(&mut buf, &[1.0, -2.5, 3.25]);
        push_f32s(&mut buf, &[1.0, 1.0, 1.0]);
        buf.extend_from_slice(&(children.len() as i32).to_le_bytes());
        for &(fid, pid) in children {
            push_pptr(&mut buf, fid, pid);
        }
        push_pptr(&mut buf, 0, 99);
        buf
    }

    #[test]
    fn parses_valid_transform_with_children() {
        let raw = build_valid_transform(&[(0, 101), (0, 202)]);
        let val = super::parse(&raw).expect("valid transform should parse");

        assert_eq!(val["game_object"]["file_id"], 0);
        assert_eq!(val["game_object"]["path_id"], 42);
        assert_eq!(val["rotation"].as_array().unwrap().len(), 4);
        assert_eq!(val["position"].as_array().unwrap().len(), 3);
        assert_eq!(val["scale"].as_array().unwrap().len(), 3);
        assert_eq!(val["children"].as_array().unwrap().len(), 2);
        assert_eq!(val["children"][0]["path_id"], 101);
        assert_eq!(val["children"][1]["path_id"], 202);
        assert_eq!(val["father"]["file_id"], 0);
        assert_eq!(val["father"]["path_id"], 99);
    }

    #[test]
    fn rejects_truncated_buffer() {
        let raw = build_valid_transform(&[]);
        for cut in 0..raw.len() {
            assert!(
                super::parse(&raw[..cut]).is_err(),
                "expected error at len {cut}"
            );
        }
    }

    #[test]
    fn rejects_negative_child_count() {
        let mut raw = build_valid_transform(&[]);
        let count_offset = 12 + 16 + 12 + 12;
        raw[count_offset..count_offset + 4].copy_from_slice(&(-1i32).to_le_bytes());
        assert!(super::parse(&raw).is_err());
    }

    #[test]
    fn rejects_nan_and_inf_floats() {
        for bad in [f32::NAN, f32::INFINITY, f32::NEG_INFINITY] {
            let mut buf = Vec::new();
            push_pptr(&mut buf, 0, 1);
            push_f32s(&mut buf, &[bad, 0.0, 0.0, 1.0]);
            push_f32s(&mut buf, &[0.0, 0.0, 0.0]);
            push_f32s(&mut buf, &[1.0, 1.0, 1.0]);
            buf.extend_from_slice(&0i32.to_le_bytes());
            push_pptr(&mut buf, 0, 0);
            assert!(
                super::parse(&buf).is_err(),
                "expected error for float {bad}"
            );
        }
    }

    #[test]
    fn rejects_trailing_bytes() {
        let mut raw = build_valid_transform(&[]);
        raw.push(0xAA);
        assert!(super::parse(&raw).is_err());
    }
}
