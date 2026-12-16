use anyhow::{anyhow, bail, ensure, Context, Result};

pub const MAX_ARRAY_LEN: usize = 1_000_000;
pub const MAX_BYTE_ARRAY_LEN: usize = 256 * 1024 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Submesh {
    pub first_byte: u32,
    pub index_count: u32,
    pub topology: i32,
    pub base_vertex: u32,
    pub first_vertex: u32,
    pub vertex_count: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Channel {
    pub stream: u8,
    pub offset: u8,
    pub format: u8,
    pub dimension: u8,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MeshPrefix<'a> {
    pub name: &'a str,
    pub submeshes: Vec<Submesh>,
    pub index_format: i32,
    pub indices: &'a [u8],
    pub vertex_count: u32,
    pub channels: Vec<Channel>,
    pub vertex_data: &'a [u8],
    pub tail_offset: usize,
    pub compression: u8,
}

/// Borrowed class-43 skin spans, in exact serialized order. Keeping these
/// separate leaves the existing geometry-only API unchanged.
pub(crate) struct SkinPrefix<'a> {
    counts: DeformationCounts,
    pub inverse_bind_bytes: &'a [u8],
    pub bone_name_hash_bytes: &'a [u8],
    pub root_bone_name_hash: u32,
    pub variable_bone_weight_bytes: &'a [u8],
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
            "unexpected EOF: need {} bytes, have {}",
            len,
            self.remaining()
        );
        let end = self
            .pos
            .checked_add(len)
            .ok_or_else(|| anyhow!("cursor overflow"))?;
        let slice = &self.buf[self.pos..end];
        self.pos = end;
        Ok(slice)
    }

    fn skip(&mut self, len: usize) -> Result<()> {
        let _ = self.take(len)?;
        Ok(())
    }

    fn align4(&mut self) -> Result<()> {
        let rem = self.pos % 4;
        if rem != 0 {
            let pad = 4 - rem;
            self.skip(pad)?;
        }
        Ok(())
    }

    fn read_u8(&mut self) -> Result<u8> {
        let b = self.take(1)?;
        Ok(b[0])
    }

    fn read_u32(&mut self) -> Result<u32> {
        let b = self.take(4)?;
        Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn read_i32(&mut self) -> Result<i32> {
        let b = self.take(4)?;
        Ok(i32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn read_count(&mut self, label: &str, max_cap: usize) -> Result<usize> {
        let raw_count = self
            .read_i32()
            .with_context(|| format!("reading {} count", label))?;
        if raw_count < 0 {
            bail!("negative {} count: {}", label, raw_count);
        }
        let count = usize::try_from(raw_count)
            .map_err(|_| anyhow!("invalid {} count: {}", label, raw_count))?;
        ensure!(
            count <= max_cap,
            "{} count {} exceeds cap {}",
            label,
            count,
            max_cap
        );
        Ok(count)
    }

    fn read_aligned_string(&mut self) -> Result<&'a str> {
        let len = self.read_count("string", MAX_BYTE_ARRAY_LEN)?;
        ensure!(
            len <= self.remaining(),
            "string length {} exceeds remaining {}",
            len,
            self.remaining()
        );
        let bytes = self.take(len)?;
        let s = std::str::from_utf8(bytes).context("invalid UTF-8 in aligned string")?;
        self.align4()?;
        Ok(s)
    }

    fn fixed_array(&mut self, label: &str, elem_size: usize) -> Result<&'a [u8]> {
        let count = self.read_count(label, MAX_ARRAY_LEN)?;
        let total_bytes = count
            .checked_mul(elem_size)
            .ok_or_else(|| anyhow!("{} byte size overflow", label))?;
        self.take(total_bytes)
            .with_context(|| format!("reading {} array", label))
    }
}

/// Complete prefix evidence, including descriptors the geometry decoder does not use.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct DeformationCounts {
    /// Blendshape vertices, shapes, channels, full weights.
    pub morph: [usize; 4],
    /// Bindposes, bone hashes, root hash, bounds, variable weights, blend channels.
    pub skin: [usize; 7],
}

