use anyhow::{bail, ensure, Result};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Ref {
    pub relation: String,
    pub file_id: i32,
    pub path_id: i64,
}

struct Cursor<'a> {
    raw: &'a [u8],
    pos: usize,
}

impl<'a> Cursor<'a> {
    fn new(raw: &'a [u8]) -> Self {
        Self { raw, pos: 0 }
    }

    fn take(&mut self, len: usize) -> Result<&'a [u8]> {
        let end = self
            .pos
            .checked_add(len)
            .ok_or_else(|| anyhow::anyhow!("offset overflow"))?;
        ensure!(
            end <= self.raw.len(),
            "truncated serialized data at offset {}",
            self.pos
        );
        let bytes = &self.raw[self.pos..end];
        self.pos = end;
        Ok(bytes)
    }

    fn i32(&mut self) -> Result<i32> {
        Ok(i32::from_le_bytes(self.take(4)?.try_into()?))
    }

    fn pptr(&mut self, relation: &str, out: &mut Vec<Ref>) -> Result<()> {
        let file_id = self.i32()?;
        let path_id = i64::from_le_bytes(self.take(8)?.try_into()?);

        ensure!(file_id >= 0, "negative PPtr file_id: {}", file_id);

        if path_id != 0 {
            out.push(Ref {
                relation: relation.to_owned(),
                file_id,
                path_id,
            });
        }
        Ok(())
    }

    fn skip(&mut self, len: usize) -> Result<()> {
        self.take(len)?;
        Ok(())
    }
}

/// Extracts typed PPtr references from supported Unity 2019.4 objects.
///
/// PPtrs are decoded as little-endian (i32 file_id, i64 path_id).
/// Null path IDs are omitted. Negative file IDs and truncated data are errors.
pub fn references(class_id: i32, raw: &[u8]) -> Result<Vec<Ref>> {
    let mut cursor = Cursor::new(raw);
    let mut out = Vec::new();

    match class_id {
        // Player GameObject: array of 12-byte component PPtrs at offset zero.
        1 => {
            let count = cursor.i32()?;
            ensure!(count >= 0, "negative component count");
            ensure!(
                count as usize <= raw.len().saturating_sub(4) / 12,
                "component array exceeds data"
            );
            for _ in 0..count {
                cursor.pptr("m_Component", &mut out)?;
            }
        }
        // MeshFilter: m_GameObject followed by m_Mesh.
        33 => {
            cursor.pptr("m_GameObject", &mut out)?;
            cursor.pptr("m_Mesh", &mut out)?;
        }

        // Transform: only m_GameObject is part of the supported scope.
        4 => {
            cursor.pptr("m_GameObject", &mut out)?;
        }

        // MonoBehaviour: m_GameObject at offset 0,
        // m_Enabled and m_EditorHideFlags before m_Script at offset 16.
        114 => {
            cursor.pptr("m_GameObject", &mut out)?;
            cursor.skip(4)?;
            cursor.pptr("m_Script", &mut out)?;
        }

        _ => bail!("unsupported Unity class ID: {}", class_id),
    }

    Ok(out)
}
#[cfg(test)]
mod tests {
    use super::*;

    fn put_i32(buf: &mut Vec<u8>, value: i32) {
        buf.extend_from_slice(&value.to_le_bytes());
    }

    fn put_pptr(buf: &mut Vec<u8>, file_id: i32, path_id: i64) {
        put_i32(buf, file_id);
        buf.extend_from_slice(&path_id.to_le_bytes());
    }

    fn expected(relation: &str, file_id: i32, path_id: i64) -> Ref {
        Ref {
            relation: relation.to_owned(),
            file_id,
            path_id,
        }
    }

    fn game_object(components: &[(u32, i32, i64)]) -> Vec<u8> {
        let mut buf = Vec::new();

        put_i32(&mut buf, components.len() as i32);
        for &(_, file_id, path_id) in components {
            put_pptr(&mut buf, file_id, path_id);
        }
        buf
    }

    #[test]
    fn game_object_parses_component_array() {
        let raw = game_object(&[(0, 0, 101), (1, 2, 202), (2, 0, 0), (3, 1, -303)]);

        let refs = references(1, &raw).unwrap();
        assert_eq!(
            refs,
            vec![
                expected("m_Component", 0, 101),
                expected("m_Component", 2, 202),
                expected("m_Component", 1, -303),
            ]
        );
    }

