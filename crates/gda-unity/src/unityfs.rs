use anyhow::{bail, ensure, Context, Result};

const FLAG_COMP_MASK: u32 = 0x3F;
const FLAG_INFO_COMBINED: u32 = 0x40;
const FLAG_INFO_AT_END: u32 = 0x80;
const FLAG_PAD_0X200: u32 = 0x200;
const KNOWN_FLAG_MASK: u32 =
    FLAG_COMP_MASK | FLAG_INFO_COMBINED | FLAG_INFO_AT_END | FLAG_PAD_0X200;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Node {
    pub path: String,
    pub offset: usize,
    pub size: usize,
    pub flags: u32,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Archive {
    pub nodes: Vec<Node>,
    pub data: Vec<u8>,
}

struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn new(buf: &'a [u8]) -> Self {
        Self { buf, pos: 0 }
    }

    fn take(&mut self, len: usize) -> Result<&'a [u8]> {
        let end = self
            .pos
            .checked_add(len)
            .context("reader offset overflow")?;
        ensure!(end <= self.buf.len(), "unexpected end of buffer");
        let slice = &self.buf[self.pos..end];
        self.pos = end;
        Ok(slice)
    }

    fn u16_be(&mut self) -> Result<u16> {
        let b = self.take(2)?;
        Ok(u16::from_be_bytes([b[0], b[1]]))
    }

    fn u32_be(&mut self) -> Result<u32> {
        let b = self.take(4)?;
        Ok(u32::from_be_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn u64_be(&mut self) -> Result<u64> {
        let b = self.take(8)?;
        Ok(u64::from_be_bytes([
            b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],
        ]))
    }

    fn cstr(&mut self) -> Result<String> {
        let rel = self.buf[self.pos..]
            .iter()
            .position(|&c| c == 0)
            .context("missing NUL terminator")?;
        let end = self.pos.checked_add(rel).context("string end overflow")?;
        let s = std::str::from_utf8(&self.buf[self.pos..end]).context("invalid UTF-8 string")?;
        self.pos = end.checked_add(1).context("string advance overflow")?;
        Ok(s.to_owned())
    }

    fn align_to(&mut self, align: usize) -> Result<()> {
        ensure!(align > 0 && align.is_power_of_two(), "invalid alignment");
        let rem = self.pos % align;
        if rem != 0 {
            let pad = align - rem;
            let next = self.pos.checked_add(pad).context("alignment overflow")?;
            ensure!(next <= self.buf.len(), "alignment exceeds buffer");
            self.pos = next;
        }
        Ok(())
    }
}

fn decompress_block(slice: &[u8], comp_mode: u32, expected: usize, max: usize) -> Result<Vec<u8>> {
    ensure!(expected <= max, "block size exceeds max cap");
    match comp_mode {
        0 => {
            ensure!(
                slice.len() == expected,
                "uncompressed block length mismatch"
            );
            Ok(slice.to_vec())
        }
        1 => crate::lzma::decompress(slice, expected, max),
        2 | 3 => crate::lz4::decompress(slice, expected, max),
        other => bail!("unsupported compression mode: {other}"),
    }
}