pub fn deformation_counts(raw: &[u8]) -> Result<DeformationCounts> {
    let (_, skin) = parse_with_skin(raw)?;
    Ok(skin.counts)
}

pub fn parse(raw: &[u8]) -> Result<MeshPrefix<'_>> {
    let (geometry, _) = parse_with_skin(raw)?;
    Ok(geometry)
}

pub(crate) fn parse_with_skin(raw: &[u8]) -> Result<(MeshPrefix<'_>, SkinPrefix<'_>)> {
    let mut r = Reader::new(raw);

    // 1. Aligned string name
    let name = r.read_aligned_string().context("parsing mesh name")?;

    // 2. Submesh array: i32 count, each 48 bytes (six 4-byte fields then 24-byte AABB)
    let submesh_count = r.read_count("submeshes", MAX_ARRAY_LEN)?;
    let required_submesh_bytes = submesh_count
        .checked_mul(48)
        .ok_or_else(|| anyhow!("submeshes byte size overflow"))?;
    ensure!(
        required_submesh_bytes <= r.remaining(),
        "submeshes array exceeds remaining bytes"
    );

    let mut submeshes = Vec::with_capacity(submesh_count);
    for _ in 0..submesh_count {
        let first_byte = r.read_u32()?;
        let index_count = r.read_u32()?;
        let topology = r.read_i32()?;
        let base_vertex = r.read_u32()?;
        let first_vertex = r.read_u32()?;
        let vertex_count = r.read_u32()?;
        // 24-byte AABB (6 x f32)
        r.skip(24)?;
        submeshes.push(Submesh {
            first_byte,
            index_count,
            topology,
            base_vertex,
            first_vertex,
            vertex_count,
        });
    }

    // 3. Blendshape vertices array: each 40 bytes
    let morph_vertices = r.fixed_array("blendshape vertices", 40)?.len() / 40;

    // 4. Blendshape shapes array: each 12 bytes (two uint32, two bool, align)
    let shape_count = r.read_count("blendshape shapes", MAX_ARRAY_LEN)?;
    let shape_bytes = shape_count
        .checked_mul(12)
        .ok_or_else(|| anyhow!("blendshape shapes byte size overflow"))?;
    r.skip(shape_bytes).context("skipping blendshape shapes")?;

    // 5. Blendshape channels array: each aligned string, 12 bytes
    let channel_count = r.read_count("blendshape channels", MAX_ARRAY_LEN)?;
    for _ in 0..channel_count {
        let _ch_name = r
            .read_aligned_string()
            .context("reading blendshape channel name")?;
        r.skip(12).context("skipping blendshape channel metadata")?;
    }

    // 6. fullWeights array: f32 (4 bytes each)
    let full_weights = r.fixed_array("fullWeights", 4)?.len() / 4;

    // 7. bindposes array: 64 bytes each
    let inverse_bind_bytes = r.fixed_array("bindposes", 64)?;

    // 8. boneNameHashes array: u32 (4 bytes each)
    let bone_name_hash_bytes = r.fixed_array("boneNameHashes", 4)?;

    // 9. rootBoneNameHash: u32
    let root_bone_name_hash = r.read_u32().context("reading rootBoneNameHash")?;

    // 10. bonesAABB array: 24 bytes each
    let bone_bounds = r.fixed_array("bonesAABB", 24)?.len() / 24;

    // 11. variable bone weights array: u32 (4 bytes each)
    let variable_bone_weight_bytes = r.fixed_array("variable bone weights", 4)?;

    // 12. 4 bytes: compression / readable / keepVertices / keepIndices
    let flags = r.take(4).context("reading mesh flags")?;

    // 13. i32 indexFormat
    let index_format = r.read_i32().context("reading indexFormat")?;

    // 14. int32 byte array indices then align4
    let indices_len = r.read_count("indices", MAX_BYTE_ARRAY_LEN)?;
    let indices = r.take(indices_len).context("reading indices bytes")?;
    r.align4().context("aligning after indices")?;

    // 15. uint32 vertexCount
    let vertex_count = r.read_u32().context("reading vertexCount")?;

    // 16. i32 channels count, each 4 bytes
    let vertex_channel_count = r.read_count("channels", MAX_ARRAY_LEN)?;
    let required_ch_bytes = vertex_channel_count
        .checked_mul(4)
        .ok_or_else(|| anyhow!("channels byte size overflow"))?;
    ensure!(
        required_ch_bytes <= r.remaining(),
        "channels exceed remaining bytes"
    );

    let mut channels = Vec::with_capacity(vertex_channel_count);
    for _ in 0..vertex_channel_count {
        let stream = r.read_u8()?;
        let offset = r.read_u8()?;
        let format = r.read_u8()?;
        let dimension = r.read_u8()?;
        channels.push(Channel {
            stream,
            offset,
            format,
            dimension,
        });
    }

    // 17. int32 byte array vertex_data then align4
    let vertex_data_len = r.read_count("vertex_data", MAX_BYTE_ARRAY_LEN)?;
    let vertex_data = r
        .take(vertex_data_len)
        .context("reading vertex_data bytes")?;
    r.align4().context("aligning after vertex_data")?;

    let counts = DeformationCounts {
        morph: [morph_vertices, shape_count, channel_count, full_weights],
        skin: [
            inverse_bind_bytes.len() / 64,
            bone_name_hash_bytes.len() / 4,
            root_bone_name_hash as usize,
            bone_bounds,
            variable_bone_weight_bytes.len() / 4,
            channels.get(12).map_or(0, |v| v.dimension as usize),
            channels.get(13).map_or(0, |v| v.dimension as usize),
        ],
    };
    // Stop before compressed mesh
    Ok((
        MeshPrefix {
            name,
            submeshes,
            index_format,
            indices,
            vertex_count,
            channels,
            vertex_data,
            tail_offset: r.pos,
            compression: flags[0],
        },
        SkinPrefix {
            counts,
            inverse_bind_bytes,
            bone_name_hash_bytes,
            root_bone_name_hash,
            variable_bone_weight_bytes,
        },
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    struct BufBuilder {
        data: Vec<u8>,
    }

    impl BufBuilder {
        fn new() -> Self {
            Self { data: Vec::new() }
        }

        fn push_u8(&mut self, v: u8) {
            self.data.push(v);
        }

        fn push_u32(&mut self, v: u32) {
            self.data.extend_from_slice(&v.to_le_bytes());
        }

        fn push_i32(&mut self, v: i32) {
            self.data.extend_from_slice(&v.to_le_bytes());
        }

        fn push_f32(&mut self, v: f32) {
            self.data.extend_from_slice(&v.to_le_bytes());
        }

        fn align4(&mut self) {
            while self.data.len() % 4 != 0 {
                self.data.push(0);
            }
        }

        fn push_aligned_str(&mut self, s: &str) {
            self.push_i32(s.len() as i32);
            self.data.extend_from_slice(s.as_bytes());
            self.align4();
        }

        fn push_byte_array_aligned(&mut self, bytes: &[u8]) {
            self.push_i32(bytes.len() as i32);
            self.data.extend_from_slice(bytes);
            self.align4();
        }
    }

    fn build_valid_prefix(
        name: &str,
        shapes_count: i32,
        channels_count: i32,
        indices: &[u8],
        vertex_data: &[u8],
    ) -> Vec<u8> {
        let mut b = BufBuilder::new();

        // name
        b.push_aligned_str(name);

        // 1 submesh (48 bytes)
        b.push_i32(1);
        b.push_u32(10);
        b.push_u32(6);
        b.push_i32(0);
        b.push_u32(2);
        b.push_u32(0);
        b.push_u32(4);
        for _ in 0..6 {
            b.push_f32(0.5);
        }

        // blendshape vertices: 0
        b.push_i32(0);

        // blendshape shapes: shapes_count * 12 bytes
        b.push_i32(shapes_count);
        for i in 0..shapes_count.max(0) {
            b.push_u32(i as u32);
            b.push_u32(1);
            b.push_u8(1);
            b.push_u8(0);
            b.push_u8(0);
            b.push_u8(0);
        }

        // blendshape channels: 0
        b.push_i32(0);

        // fullWeights: 0
        b.push_i32(0);

        // bindposes: 0
        b.push_i32(0);

        // boneNameHashes: 0
        b.push_i32(0);

        // rootBoneNameHash
        b.push_u32(0x1234_5678);

        // bonesAABB: 0
        b.push_i32(0);

        // variable bone weights: 0
        b.push_i32(0);

        // 4 flag bytes
        b.push_u8(0);
        b.push_u8(1);
        b.push_u8(0);
        b.push_u8(1);

        // indexFormat
        b.push_i32(0);

        // indices + align4
        b.push_byte_array_aligned(indices);

        // vertexCount
        b.push_u32(4);

        // channels
        b.push_i32(channels_count);
        for i in 0..channels_count.max(0) {
            b.push_u8(0);
            b.push_u8((i * 12) as u8);
            b.push_u8(0);
            b.push_u8(3);
        }

        // vertex_data + align4
        b.push_byte_array_aligned(vertex_data);

        // Trailing compressed mesh bytes that should be ignored
        b.data.extend_from_slice(&[0xAA, 0xBB, 0xCC, 0xDD, 0xEE]);

        b.data
    }

    #[test]
    fn parses_valid_prefix_with_empty_shapes_and_stops_before_compressed_mesh() {
        let raw = build_valid_prefix("Cube", 0, 2, &[1, 2, 3], &[10, 20, 30, 40, 50]);
        let parsed = parse(&raw).expect("valid prefix should parse");

        assert_eq!(parsed.name, "Cube");
        assert_eq!(parsed.submeshes.len(), 1);
        assert_eq!(parsed.submeshes[0].first_byte, 10);
        assert_eq!(parsed.submeshes[0].index_count, 6);
        assert_eq!(parsed.submeshes[0].topology, 0);
        assert_eq!(parsed.submeshes[0].base_vertex, 2);
        assert_eq!(parsed.submeshes[0].first_vertex, 0);
        assert_eq!(parsed.submeshes[0].vertex_count, 4);
        assert_eq!(parsed.index_format, 0);
        assert_eq!(parsed.indices, &[1, 2, 3]);
        assert_eq!(parsed.vertex_count, 4);
        assert_eq!(parsed.channels.len(), 2);
        assert_eq!(
            parsed.channels[1],
            Channel {
                stream: 0,
                offset: 12,
                format: 0,
                dimension: 3
            }
        );
        assert_eq!(parsed.vertex_data, &[10, 20, 30, 40, 50]);
    }

    #[test]
    fn deformation_absence_requires_raw_morph_and_skin_prefix() {
        let bytes = build_valid_prefix("source", 3, 2, &[], &[]);
        let counts = deformation_counts(&bytes).unwrap();
        assert_eq!(counts.morph, [0, 3, 0, 0]);
        assert_eq!(counts.skin, [0, 0, 0x1234_5678, 0, 0, 0, 0]);
        assert!(deformation_counts(&bytes[..32]).is_err());
    }

    #[test]
    fn rejects_negative_and_oversized_counts() {
        let neg_shapes = build_valid_prefix("NegShapes", -1, 1, &[], &[]);
        assert!(parse(&neg_shapes).is_err());

        let huge_channels = build_valid_prefix("HugeCh", 0, 10_000_000, &[], &[]);
        assert!(parse(&huge_channels).is_err());

        let mut b = BufBuilder::new();
        b.push_aligned_str("TruncatedSubmesh");
        b.push_i32(5); // claims 5 submeshes = 240 bytes, buffer is empty
        assert!(parse(&b.data).is_err());
    }
}
