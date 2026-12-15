use anyhow::{bail, ensure, Context, Result};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct External {
    pub file_id: i32,
    pub guid: [u8; 16],
    pub kind: i32,
    pub path: String,
}

pub fn externals(
    input: &[u8],
    object_table_end: usize,
    data_offset: usize,
    big_endian: bool,
) -> Result<Vec<External>> {
    ensure!(
        data_offset <= input.len(),
        "data_offset out of input bounds"
    );
    ensure!(
        object_table_end <= data_offset,
        "object_table_end exceeds data_offset"
    );

    let limit = data_offset;
    let mut cursor = object_table_end;

    let script_count =
        read_i32(input, &mut cursor, limit, big_endian).context("failed reading script_count")?;
    if script_count < 0 {
        bail!("negative script_count: {script_count}");
    }
    let script_count = usize::try_from(script_count).context("script_count overflow")?;

    for idx in 0..script_count {
        let _local_file_index = read_i32(input, &mut cursor, limit, big_endian)
            .with_context(|| format!("failed reading script[{idx}] local file index"))?;
        cursor = align_up(cursor, 4, limit)
            .with_context(|| format!("failed aligning cursor after script[{idx}] file index"))?;
        let _local_path_id = read_i64(input, &mut cursor, limit, big_endian)
            .with_context(|| format!("failed reading script[{idx}] local path ID"))?;
    }

    let external_count =
        read_i32(input, &mut cursor, limit, big_endian).context("failed reading external_count")?;
    if external_count < 0 {
        bail!("negative external_count: {external_count}");
    }
    let external_count = usize::try_from(external_count).context("external_count overflow")?;

    ensure!(
        external_count <= limit.saturating_sub(cursor) / 22,
        "external count exceeds remaining metadata"
    );
    let mut out = Vec::with_capacity(external_count.min(1024));
    for idx in 0..external_count {
        let file_id_num = idx
            .checked_add(1)
            .context("external 1-based file_id overflow")?;
        let file_id = i32::try_from(file_id_num).context("external file_id exceeds i32::MAX")?;

        let _temp_string = read_cstring(input, &mut cursor, limit)
            .with_context(|| format!("failed reading external[{idx}] temp string"))?;
        let guid = read_guid(input, &mut cursor, limit)
            .with_context(|| format!("failed reading external[{idx}] guid"))?;
        let kind = read_i32(input, &mut cursor, limit, big_endian)
            .with_context(|| format!("failed reading external[{idx}] type"))?;
        let path = read_cstring(input, &mut cursor, limit)
            .with_context(|| format!("failed reading external[{idx}] path"))?;

        out.push(External {
            file_id,
            guid,
            kind,
            path,
        });
    }

    Ok(out)
}

fn align_up(pos: usize, align: usize, limit: usize) -> Result<usize> {
    ensure!(align > 0 && align.is_power_of_two(), "invalid alignment");
    let rem = pos % align;
    let aligned = if rem == 0 {
        pos
    } else {
        pos.checked_add(align - rem)
            .context("cursor alignment overflow")?
    };
    ensure!(aligned <= limit, "aligned cursor out of bounds");
    Ok(aligned)
}

fn take_bytes<'a>(
    input: &'a [u8],
    cursor: &mut usize,
    len: usize,
    limit: usize,
) -> Result<&'a [u8]> {
    let end = cursor
        .checked_add(len)
        .context("cursor addition overflow")?;
    ensure!(
        end <= limit,
        "unexpected end of metadata before data_offset"
    );
    let slice = &input[*cursor..end];
    *cursor = end;
    Ok(slice)
}

fn read_i32(input: &[u8], cursor: &mut usize, limit: usize, big_endian: bool) -> Result<i32> {
    let bytes = take_bytes(input, cursor, 4, limit)?;
    let arr: [u8; 4] = bytes.try_into().expect("slice length is 4");
    Ok(if big_endian {
        i32::from_be_bytes(arr)
    } else {
        i32::from_le_bytes(arr)
    })
}

fn read_i64(input: &[u8], cursor: &mut usize, limit: usize, big_endian: bool) -> Result<i64> {
    let bytes = take_bytes(input, cursor, 8, limit)?;
    let arr: [u8; 8] = bytes.try_into().expect("slice length is 8");
    Ok(if big_endian {
        i64::from_be_bytes(arr)
    } else {
        i64::from_le_bytes(arr)
    })
}

fn read_guid(input: &[u8], cursor: &mut usize, limit: usize) -> Result<[u8; 16]> {
    let bytes = take_bytes(input, cursor, 16, limit)?;
    Ok(bytes.try_into().expect("slice length is 16"))
}

