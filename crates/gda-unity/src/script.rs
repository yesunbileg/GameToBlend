use anyhow::{bail, ensure, Context, Result};

const MAX_STRING_LEN: usize = 65_536;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Script {
    pub name: String,
    pub class: String,
    pub namespace: String,
    pub assembly: String,
}

pub fn parse(raw: &[u8]) -> Result<Script> {
    let mut cursor: usize = 0;

    let name = read_aligned_string(raw, &mut cursor).context("failed to parse m_Name")?;
    let _execution_order =
        read_i32_le(raw, &mut cursor).context("failed to parse m_ExecutionOrder")?;
    let _properties_hash =
        read_bytes::<16>(raw, &mut cursor).context("failed to parse m_PropertiesHash")?;
    let class = read_aligned_string(raw, &mut cursor).context("failed to parse m_ClassName")?;
    let namespace = read_aligned_string(raw, &mut cursor).context("failed to parse m_Namespace")?;
    let assembly =
        read_aligned_string(raw, &mut cursor).context("failed to parse m_AssemblyName")?;

    ensure!(
        cursor == raw.len(),
        "trailing unconsumed bytes: consumed {} of {} bytes",
        cursor,
        raw.len()
    );

    Ok(Script {
        name,
        class,
        namespace,
        assembly,
    })
}

fn read_u32_le(raw: &[u8], cursor: &mut usize) -> Result<u32> {
    let bytes = read_bytes::<4>(raw, cursor)?;
    Ok(u32::from_le_bytes(bytes))
}

fn read_i32_le(raw: &[u8], cursor: &mut usize) -> Result<i32> {
    let bytes = read_bytes::<4>(raw, cursor)?;
    Ok(i32::from_le_bytes(bytes))
}

fn read_bytes<const N: usize>(raw: &[u8], cursor: &mut usize) -> Result<[u8; N]> {
    let end = cursor
        .checked_add(N)
        .context("cursor overflow while reading fixed bytes")?;
    ensure!(end <= raw.len(), "unexpected end of input: need {N} bytes");
    let slice = &raw[*cursor..end];
    *cursor = end;
    let mut out = [0u8; N];
    out.copy_from_slice(slice);
    Ok(out)
}

fn read_aligned_string(raw: &[u8], cursor: &mut usize) -> Result<String> {
    let len_u32 = read_u32_le(raw, cursor)?;
    let len = usize::try_from(len_u32).context("string length exceeds usize")?;
    if len > MAX_STRING_LEN {
        bail!(
            "string length {} exceeds maximum allowed {}",
            len,
            MAX_STRING_LEN
        );
    }

    let str_end = cursor
        .checked_add(len)
        .context("cursor overflow while reading string")?;
    ensure!(
        str_end <= raw.len(),
        "unexpected end of input while reading string payload"
    );

    let text = std::str::from_utf8(&raw[*cursor..str_end])
        .context("invalid UTF-8 sequence in string")?
        .to_owned();
    *cursor = str_end;

    let rem = *cursor % 4;
    if rem != 0 {
        let pad = 4 - rem;
        let aligned_end = cursor
            .checked_add(pad)
            .context("cursor overflow during 4-byte alignment")?;
        ensure!(
            aligned_end <= raw.len(),
            "unexpected end of input during alignment padding"
        );
        *cursor = aligned_end;
    }

    Ok(text)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn push_aligned_str(buf: &mut Vec<u8>, s: &str) {
        let bytes = s.as_bytes();
        let len = u32::try_from(bytes.len()).expect("test string length fits u32");
        buf.extend_from_slice(&len.to_le_bytes());
        buf.extend_from_slice(bytes);
        let rem = buf.len() % 4;
        if rem != 0 {
            buf.resize(buf.len() + (4 - rem), 0u8);
        }
    }

    fn build_valid_monoscript(
        name: &str,
        exec_order: i32,
        hash: [u8; 16],
        class: &str,
        namespace: &str,
        assembly: &str,
    ) -> Vec<u8> {
        let mut buf = Vec::new();
        push_aligned_str(&mut buf, name);
        buf.extend_from_slice(&exec_order.to_le_bytes());
        buf.extend_from_slice(&hash);
        push_aligned_str(&mut buf, class);
        push_aligned_str(&mut buf, namespace);
        push_aligned_str(&mut buf, assembly);
        buf
    }

    #[test]
    fn parses_valid_monoscript() {
        let raw = build_valid_monoscript(
            "PlayerController",
            -10,
            [0x11; 16],
            "PlayerController",
            "Game.Combat",
            "Assembly-CSharp.dll",
        );

        let parsed = parse(&raw).expect("expected valid MonoScript to parse");
        assert_eq!(
            parsed,
            Script {
                name: "PlayerController".to_owned(),
                class: "PlayerController".to_owned(),
                namespace: "Game.Combat".to_owned(),
                assembly: "Assembly-CSharp.dll".to_owned(),
            }
        );
    }

    #[test]
    fn rejects_truncated_inputs_at_every_boundary() {
        let raw = build_valid_monoscript(
            "EnemyAI",
            5,
            [0xAB; 16],
            "EnemyAI",
            "Game.AI",
            "Assembly-CSharp.dll",
        );
        assert!(raw.len() > 1);

        for cut in 0..raw.len() {
            let truncated = &raw[..cut];
            let err = parse(truncated)
                .expect_err(&format!("expected error for truncation at byte {cut}"));
            assert!(!err.to_string().is_empty());
        }
    }

    #[test]
    fn rejects_trailing_bytes() {
        let mut raw =
            build_valid_monoscript("Boot", 0, [0x00; 16], "Boot", "", "Assembly-CSharp.dll");
        raw.push(0xFF);
        assert!(parse(&raw).is_err());
    }

    #[test]
    fn rejects_oversized_string_length() {
        let mut buf = Vec::new();
        let oversized = (MAX_STRING_LEN as u32) + 1;
        buf.extend_from_slice(&oversized.to_le_bytes());
        buf.extend_from_slice(&[0u8; 8]);
        assert!(parse(&buf).is_err());
    }
}