    #[test]
    fn game_object_empty_component_array() {
        let raw = game_object(&[]);
        assert!(references(1, &raw).unwrap().is_empty());
    }

    #[test]
    fn game_object_rejects_negative_component_file_id() {
        let raw = game_object(&[(0, -1, 42)]);
        assert!(references(1, &raw).is_err());
    }

    #[test]
    fn game_object_rejects_negative_component_count() {
        let mut raw = game_object(&[]);
        let len = raw.len();
        raw[len - 4..].copy_from_slice(&(-1i32).to_le_bytes());
        assert!(references(1, &raw).is_err());
    }

    #[test]
    fn game_object_rejects_truncated_component_array() {
        let raw = game_object(&[(0, 0, 123)]);
        assert!(references(1, &raw[..raw.len() - 1]).is_err());
    }

    #[test]
    fn mesh_filter_parses_both_references() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 1, 100);
        put_pptr(&mut raw, 2, 200);

        assert_eq!(
            references(33, &raw).unwrap(),
            vec![expected("m_GameObject", 1, 100), expected("m_Mesh", 2, 200),]
        );
    }

    #[test]
    fn mesh_filter_skips_null_references() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 0, 0);
        put_pptr(&mut raw, 3, 300);

        assert_eq!(
            references(33, &raw).unwrap(),
            vec![expected("m_Mesh", 3, 300),]
        );
    }

    #[test]
    fn mesh_filter_rejects_negative_file_id() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, -1, 100);
        put_pptr(&mut raw, 0, 200);

        assert!(references(33, &raw).is_err());
    }

    #[test]
    fn mesh_filter_rejects_truncated_pptr() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 0, 100);
        raw.truncate(20);

        assert!(references(33, &raw).is_err());
    }

    #[test]
    fn transform_parses_only_game_object_reference() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 2, 123);
        // Deliberately arbitrary trailing bytes must not be interpreted.
        raw.extend_from_slice(&[0xFF; 64]);

        assert_eq!(
            references(4, &raw).unwrap(),
            vec![expected("m_GameObject", 2, 123),]
        );
    }

    #[test]
    fn transform_rejects_negative_file_id() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, -2, 123);
        assert!(references(4, &raw).is_err());
    }

    #[test]
    fn transform_rejects_truncated_data() {
        let mut raw = Vec::new();
        put_i32(&mut raw, 0);
        assert!(references(4, &raw).is_err());
    }

    #[test]
    fn mono_behaviour_parses_game_object_and_script() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 1, 111);
        raw.extend_from_slice(&[1, 0, 0, 0]); // enabled + editor hide flags
        put_pptr(&mut raw, 2, 222);

        assert_eq!(
            references(114, &raw).unwrap(),
            vec![
                expected("m_GameObject", 1, 111),
                expected("m_Script", 2, 222),
            ]
        );
    }

    #[test]
    fn mono_behaviour_skips_null_references() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 0, 0);
        raw.extend_from_slice(&[0; 4]);
        put_pptr(&mut raw, 0, 0);

        assert!(references(114, &raw).unwrap().is_empty());
    }

    #[test]
    fn mono_behaviour_rejects_negative_script_file_id() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 0, 100);
        raw.extend_from_slice(&[0; 4]);
        put_pptr(&mut raw, -1, 200);

        assert!(references(114, &raw).is_err());
    }

    #[test]
    fn mono_behaviour_rejects_truncated_script() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 0, 100);
        raw.extend_from_slice(&[0; 4]);
        put_i32(&mut raw, 0);

        assert!(references(114, &raw).is_err());
    }

    #[test]
    fn preserves_signed_path_ids() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 0, -987654321);

        assert_eq!(
            references(4, &raw).unwrap(),
            vec![expected("m_GameObject", 0, -987654321),]
        );
    }

    #[test]
    fn unsupported_class_id_returns_error() {
        assert!(references(999, &[]).is_err());
    }

    #[test]
    fn empty_input_returns_error_for_supported_classes() {
        for class_id in [1, 4, 33, 114] {
            assert!(references(class_id, &[]).is_err(), "class_id {}", class_id);
        }
    }

    #[test]
    fn null_path_id_is_skipped_even_with_nonzero_file_id() {
        let mut raw = Vec::new();
        put_pptr(&mut raw, 7, 0);

        assert!(references(4, &raw).unwrap().is_empty());
    }
}
