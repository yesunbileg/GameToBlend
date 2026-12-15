use anyhow::{ensure, Context, Result};

fn read_ext_len(input: &[u8], pos: &mut usize, base: usize) -> Result<usize> {
    let mut len = base;
    if base == 15 {
        loop {
            let &b = input
                .get(*pos)
                .context("unexpected end of input in length extension")?;
            *pos += 1;
            len = len.checked_add(b as usize).context("length overflow")?;
            if b != 255 {
                break;
            }
        }
    }
    Ok(len)
}

pub fn decompress(input: &[u8], expected: usize, max: usize) -> Result<Vec<u8>> {
    ensure!(expected <= max, "expected length exceeds max cap");
    let mut out = Vec::with_capacity(expected.min(max).min(65536));
    let mut pos = 0usize;

    while pos < input.len() {
        let token = input[pos];
        pos += 1;

        let lit_base = (token >> 4) as usize;
        let match_base = (token & 0x0F) as usize;
        let lit_len = read_ext_len(input, &mut pos, lit_base)?;

        let lit_end = pos
            .checked_add(lit_len)
            .context("literal length overflow")?;
        let lit_slice = input.get(pos..lit_end).context("truncated literal bytes")?;
        pos = lit_end;

        let after_lit = out
            .len()
            .checked_add(lit_len)
            .context("output length overflow")?;
        ensure!(after_lit <= expected, "output exceeds expected length");
        ensure!(after_lit <= max, "output exceeds max length");
        out.extend_from_slice(lit_slice);

        if pos == input.len() {
            break;
        }

        let off_bytes = input
            .get(pos..pos.checked_add(2).context("offset overflow")?)
            .context("truncated match offset")?;
        pos += 2;
        let offset = u16::from_le_bytes([off_bytes[0], off_bytes[1]]) as usize;
        ensure!(offset > 0, "invalid zero match offset");
        ensure!(offset <= out.len(), "match offset out of bounds");

        let ext_match = read_ext_len(input, &mut pos, match_base)?;
        let match_len = ext_match.checked_add(4).context("match length overflow")?;

        let after_match = out
            .len()
            .checked_add(match_len)
            .context("output length overflow")?;
        ensure!(after_match <= expected, "output exceeds expected length");
        ensure!(after_match <= max, "output exceeds max length");

        for _ in 0..match_len {
            let src_idx = out.len() - offset;
            let byte = out[src_idx];
            out.push(byte);
        }
    }

    ensure!(out.len() == expected, "decompressed length mismatch");
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn literal_only_block() {
        let data = b"hello lz4";
        let mut input = Vec::new();
        input.push((data.len() as u8) << 4);
        input.extend_from_slice(data);
        let out = decompress(&input, data.len(), 64).unwrap();
        assert_eq!(out, data);
    }

    #[test]
    fn overlapping_match_rle_and_partial() {
        // Token 0x10: 1 literal ('a'), offset = 1 (LE: 0x01, 0x00), match_base = 0 => match_len = 4 -> total 5 'a's
        let input = [0x10u8, b'a', 0x01, 0x00];
        let out = decompress(&input, 5, 16).unwrap();
        assert_eq!(out, b"aaaaa");

        // Token 0x21: 2 literals ("ab"), offset = 2 (LE: 0x02, 0x00), match_base = 1 => match_len = 5 -> "ab" repeated 3.5 times = 7 bytes
        let input2 = [0x21u8, b'a', b'b', 0x02, 0x00];
        let out2 = decompress(&input2, 7, 16).unwrap();
        assert_eq!(out2, b"abababa");
    }

    #[test]
    fn extended_lengths_and_exact_bounds() {
        let mut lits = vec![b'x'; 270]; // 15 + 255 = 270 -> token high 15, ext byte 255, ext byte 0
        lits[0] = b'z';
        let mut input = vec![0xF0u8, 255, 0];
        input.extend_from_slice(&lits);
        let out = decompress(&input, 270, 270).unwrap();
        assert_eq!(out, lits);
    }

    #[test]
    fn malformed_zero_and_oob_offset() {
        assert!(decompress(&[0x10, b'a', 0x00, 0x00], 5, 16).is_err());
        assert!(decompress(&[0x10, b'a', 0x02, 0x00], 5, 16).is_err());
    }

    #[test]
    fn malformed_truncation_and_cap() {
        // Truncated literal
        assert!(decompress(&[0x30, b'a', b'b'], 3, 16).is_err());
        // Truncated offset
        assert!(decompress(&[0x10, b'a', 0x01], 5, 16).is_err());
        // Truncated ext length
        assert!(decompress(&[0xF0, 255], 270, 300).is_err());
        // Exceeds cap
        assert!(decompress(&[0x10, b'a', 0x01, 0x00], 5, 4).is_err());
        // Expected mismatch
        assert!(decompress(&[0x10, b'a'], 2, 16).is_err());
    }
}