pub fn parse(input: &[u8], max: usize) -> Result<Archive> {
    ensure!(input.len() <= max, "input exceeds max cap");
    let mut r = Reader::new(input);

    let sig = r.cstr()?;
    ensure!(sig == "UnityFS", "invalid signature: {sig}");

    let version = r.u32_be()?;
    ensure!(version == 7, "unsupported UnityFS version: {version}");

    let _player = r.cstr()?;
    let _engine = r.cstr()?;

    let total_size = usize::try_from(r.u64_be()?).context("archive size exceeds usize")?;
    ensure!(total_size <= max, "archive size exceeds max cap");
    ensure!(
        total_size == input.len(),
        "declared archive size exceeds input"
    );

    let comp_meta_size = usize::try_from(r.u32_be()?).context("compressed meta size overflow")?;
    let uncomp_meta_size =
        usize::try_from(r.u32_be()?).context("uncompressed meta size overflow")?;
    ensure!(
        comp_meta_size <= max && uncomp_meta_size <= max,
        "metadata size exceeds max cap"
    );

    let flags = r.u32_be()?;
    ensure!(
        (flags & !KNOWN_FLAG_MASK) == 0,
        "unsupported or encrypted archive flags: {flags:#x}"
    );
    ensure!(
        (flags & FLAG_INFO_COMBINED) != 0,
        "non-combined block/directory info unsupported"
    );

    let meta_comp_mode = flags & FLAG_COMP_MASK;
    ensure!(
        matches!(meta_comp_mode, 0 | 1 | 2 | 3),
        "unsupported metadata compression mode: {meta_comp_mode}"
    );

    r.align_to(16)?;

    let (meta_bytes, blocks_stream_start) = if (flags & FLAG_INFO_AT_END) != 0 {
        let meta_start = input
            .len()
            .checked_sub(comp_meta_size)
            .context("info-at-end underflow")?;
        ensure!(meta_start >= r.pos, "info-at-end overlaps header");
        (&input[meta_start..], r.pos)
    } else {
        let meta_slice = r.take(comp_meta_size)?;
        if (flags & FLAG_PAD_0X200) != 0 {
            r.align_to(16)?;
        }
        let after_meta = r.pos;
        (meta_slice, after_meta)
    };

    let info_raw = decompress_block(meta_bytes, meta_comp_mode, uncomp_meta_size, max)?;
    let mut ir = Reader::new(&info_raw);
    let _hash = ir.take(16)?;

    let block_count = usize::try_from(ir.u32_be()?).context("block count overflow")?;
    let mut blocks = Vec::with_capacity(block_count.min(1024));
    for _ in 0..block_count {
        let uncomp = usize::try_from(ir.u32_be()?).context("block uncomp overflow")?;
        let comp = usize::try_from(ir.u32_be()?).context("block comp overflow")?;
        let bflags = ir.u16_be()?;
        ensure!(uncomp <= max && comp <= max, "block size exceeds max cap");
        blocks.push((uncomp, comp, bflags));
    }

    let mut total_uncomp: usize = 0;
    for &(uncomp, _, _) in &blocks {
        total_uncomp = total_uncomp
            .checked_add(uncomp)
            .context("total decompressed size overflow")?;
        ensure!(total_uncomp <= max, "decompressed data exceeds max cap");
    }

    let mut data = Vec::with_capacity(total_uncomp);
    let mut bpos = blocks_stream_start;
    for (uncomp, comp, bflags) in blocks {
        let bend = bpos
            .checked_add(comp)
            .context("block stream offset overflow")?;
        ensure!(bend <= input.len(), "block extends past input end");
        if (flags & FLAG_INFO_AT_END) != 0 {
            let info_start = input.len() - comp_meta_size;
            ensure!(bend <= info_start, "block overlaps trailing info");
        }
        let bslice = &input[bpos..bend];
        bpos = bend;
        let bmode = u32::from(bflags & 0x3F);
        let mut out = decompress_block(bslice, bmode, uncomp, max)?;
        data.append(&mut out);
    }

    let node_count = usize::try_from(ir.u32_be()?).context("node count overflow")?;
    let mut nodes = Vec::with_capacity(node_count.min(1024));
    for _ in 0..node_count {
        let noff_u64 = ir.u64_be()?;
        let nsize_u64 = ir.u64_be()?;
        let nflags = ir.u32_be()?;
        let path = ir.cstr()?;

        let offset = usize::try_from(noff_u64).context("node offset exceeds usize")?;
        let size = usize::try_from(nsize_u64).context("node size exceeds usize")?;
        let end = offset.checked_add(size).context("node range overflow")?;
        ensure!(end <= data.len(), "node range out of decompressed bounds");

        nodes.push(Node {
            path,
            offset,
            size,
            flags: nflags,
        });
    }

    let expected_end = if flags & FLAG_INFO_AT_END != 0 {
        input.len() - comp_meta_size
    } else {
        input.len()
    };
    ensure!(bpos == expected_end, "unexpected trailing block bytes");
    Ok(Archive { nodes, data })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn build_v7_uncompressed(payload: &[u8], node_path: &str, flags: u32) -> Vec<u8> {
        let mut info = Vec::new();
        info.extend_from_slice(&[0u8; 16]);
        info.extend_from_slice(&1u32.to_be_bytes());
        info.extend_from_slice(&(payload.len() as u32).to_be_bytes());
        info.extend_from_slice(&(payload.len() as u32).to_be_bytes());
        info.extend_from_slice(&0u16.to_be_bytes());
        info.extend_from_slice(&1u32.to_be_bytes());
        info.extend_from_slice(&0u64.to_be_bytes());
        info.extend_from_slice(&(payload.len() as u64).to_be_bytes());
        info.extend_from_slice(&4u32.to_be_bytes());
        info.extend_from_slice(node_path.as_bytes());
        info.push(0);

        let mut header = Vec::new();
        header.extend_from_slice(b"UnityFS\0");
        header.extend_from_slice(&7u32.to_be_bytes());
        header.extend_from_slice(b"5.x.x\0");
        header.extend_from_slice(b"2022.3.0f1\0");
        while header.len() % 16 != 0 {
            header.push(0);
        }
        let header_len_placeholder_pos = header.len();
        let mut body = Vec::new();
        if (flags & FLAG_INFO_AT_END) != 0 {
            body.extend_from_slice(payload);
            body.extend_from_slice(&info);
        } else {
            body.extend_from_slice(&info);
            let align = if (flags & FLAG_PAD_0X200) != 0 { 16 } else { 1 };
            while (header.len() + body.len()) % align != 0 {
                body.push(0);
            }
            body.extend_from_slice(payload);
        }
        let total_len = (header.len() + body.len()) as u64;
        let _ = header_len_placeholder_pos;

        let mut full_header = Vec::new();
        full_header.extend_from_slice(b"UnityFS\0");
        full_header.extend_from_slice(&7u32.to_be_bytes());
        full_header.extend_from_slice(b"5.x.x\0");
        full_header.extend_from_slice(b"2022.3.0f1\0");
        full_header.extend_from_slice(&total_len.to_be_bytes());
        full_header.extend_from_slice(&(info.len() as u32).to_be_bytes());
        full_header.extend_from_slice(&(info.len() as u32).to_be_bytes());
        full_header.extend_from_slice(&flags.to_be_bytes());
        while full_header.len() % 16 != 0 {
            full_header.push(0);
        }

        let mut out = full_header;
        if (flags & FLAG_INFO_AT_END) != 0 {
            out.extend_from_slice(payload);
            out.extend_from_slice(&info);
        } else {
            out.extend_from_slice(&info);
            let align = if (flags & FLAG_PAD_0X200) != 0 { 16 } else { 1 };
            while out.len() % align != 0 {
                out.push(0);
            }
            out.extend_from_slice(payload);
        }
        let actual_len = out.len() as u64;
        let pos = 12 + b"5.x.x\0".len() + b"2022.3.0f1\0".len();
        out[pos..pos + 8].copy_from_slice(&actual_len.to_be_bytes());
        out
    }

    #[test]
    fn parses_synthetic_v7_uncompressed_archive() {
        let payload = b"hello unityfs v7";
        let archive_bytes = build_v7_uncompressed(payload, "CAB-test", FLAG_INFO_COMBINED);
        let parsed = parse(&archive_bytes, 1024 * 1024).expect("valid archive should parse");
        assert_eq!(parsed.data, payload);
        assert_eq!(parsed.nodes.len(), 1);
        assert_eq!(parsed.nodes[0].path, "CAB-test");
        assert_eq!(parsed.nodes[0].offset, 0);
        assert_eq!(parsed.nodes[0].size, payload.len());
        assert_eq!(parsed.nodes[0].flags, 4);
    }

    #[test]
    fn rejects_bad_bounds_and_caps() {
        let payload = b"12345678";
        let mut archive_bytes = build_v7_uncompressed(payload, "CAB-bad", FLAG_INFO_COMBINED);
        let len = archive_bytes.len();
        // Set node size past decompressed data length
        let bad_size = 999u64.to_be_bytes();
        // Locate node size field near end of info block
        if let Some(pos) = archive_bytes[..len]
            .windows(8)
            .position(|w| w == 8u64.to_be_bytes())
        {
            archive_bytes[pos..pos + 8].copy_from_slice(&bad_size);
        }
        assert!(parse(&archive_bytes, 1024 * 1024).is_err());

        let valid = build_v7_uncompressed(payload, "CAB-ok", FLAG_INFO_COMBINED);
        assert!(parse(&valid, 10).is_err());
        assert!(parse(&valid[..valid.len() - 1], 1024).is_err());
    }
}
