#![forbid(unsafe_code)]

use anyhow::{anyhow, Context, Result};

/// Parses the object name for supported Unity 2019.4.26f1 standalone player classes
/// from little-endian serialized object data.
pub fn name(class_id: i32, raw: &[u8]) -> Result<Option<&str>> {
    match class_id {
        21 | 28 | 43 | 74 | 90 | 91 | 221 => {
            let mut offset = 0usize;
            let obj_name = read_aligned_string(raw, &mut offset)?;
            if obj_name.is_empty() {
                Ok(None)
            } else {
                Ok(Some(obj_name))
            }
        }
        1 => {
            let (obj_name, _) = game_object_name(raw)?;
            if obj_name.is_empty() {
                Ok(None)
            } else {
                Ok(Some(obj_name))
            }
        }
        _ => Ok(None),
    }
}

fn game_object_name(raw: &[u8]) -> Result<(&str, usize)> {
    let mut offset = 0usize;
    let count_bytes =
        read_slice(raw, &mut offset, 4).context("failed to read GameObject component count")?;
    let component_count = i32::from_le_bytes(
        count_bytes
            .try_into()
            .map_err(|_| anyhow!("invalid component count slice length"))?,
    );
    if component_count < 0 {
        return Err(anyhow!(
            "negative GameObject component count: {component_count}"
        ));
    }

    let component_bytes = (component_count as usize)
        .checked_mul(12)
        .ok_or_else(|| anyhow!("GameObject component byte size overflow"))?;
    let _components = read_slice(raw, &mut offset, component_bytes)
        .context("failed to read GameObject component PPtr array")?;

    let layer_bytes = read_slice(raw, &mut offset, 4).context("failed to read GameObject layer")?;
    let _layer = u32::from_le_bytes(
        layer_bytes
            .try_into()
            .map_err(|_| anyhow!("invalid layer slice length"))?,
    );

    let obj_name =
        read_aligned_string(raw, &mut offset).context("failed to read GameObject name")?;
    Ok((obj_name, offset))
}

/// Serialized GameObject.m_IsActive, before runtime scripts and scene changes.
pub fn active_self(raw: &[u8]) -> Result<bool> {
    let (_, offset) = game_object_name(raw)?;
    match &raw[offset..] {
        [_, _, 0] => Ok(false),
        [_, _, 1] => Ok(true),
        _ => Err(anyhow!("invalid GameObject tag or activity flag")),
    }
}

fn read_aligned_string<'a>(raw: &'a [u8], offset: &mut usize) -> Result<&'a str> {
    let len_bytes = read_slice(raw, offset, 4).context("failed to read string length")?;
    let signed_len = i32::from_le_bytes(
        len_bytes
            .try_into()
            .map_err(|_| anyhow!("invalid string length slice"))?,
    );
    if signed_len < 0 {
        return Err(anyhow!("negative string length: {signed_len}"));
    }

    let str_len = signed_len as usize;
    let str_bytes = read_slice(raw, offset, str_len).context("failed to read string payload")?;
    let text = std::str::from_utf8(str_bytes).context("invalid UTF-8 in object name")?;

    let pad = (4 - (*offset % 4)) % 4;
    let _padding = read_slice(raw, offset, pad)
        .context("failed to read 4-byte alignment padding after string")?;

    Ok(text)
}

