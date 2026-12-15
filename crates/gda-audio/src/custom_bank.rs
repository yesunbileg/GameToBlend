use anyhow::{ensure, Context, Result};

pub struct CustomBank<'a> {
    pub name: &'a str,
    pub offset: usize,
    pub bytes: &'a [u8],
}

pub fn parse(raw: &[u8]) -> Result<Option<CustomBank<'_>>> {
    fn read_u32(raw: &[u8], offset: usize) -> Result<u32> {
        let end = offset.checked_add(4).context("header offset overflow")?;
        let bytes = raw.get(offset..end).context("truncated header")?;
        Ok(u32::from_le_bytes(bytes.try_into().unwrap()))
    }

    let name_len = usize::try_from(read_u32(raw, 28)?)?;
    ensure!(name_len <= 256, "name exceeds 256 bytes");

    let name_end = 32usize
        .checked_add(name_len)
        .context("name offset overflow")?;
    let name_bytes = raw.get(32..name_end).context("truncated name")?;
    let name = std::str::from_utf8(name_bytes).context("invalid UTF-8 name")?;

    let aligned = name_end.checked_add(3).context("alignment overflow")? & !3;
    let data_len = usize::try_from(read_u32(raw, aligned)?)?;
    let offset = aligned.checked_add(4).context("data offset overflow")?;
    let data_end = offset
        .checked_add(data_len)
        .context("data length overflow")?;
    let bytes = raw.get(offset..data_end).context("truncated bank data")?;

    if bytes.get(..4) != Some(b"BKHD".as_slice()) {
        return Ok(None);
    }

    Ok(Some(CustomBank {
        name,
        offset,
        bytes,
    }))
}
#[cfg(test)]
mod tests {
    use super::*;

    fn make_raw(name: &[u8], data: &[u8]) -> Vec<u8> {
        let mut raw = vec![0u8; 32];
        raw[28..32].copy_from_slice(&(name.len() as u32).to_le_bytes());
        raw.extend_from_slice(name);
        while raw.len() % 4 != 0 {
            raw.push(0);
        }
        raw.extend_from_slice(&(data.len() as u32).to_le_bytes());
        raw.extend_from_slice(data);
        raw
    }

    #[test]
    fn parses_exact_bank_bytes() {
        let data = b"BKHD\x01\x02\x03\x04";
        let raw = make_raw(b"Example", data);
        let bank = parse(&raw).unwrap().unwrap();
        assert_eq!(bank.name, "Example");
        assert_eq!(bank.offset, 44);
        assert_eq!(bank.bytes, data);
        assert_eq!(&raw[bank.offset..bank.offset + bank.bytes.len()], data);
    }

    #[test]
    fn parses_empty_name() {
        let raw = make_raw(b"", b"BKHD");
        let bank = parse(&raw).unwrap().unwrap();
        assert_eq!(bank.name, "");
        assert_eq!(bank.bytes, b"BKHD");
    }

    #[test]
    fn returns_none_for_non_bank_data() {
        let raw = make_raw(b"Example", b"DATA\x00\x01");
        assert!(parse(&raw).unwrap().is_none());
    }

    #[test]
    fn returns_none_for_short_non_bank_data() {
        let raw = make_raw(b"Example", b"BK");
        assert!(parse(&raw).unwrap().is_none());
    }

    #[test]
    fn rejects_truncated_header() {
        assert!(parse(&[]).is_err());
        assert!(parse(&[0u8; 31]).is_err());
    }

    #[test]
    fn rejects_truncated_name() {
        let mut raw = vec![0u8; 32];
        raw[28..32].copy_from_slice(&4u32.to_le_bytes());
        assert!(parse(&raw).is_err());
    }

    #[test]
    fn rejects_oversized_name() {
        let mut raw = vec![0u8; 32];
        raw[28..32].copy_from_slice(&257u32.to_le_bytes());
        assert!(parse(&raw).is_err());
    }

    #[test]
    fn rejects_invalid_utf8_name() {
        let raw = make_raw(&[0xff], b"BKHD");
        assert!(parse(&raw).is_err());
    }

    #[test]
    fn rejects_missing_data_length() {
        let mut raw = vec![0u8; 32];
        raw[28..32].copy_from_slice(&0u32.to_le_bytes());
        assert!(parse(&raw).is_err());
    }

    #[test]
    fn rejects_truncated_data() {
        let mut raw = make_raw(b"Bank", b"BKHD");
        let len_offset = 36;
        raw[len_offset..len_offset + 4].copy_from_slice(&100u32.to_le_bytes());
        assert!(parse(&raw).is_err());
    }

    #[test]
    fn accepts_name_at_limit() {
        let name = vec![b'A'; 256];
        let raw = make_raw(&name, b"BKHD");
        let bank = parse(&raw).unwrap().unwrap();
        assert_eq!(bank.name.len(), 256);
    }
}
