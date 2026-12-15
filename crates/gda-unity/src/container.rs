use anyhow::{bail, ensure, Context, Result};
use std::convert::TryInto;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Entry {
    pub path: String,
    pub file_id: i32,
    pub path_id: i64,
    pub preload_index: i32,
    pub preload_size: i32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct PPtr {
    file_id: i32,
    path_id: i64,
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

    fn read_i32(&mut self) -> Result<i32> {
        let bytes: [u8; 4] = self
            .buf
            .get(self.pos..self.pos + 4)
            .context("unexpected EOF while reading i32")?
            .try_into()
            .unwrap();
        self.pos += 4;
        Ok(i32::from_le_bytes(bytes))
    }

    fn read_i64(&mut self) -> Result<i64> {
        let bytes: [u8; 8] = self
            .buf
            .get(self.pos..self.pos + 8)
            .context("unexpected EOF while reading i64")?
            .try_into()
            .unwrap();
        self.pos += 8;
        Ok(i64::from_le_bytes(bytes))
    }

    fn read_pptr(&mut self) -> Result<PPtr> {
        let file_id = self.read_i32()?;
        let path_id = self.read_i64()?;
        Ok(PPtr { file_id, path_id })
    }

    fn align4(&mut self) -> Result<()> {
        let rem = self.pos % 4;
        if rem != 0 {
            let pad = 4 - rem;
            ensure!(
                self.remaining() >= pad,
                "unexpected EOF during 4-byte alignment"
            );
            self.pos += pad;
        }
        Ok(())
    }

    fn read_aligned_string(&mut self, max_len: usize) -> Result<String> {
        let len_i32 = self.read_i32()?;
        if len_i32 < 0 {
            bail!("negative string length: {len_i32}");
        }
        let len = len_i32 as usize;
        ensure!(
            len <= max_len,
            "string length {len} exceeds bound {max_len}"
        );
        ensure!(
            self.remaining() >= len,
            "unexpected EOF while reading string bytes"
        );

        let slice = &self.buf[self.pos..self.pos + len];
        let s = std::str::from_utf8(slice)
            .context("invalid UTF-8 in aligned string")?
            .to_owned();
        self.pos += len;
        self.align4()?;
        Ok(s)
    }

    fn read_count(&mut self, item_min_bytes: usize, label: &str) -> Result<usize> {
        let count_i32 = self.read_i32()?;
        if count_i32 < 0 {
            bail!("negative {label} count: {count_i32}");
        }
        let count = count_i32 as usize;
        let max_possible = if item_min_bytes == 0 {
            self.remaining()
        } else {
            self.remaining() / item_min_bytes
        };
        ensure!(
            count <= max_possible,
            "{label} count {count} exceeds remaining buffer capacity (max {max_possible})"
        );
        Ok(count)
    }
}

pub fn entries(raw: &[u8]) -> Result<Vec<Entry>> {
    let mut r = Reader::new(raw);

    let max_str_len = raw.len();
    let _name = r
        .read_aligned_string(max_str_len)
        .context("failed to read AssetBundle m_Name")?;

    // Each PPtr is 4 (fileID) + 8 (pathID) = 12 bytes.
    let preload_count = r.read_count(12, "preload")?;
    let mut preload = Vec::with_capacity(preload_count);
    for _ in 0..preload_count {
        preload.push(r.read_pptr()?);
    }

    // Each container entry has at least 4 bytes (string len) + 4 (preloadIndex) + 4 (preloadSize) + 12 (PPtr) = 24 bytes.
    let container_count = r.read_count(24, "container")?;
    let mut out = Vec::with_capacity(container_count);

    for _ in 0..container_count {
        let max_path_len = r.remaining();
        let path = r
            .read_aligned_string(max_path_len)
            .context("failed to read container asset path")?;
        let preload_index = r
            .read_i32()
            .context("failed to read AssetInfo preloadIndex")?;
        let preload_size = r
            .read_i32()
            .context("failed to read AssetInfo preloadSize")?;
        let asset = r
            .read_pptr()
            .context("failed to read AssetInfo asset PPtr")?;

        out.push(Entry {
            path,
            file_id: asset.file_id,
            path_id: asset.path_id,
            preload_index,
            preload_size,
        });
    }

    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn push_i32(buf: &mut Vec<u8>, v: i32) {
        buf.extend_from_slice(&v.to_le_bytes());
    }

    fn push_i64(buf: &mut Vec<u8>, v: i64) {
        buf.extend_from_slice(&v.to_le_bytes());
    }

    fn push_aligned_str(buf: &mut Vec<u8>, s: &str) {
        push_i32(buf, s.len() as i32);
        buf.extend_from_slice(s.as_bytes());
        while buf.len() % 4 != 0 {
            buf.push(0);
        }
    }

    fn push_pptr(buf: &mut Vec<u8>, file_id: i32, path_id: i64) {
        push_i32(buf, file_id);
        push_i64(buf, path_id);
    }

    #[test]
    fn parses_valid_assetbundle_header_and_container() {
        let mut raw = Vec::new();

        // m_Name: "CAB-test" (8 bytes -> already 4-byte aligned)
        push_aligned_str(&mut raw, "CAB-test");

        // preload count = 2
        push_i32(&mut raw, 2);
        push_pptr(&mut raw, 0, 1001);
        push_pptr(&mut raw, 1, 2002);

        // container count = 2
        push_i32(&mut raw, 2);

        // entry 1: path "assets/prefabs/player.prefab" (31 bytes -> +1 pad byte to 32)
        push_aligned_str(&mut raw, "assets/prefabs/player.prefab");
        push_i32(&mut raw, 0); // preloadIndex
        push_i32(&mut raw, 512); // preloadSize
        push_pptr(&mut raw, 0, 90001);

        // entry 2: path "assets/a.mat" (12 bytes -> 0 pad bytes)
        push_aligned_str(&mut raw, "assets/a.mat");
        push_i32(&mut raw, 1); // preloadIndex
        push_i32(&mut raw, 128); // preloadSize
        push_pptr(&mut raw, -1, 90002);

        let res = entries(&raw).expect("expected valid parse");
        assert_eq!(
            res,
            vec![
                Entry {
                    path: "assets/prefabs/player.prefab".to_owned(),
                    file_id: 0,
                    path_id: 90001,
                    preload_index: 0,
                    preload_size: 512,
                },
                Entry {
                    path: "assets/a.mat".to_owned(),
                    file_id: -1,
                    path_id: 90002,
                    preload_index: 1,
                    preload_size: 128,
                },
            ]
        );
    }

    #[test]
    fn parses_empty_preload_and_empty_container() {
        let mut raw = Vec::new();
        push_aligned_str(&mut raw, "empty"); // 5 bytes + 3 pad bytes
        push_i32(&mut raw, 0);
        push_i32(&mut raw, 0);

        let res = entries(&raw).expect("expected empty entries");
        assert!(res.is_empty());
    }

    #[test]
    fn rejects_inflated_preload_count_without_oom() {
        let mut raw = Vec::new();
        push_aligned_str(&mut raw, "test");
        push_i32(&mut raw, i32::MAX);
        let err = entries(&raw).unwrap_err();
        assert!(err.to_string().contains("preload count"));
    }

    #[test]
    fn rejects_inflated_container_count() {
        let mut raw = Vec::new();
        push_aligned_str(&mut raw, "test");
        push_i32(&mut raw, 0);
        push_i32(&mut raw, 50_000_000);
        let err = entries(&raw).unwrap_err();
        assert!(err.to_string().contains("container count"));
    }

    #[test]
    fn rejects_negative_counts_and_lengths() {
        let mut raw = Vec::new();
        push_i32(&mut raw, -1);
        assert!(entries(&raw).is_err());

        let mut raw2 = Vec::new();
        push_aligned_str(&mut raw2, "ok");
        push_i32(&mut raw2, -2);
        assert!(entries(&raw2).is_err());
    }

    #[test]
    fn rejects_truncated_alignment_padding_and_invalid_utf8() {
        // String length 1 followed by 0 padding bytes (needs 3 pad bytes)
        let mut bad_pad = Vec::new();
        push_i32(&mut bad_pad, 1);
        bad_pad.push(b'a');
        assert!(entries(&bad_pad).is_err());

        // Invalid UTF-8 in name
        let mut bad_utf8 = Vec::new();
        push_i32(&mut bad_utf8, 4);
        bad_utf8.extend_from_slice(&[0xff, 0xfe, 0xfd, 0xfc]);
        assert!(entries(&bad_utf8).is_err());
    }
}