fn read_slice<'a>(raw: &'a [u8], offset: &mut usize, len: usize) -> Result<&'a [u8]> {
    let end = offset
        .checked_add(len)
        .ok_or_else(|| anyhow!("offset overflow"))?;
    let slice = raw.get(*offset..end).ok_or_else(|| {
        anyhow!(
            "unexpected end of buffer: need {len} bytes at offset {}",
            *offset
        )
    })?;
    *offset = end;
    Ok(slice)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn push_aligned_string(buf: &mut Vec<u8>, s: &str) {
        let len: i32 = s.len().try_into().expect("test string fits in i32");
        buf.extend_from_slice(&len.to_le_bytes());
        buf.extend_from_slice(s.as_bytes());
        let pad = (4 - (buf.len() % 4)) % 4;
        buf.extend(std::iter::repeat_n(0xAAu8, pad));
    }

    fn build_game_object(component_count: i32, layer: u32, obj_name: &str) -> Vec<u8> {
        let mut buf = Vec::new();
        buf.extend_from_slice(&component_count.to_le_bytes());
        if component_count > 0 {
            let pptr_unit = [1u8, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
            for _ in 0..component_count {
                buf.extend_from_slice(&pptr_unit);
            }
        }
        buf.extend_from_slice(&layer.to_le_bytes());
        push_aligned_string(&mut buf, obj_name);
        buf
    }

    #[test]
    fn activity_comes_after_tag_and_aligned_name() {
        let mut bytes = build_game_object(1, 0, "node");
        assert!(active_self(&bytes).is_err());
        bytes.extend([0, 1, 0]);
        assert!(!active_self(&bytes).unwrap());
        *bytes.last_mut().unwrap() = 1;
        assert!(active_self(&bytes).unwrap());
        bytes.push(1);
        assert!(active_self(&bytes).is_err());
    }

    #[test]
    fn named_object_classes_parse_aligned_names() {
        let classes = [21, 28, 43, 74, 90, 91, 221];
        for class_id in classes {
            let mut buf = Vec::new();
            push_aligned_string(&mut buf, "Hero_Mesh"); // 9 bytes -> 3 padding bytes
            let parsed = name(class_id, &buf).expect("valid named object should parse");
            assert_eq!(parsed, Some("Hero_Mesh"), "failed for class {class_id}");
        }
    }

    #[test]
    fn unsupported_class_returns_none() {
        let mut buf = Vec::new();
        push_aligned_string(&mut buf, "Ignored");
        assert_eq!(name(999999, &buf).unwrap(), None);
        assert_eq!(name(0, &[]).unwrap(), None);
    }

    #[test]
    fn unnamed_objects_return_none() {
        let mut named_buf = Vec::new();
        push_aligned_string(&mut named_buf, "");
        assert_eq!(name(21, &named_buf).unwrap(), None);

        let go_buf = build_game_object(2, 5, "");
        assert_eq!(name(1, &go_buf).unwrap(), None);
    }

    #[test]
    fn game_object_parses_components_layer_and_name() {
        let go_buf = build_game_object(3, 8, "Player");
        assert_eq!(name(1, &go_buf).unwrap(), Some("Player"));
    }

    #[test]
    fn negative_component_count_returns_error() {
        let mut buf = Vec::new();
        buf.extend_from_slice(&(-1i32).to_le_bytes());
        buf.extend_from_slice(&0u32.to_le_bytes());
        push_aligned_string(&mut buf, "BadGO");
        assert!(name(1, &buf).is_err());
    }

    #[test]
    fn negative_string_length_returns_error() {
        let mut buf = Vec::new();
        buf.extend_from_slice(&(-4i32).to_le_bytes());
        assert!(name(28, &buf).is_err());
    }

    #[test]
    fn truncated_inputs_return_error() {
        // Empty buffer
        assert!(name(21, &[]).is_err());
        assert!(name(1, &[]).is_err());

        // Truncated string bytes
        let mut partial_str = Vec::new();
        partial_str.extend_from_slice(&6i32.to_le_bytes());
        partial_str.extend_from_slice(b"Tex");
        assert!(name(28, &partial_str).is_err());

        // String bytes present, but missing 4-byte alignment padding
        let mut missing_pad = Vec::new();
        missing_pad.extend_from_slice(&5i32.to_le_bytes()); // "Abcde" needs 3 padding bytes
        missing_pad.extend_from_slice(b"Abcde");
        assert!(name(43, &missing_pad).is_err());

        // GameObject truncated inside component PPtr array (needs 2 * 12 = 24 bytes)
        let mut short_pptr = Vec::new();
        short_pptr.extend_from_slice(&2i32.to_le_bytes());
        short_pptr.extend_from_slice(&[0u8; 23]);
        assert!(name(1, &short_pptr).is_err());

        // GameObject has components, missing layer
        let mut missing_layer = Vec::new();
        missing_layer.extend_from_slice(&1i32.to_le_bytes());
        missing_layer.extend_from_slice(&[0u8; 12]);
        missing_layer.extend_from_slice(&[0u8; 3]);
        assert!(name(1, &missing_layer).is_err());
    }
}