fn read_cstring(input: &[u8], cursor: &mut usize, limit: usize) -> Result<String> {
    let start = *cursor;
    let mut nul_pos = None;
    let mut i = start;
    while i < limit {
        if input[i] == 0 {
            nul_pos = Some(i);
            break;
        }
        i += 1;
    }
    let nul_idx = nul_pos.context("unterminated NUL string in metadata")?;
    let str_bytes = &input[start..nul_idx];
    *cursor = nul_idx + 1;
    let s = std::str::from_utf8(str_bytes).context("invalid UTF-8 in metadata string")?;
    Ok(s.to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn push_i32(buf: &mut Vec<u8>, v: i32, be: bool) {
        if be {
            buf.extend_from_slice(&v.to_be_bytes());
        } else {
            buf.extend_from_slice(&v.to_le_bytes());
        }
    }

    fn push_i64(buf: &mut Vec<u8>, v: i64, be: bool) {
        if be {
            buf.extend_from_slice(&v.to_be_bytes());
        } else {
            buf.extend_from_slice(&v.to_le_bytes());
        }
    }

    fn push_cstr(buf: &mut Vec<u8>, s: &str) {
        buf.extend_from_slice(s.as_bytes());
        buf.push(0);
    }

    #[test]
    fn parses_scripts_alignment_and_one_based_externals_little_endian() {
        let be = false;
        let mut buf = vec![0xAA; 17]; // prefix before object_table_end = 17
        let object_table_end = buf.len();

        // 2 script entries
        push_i32(&mut buf, 2, be);
        // script 0: file_idx = 0 (at offset 21..25), align 4 -> 28, path_id = -42
        push_i32(&mut buf, 0, be);
        buf.resize(28, 0x00);
        push_i64(&mut buf, -42, be);
        // script 1: file_idx = 3 (at offset 36..40), already aligned to 4 -> 40, path_id = 9001
        push_i32(&mut buf, 3, be);
        push_i64(&mut buf, 9001, be);

        // 2 external entries
        push_i32(&mut buf, 2, be);

        let guid1: [u8; 16] = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16];
        push_cstr(&mut buf, "temp/asset1");
        buf.extend_from_slice(&guid1);
        push_i32(&mut buf, 0, be);
        push_cstr(&mut buf, "archive:/CAB-111/CAB-111.resource");

        let guid2: [u8; 16] = [0xFF; 16];
        push_cstr(&mut buf, "");
        buf.extend_from_slice(&guid2);
        push_i32(&mut buf, 5, be);
        push_cstr(&mut buf, "library/unity default resources");

        let meta_end = buf.len();
        // Trailing payload past data_offset must not be read
        buf.extend_from_slice(&[0xDE, 0xAD, 0xBE, 0xEF]);

        let res = externals(&buf, object_table_end, meta_end, be).expect("valid externals");
        assert_eq!(
            res,
            vec![
                External {
                    file_id: 1,
                    guid: guid1,
                    kind: 0,
                    path: "archive:/CAB-111/CAB-111.resource".to_string(),
                },
                External {
                    file_id: 2,
                    guid: guid2,
                    kind: 5,
                    path: "library/unity default resources".to_string(),
                },
            ]
        );
    }

    #[test]
    fn parses_big_endian_zero_scripts_and_empty_externals() {
        let be = true;
        let mut buf = Vec::new();
        push_i32(&mut buf, 0, be); // script_count = 0
        push_i32(&mut buf, 0, be); // external_count = 0
        let len = buf.len();

        let res = externals(&buf, 0, len, be).expect("empty externals should succeed");
        assert!(res.is_empty());
    }

    #[test]
    fn rejects_reads_crossing_data_offset() {
        let be = false;
        let mut buf = Vec::new();
        push_i32(&mut buf, 0, be);
        push_i32(&mut buf, 1, be);
        push_cstr(&mut buf, "temp");
        buf.extend_from_slice(&[0u8; 16]);
        push_i32(&mut buf, 1, be);
        push_cstr(&mut buf, "CAB-abc");

        // Cut data_offset short right before NUL terminator of path
        let truncated_offset = buf.len() - 1;
        let err = externals(&buf, 0, truncated_offset, be).unwrap_err();
        assert!(!err.to_string().is_empty());
    }

    #[test]
    fn rejects_negative_counts_and_bad_bounds() {
        let mut buf = Vec::new();
        push_i32(&mut buf, -1, false);
        push_i32(&mut buf, 0, false);
        let len = buf.len();

        assert!(externals(&buf, 0, len, false).is_err());
        assert!(externals(&buf, len + 1, len, false).is_err());
        assert!(externals(&buf, 0, len + 1, false).is_err());

        let mut neg_ext = Vec::new();
        push_i32(&mut neg_ext, 0, false);
        push_i32(&mut neg_ext, -2, false);
        let ext_len = neg_ext.len();
        assert!(externals(&neg_ext, 0, ext_len, false).is_err());
    }

    #[test]
    fn rejects_unterminated_string_and_invalid_utf8() {
        let mut buf = Vec::new();
        push_i32(&mut buf, 0, false);
        push_i32(&mut buf, 1, false);
        buf.extend_from_slice(&[0xFF, 0xFE]); // invalid UTF-8 and no NUL
        let len = buf.len();

        assert!(externals(&buf, 0, len, false).is_err());
    }
}
