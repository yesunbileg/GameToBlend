use anyhow::{bail, ensure, Context, Result};

const MAX_TYPES: usize = 65_536;
const MAX_NODES: usize = 100_000;
const MAX_STRING_BYTES: usize = 16 * 1024 * 1024;
const MAX_OBJECTS: usize = 1_000_000;
const V21_NODE_BYTES: usize = 32;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ObjectInfo {
    pub path_id: i64,
    pub class_id: i32,
    pub offset: usize,
    pub size: usize,
}

#[derive(Debug, Clone, Copy)]
struct TypeEntry {
    class_id: i32,
}

struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
    big_endian: bool,
}

impl<'a> Reader<'a> {
    fn new(buf: &'a [u8], pos: usize, big_endian: bool) -> Self {
        Self {
            buf,
            pos,
            big_endian,
        }
    }

    fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        let end = self.pos.checked_add(n).context("cursor overflow")?;
        ensure!(end <= self.buf.len(), "unexpected end of buffer");
        let slice = &self.buf[self.pos..end];
        self.pos = end;
        Ok(slice)
    }

    fn read_u8(&mut self) -> Result<u8> {
        Ok(self.take(1)?[0])
    }

    fn read_u32_be(&mut self) -> Result<u32> {
        let b: [u8; 4] = self.take(4)?.try_into().unwrap();
        Ok(u32::from_be_bytes(b))
    }

    fn read_i16(&mut self) -> Result<i16> {
        let b: [u8; 2] = self.take(2)?.try_into().unwrap();
        Ok(if self.big_endian {
            i16::from_be_bytes(b)
        } else {
            i16::from_le_bytes(b)
        })
    }

    fn read_i32(&mut self) -> Result<i32> {
        let b: [u8; 4] = self.take(4)?.try_into().unwrap();
        Ok(if self.big_endian {
            i32::from_be_bytes(b)
        } else {
            i32::from_le_bytes(b)
        })
    }

    fn read_u32(&mut self) -> Result<u32> {
        let b: [u8; 4] = self.take(4)?.try_into().unwrap();
        Ok(if self.big_endian {
            u32::from_be_bytes(b)
        } else {
            u32::from_le_bytes(b)
        })
    }

    fn read_i64(&mut self) -> Result<i64> {
        let b: [u8; 8] = self.take(8)?.try_into().unwrap();
        Ok(if self.big_endian {
            i64::from_be_bytes(b)
        } else {
            i64::from_le_bytes(b)
        })
    }

    fn skip_nul_string(&mut self) -> Result<()> {
        while self.pos < self.buf.len() {
            let b = self.buf[self.pos];
            self.pos += 1;
            if b == 0 {
                return Ok(());
            }
        }
        bail!("unterminated NUL string in metadata")
    }

    fn align4(&mut self) -> Result<()> {
        let aligned = self.pos.checked_add(3).context("alignment overflow")? & !3usize;
        ensure!(aligned <= self.buf.len(), "alignment past end of buffer");
        self.pos = aligned;
        Ok(())
    }
}

fn parse_non_neg_capped(val: i32, cap: usize, label: &str) -> Result<usize> {
    ensure!(val >= 0, "negative {label}: {val}");
    let n = val as usize;
    ensure!(n <= cap, "{label} ({n}) exceeds cap ({cap})");
    Ok(n)
}

pub fn objects(input: &[u8]) -> Result<Vec<ObjectInfo>> {
    Ok(object_table(input)?.0)
}

/// Parsed object table and exact byte position of the following script/external table.
pub fn object_table(input: &[u8]) -> Result<(Vec<ObjectInfo>, usize, usize, bool)> {
    ensure!(input.len() >= 16, "input too short for header");
    let mut hdr = Reader::new(input, 0, true);
    let metadata_size = hdr.read_u32_be()? as usize;
    let file_size = hdr.read_u32_be()? as usize;
    let version = hdr.read_u32_be()?;
    let data_offset = hdr.read_u32_be()? as usize;

    ensure!(
        version == 21,
        "unsupported SerializedFile version: {version}"
    );
    ensure!(
        file_size <= input.len(),
        "file_size ({file_size}) exceeds input length ({})",
        input.len()
    );
    ensure!(
        data_offset <= file_size,
        "data_offset ({data_offset}) exceeds file_size ({file_size})"
    );

    let meta_start = 16usize;
    let meta_end = meta_start
        .checked_add(metadata_size)
        .context("metadata_size overflow")?;
    ensure!(meta_end <= file_size, "metadata extends past file_size");
    ensure!(meta_end <= data_offset, "metadata overlaps data region");

    let mut r = Reader::new(&input[..data_offset], meta_start, false);
    let endian_byte = r.read_u8()?;
    let big_endian = match endian_byte {
        0 => false,
        1 => true,
        _ => bail!("invalid endian flag: {endian_byte}"),
    };
    r.big_endian = big_endian;
    let _reserved = r.take(3)?;
    r.skip_nul_string()?;
    let _platform = r.read_i32()?;
    let typetree_enabled = r.read_u8()? != 0;
    let type_count = parse_non_neg_capped(r.read_i32()?, MAX_TYPES, "type_count")?;

    let mut types = Vec::with_capacity(type_count);
    for _ in 0..type_count {
        let class_id = r.read_i32()?;
        let _stripped = r.read_u8()?;
        let _script_index = r.read_i16()?;
        if class_id == 114 {
            let _script_hash = r.take(16)?;
        }
        let _old_hash = r.take(16)?;
        if typetree_enabled {
            let node_count = parse_non_neg_capped(r.read_i32()?, MAX_NODES, "node_count")?;
            let string_size = parse_non_neg_capped(r.read_i32()?, MAX_STRING_BYTES, "string_size")?;
            let nodes_bytes = node_count
                .checked_mul(V21_NODE_BYTES)
                .context("nodes byte size overflow")?;
            let total_tt = nodes_bytes
                .checked_add(string_size)
                .context("typetree size overflow")?;
            let _tt_data = r.take(total_tt)?;
            let dep_count = parse_non_neg_capped(r.read_i32()?, MAX_TYPES, "type_dependencies")?;
            r.take(
                dep_count
                    .checked_mul(4)
                    .context("dependency size overflow")?,
            )?;
        }
        types.push(TypeEntry { class_id });
    }

    let obj_count = parse_non_neg_capped(r.read_i32()?, MAX_OBJECTS, "object_count")?;
    r.align4()?;
    ensure!(r.pos <= meta_end, "metadata read exceeded metadata_size");

    let mut out = Vec::with_capacity(obj_count);
    for _ in 0..obj_count {
        r.align4()?;
        let path_id = r.read_i64()?;
        let rel_offset = r.read_u32()? as usize;
        let size = r.read_u32()? as usize;
        let type_idx = r.read_i32()?;

        ensure!(type_idx >= 0, "negative type index: {type_idx}");
        let idx = type_idx as usize;
        ensure!(
            idx < types.len(),
            "type index {idx} out of range (len {})",
            types.len()
        );
        let class_id = types[idx].class_id;

        let abs_offset = data_offset
            .checked_add(rel_offset)
            .context("object offset overflow")?;
        let end_offset = abs_offset
            .checked_add(size)
            .context("object range overflow")?;
        ensure!(
            end_offset <= file_size,
            "object range [{abs_offset}..{end_offset}) exceeds file_size ({file_size})"
        );

        out.push(ObjectInfo {
            path_id,
            class_id,
            offset: abs_offset,
            size,
        });
    }

    ensure!(r.pos <= data_offset, "object table overlaps data");
    let mut ids = std::collections::HashSet::new();
    ensure!(
        out.iter().all(|o| ids.insert(o.path_id)),
        "duplicate path IDs"
    );
    Ok((out, r.pos, data_offset, big_endian))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn build_synthetic_v21(
        big_endian: bool,
        typetree: bool,
        type_idx_override: Option<i32>,
    ) -> Vec<u8> {
        let mut meta: Vec<u8> = Vec::new();
        meta.push(if big_endian { 1 } else { 0 });
        meta.extend_from_slice(&[0, 0, 0]); // 3 reserved
        meta.extend_from_slice(b"2022.3.10f1\0"); // engine version NUL-terminated

        let push_i16 = |buf: &mut Vec<u8>, v: i16| {
            buf.extend_from_slice(&if big_endian {
                v.to_be_bytes()
            } else {
                v.to_le_bytes()
            });
        };
        let push_i32 = |buf: &mut Vec<u8>, v: i32| {
            buf.extend_from_slice(&if big_endian {
                v.to_be_bytes()
            } else {
                v.to_le_bytes()
            });
        };
        let push_u32 = |buf: &mut Vec<u8>, v: u32| {
            buf.extend_from_slice(&if big_endian {
                v.to_be_bytes()
            } else {
                v.to_le_bytes()
            });
        };
        let push_i64 = |buf: &mut Vec<u8>, v: i64| {
            buf.extend_from_slice(&if big_endian {
                v.to_be_bytes()
            } else {
                v.to_le_bytes()
            });
        };

        push_i32(&mut meta, 19); // platform
        meta.push(if typetree { 1 } else { 0 });
        push_i32(&mut meta, 2); // type_count = 2

        // Type 0: GameObject (class_id = 1)
        push_i32(&mut meta, 1);
        meta.push(0); // stripped
        push_i16(&mut meta, -1); // script_index
        meta.extend_from_slice(&[0xAA; 16]); // old_hash
        if typetree {
            push_i32(&mut meta, 0);
            push_i32(&mut meta, 0);
            push_i32(&mut meta, 0);
        }

        // Type 1: MonoBehaviour (class_id = 114)
        push_i32(&mut meta, 114);
        meta.push(0); // stripped
        push_i16(&mut meta, 0); // script_index
        meta.extend_from_slice(&[0xBB; 16]); // script_hash (16 bytes for class 114)
        meta.extend_from_slice(&[0xCC; 16]); // old_hash
        if typetree {
            push_i32(&mut meta, 1); // 1 node * 32 bytes
            push_i32(&mut meta, 4); // 4 string bytes
            meta.extend_from_slice(&[0x11; 32]);
            meta.extend_from_slice(b"test");
            push_i32(&mut meta, 0);
        }

        // Object count = 2
        push_i32(&mut meta, 2);
        while meta.len() % 4 != 0 {
            meta.push(0);
        }

        // Object 0: negative path_id, type_idx = 1 (MonoBehaviour), rel_offset = 0, size = 12
        push_i64(&mut meta, -42_i64);
        push_u32(&mut meta, 0);
        push_u32(&mut meta, 12);
        push_i32(&mut meta, type_idx_override.unwrap_or(1));

        // Object 1: positive path_id, type_idx = 0 (GameObject), rel_offset = 12, size = 8
        push_i64(&mut meta, 999_i64);
        push_u32(&mut meta, 12);
        push_u32(&mut meta, 8);
        push_i32(&mut meta, 0);

        let metadata_size = meta.len() as u32;
        let data_offset = (16 + meta.len() + 2) as u32; // +2 padding before data
        let data_payload = vec![0x5A_u8; 20];
        let file_size = data_offset + data_payload.len() as u32;

        let mut out = Vec::new();
        out.extend_from_slice(&metadata_size.to_be_bytes());
        out.extend_from_slice(&file_size.to_be_bytes());
        out.extend_from_slice(&21_u32.to_be_bytes());
        out.extend_from_slice(&data_offset.to_be_bytes());
        out.extend_from_slice(&meta);
        out.extend_from_slice(&[0, 0]);
        out.extend_from_slice(&data_payload);
        out
    }

    #[test]
    fn synthetic_v21_no_typetree_le_and_be() {
        for be in [false, true] {
            let bytes = build_synthetic_v21(be, false, None);
            let objs = objects(&bytes).expect("valid v21 no typetree should parse");
            assert_eq!(objs.len(), 2);
            assert_eq!(
                objs[0],
                ObjectInfo {
                    path_id: -42,
                    class_id: 114,
                    offset: objs[0].offset,
                    size: 12,
                }
            );
            assert!(objs[0].offset + objs[0].size <= bytes.len());
            assert_eq!(objs[1].path_id, 999);
            assert_eq!(objs[1].class_id, 1);
            assert_eq!(objs[1].offset, objs[0].offset + 12);
            assert_eq!(objs[1].size, 8);
            assert!(objs[1].offset + objs[1].size <= bytes.len());
        }
    }

    #[test]
    fn typetree_dependencies_are_consumed() {
        for be in [false, true] {
            assert_eq!(
                objects(&build_synthetic_v21(be, true, None)).unwrap().len(),
                2
            );
        }
    }
    #[test]
    fn malformed_type_index_is_rejected() {
        let out_of_bounds = build_synthetic_v21(false, false, Some(5));
        assert!(objects(&out_of_bounds).is_err());

        let negative_idx = build_synthetic_v21(true, false, Some(-1));
        assert!(objects(&negative_idx).is_err());
    }
}
