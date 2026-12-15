//! Exact inline class-43 skin decoding for the reviewed Unity 2019.4.26f1 layout.
//! This is not a renderer or a rig binder: serialized bone ordinals and name
//! hashes do not establish the identity of the referenced Transform objects.

#![forbid(unsafe_code)]

use crate::{mesh, mesh_tail};
use anyhow::{ensure, Context, Result};

const VERTEX_CAP: usize = 1_000_000;
const JOINT_CAP: usize = 1_024;
const WEIGHT_SUM_TOL: f64 = 3e-7;
const REVIEWED_LAYOUT: &[(usize, [u8; 4])] = &[
    (0, [0, 0, 0, 3]),    // position, stream 0, F32x3
    (1, [0, 12, 0, 3]),   // normal, stream 0, F32x3
    (4, [1, 0, 0, 2]),    // UV0, stream 1, F32x2
    (5, [1, 8, 0, 2]),    // UV1, stream 1, F32x2
    (6, [1, 16, 0, 2]),   // UV2, stream 1, F32x2
    (12, [2, 0, 0, 4]),   // weight, stream 2, F32x4
    (13, [2, 16, 10, 4]), // index, stream 2, UInt32x4
];

/// Four authored slots in serialized order. A zero influence's joint ordinal
/// is padding: it is kept exactly, never applied or interpreted as a joint.
#[derive(Debug, Clone, PartialEq)]
pub struct SkinVertex {
    pub weights: [f32; 4],
    pub joint_indices: [u32; 4],
}

/// Exact source components, with no axis conversion or weight normalization.
/// Bone name hashes alone cannot be used to resolve a renderer's joints.
#[derive(Debug)]
pub struct SkinData<'a> {
    /// Raw little-endian ordered matrices, indexed [joint][row][column].
    pub inverse_binds: Vec<[[f32; 4]; 4]>,
    pub bone_name_hashes: Vec<u32>,
    pub root_bone_name_hash: u32,
    pub vertices: Vec<SkinVertex>,
    /// Authored inverse bind words, excluding the count.
    pub inverse_bind_bytes: &'a [u8],
    /// Four F32 weights then four UInt32 indices per vertex, excluding padding.
    pub weight_stream_bytes: &'a [u8],
}

fn word(bytes: &[u8]) -> Result<u32> {
    Ok(u32::from_le_bytes(bytes.try_into()?))
}

fn matrix(bytes: &[u8]) -> Result<[[f32; 4]; 4]> {
    let mut m = [[0.; 4]; 4];
    for (f, b) in m.iter_mut().flatten().zip(bytes.chunks_exact(4)) {
        *f = f32::from_bits(word(b)?);
        ensure!(f.is_finite(), "nonfinite inverse bind");
    }
    ensure!(m[3] == [0., 0., 0., 1.], "nonaffine inverse bind");
    let [a, b, c, _] = m.map(|r| r.map(f64::from));
    let det = a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
        + a[2] * (b[0] * c[1] - b[1] * c[0]);
    ensure!(
        det > 0. && det.is_finite(),
        "singular or reflected inverse bind"
    );
    // Uniformly scaled source binds are still source data. No conversion or
    // representation claim is made here; a later Blender adapter must prove it.
    Ok(m)
}

fn weights(bytes: &[u8], joints: usize) -> Result<SkinVertex> {
    let mut out = SkinVertex {
        weights: [0.; 4],
        joint_indices: [0; 4],
    };
    for (i, (w, j)) in bytes[..16]
        .chunks_exact(4)
        .zip(bytes[16..].chunks_exact(4))
        .enumerate()
    {
        out.weights[i] = f32::from_bits(word(w)?);
        out.joint_indices[i] = word(j)?;
        let v = out.weights[i];
        ensure!(
            v.is_finite() && (0.0..=1.0).contains(&v),
            "invalid source weight"
        );
        if v > 0. {
            let k = out.joint_indices[i];
            ensure!(
                (k as u64) < joints as u64,
                "positive joint index out of bounds"
            );
            ensure!(
                (0..i).all(|prior| out.weights[prior] == 0. || out.joint_indices[prior] != k),
                "duplicate positive joint ordinal"
            );
        }
    }
    let sum: f64 = out.weights.iter().copied().map(f64::from).sum();
    ensure!(
        (sum - 1.).abs() <= WEIGHT_SUM_TOL,
        "source weights do not sum to one"
    );
    Ok(out)
}

/// Decode only the exact inline little-endian F32/UI32 layout. The caller must
/// first check that this object is class 43, and use the version/endian metadata
/// from its pinned serialized member, not a user label. Compressed, external,
/// variable-count and index-only streams are deliberately unsupported.
pub fn decode_inline<'a>(raw: &'a [u8], unity_version: &str) -> Result<SkinData<'a>> {
    ensure!(
        unity_version == "2019.4.26f1",
        "unsupported Unity Mesh skin version"
    );
    let (prefix, skin) = mesh::parse_with_skin(raw)?;
    ensure!(
        prefix.compression == 0 && skin.variable_bone_weight_bytes.is_empty(),
        "compressed or variable-count skin unsupported"
    );
    let tail = mesh_tail::parse(raw, prefix.tail_offset)?;
    ensure!(
        tail.packed_counts.iter().all(|&n| n == 0)
            && tail.offset == 0
            && tail.size == 0
            && tail.path.is_empty(),
        "packed or external vertex stream unsupported"
    );
    let n = prefix.vertex_count as usize;
    let joints = skin.inverse_bind_bytes.len() / 64;
    ensure!(
        (1..=VERTEX_CAP).contains(&n) && (1..=JOINT_CAP).contains(&joints),
        "unsupported vertex or inverse bind count"
    );
    ensure!(
        skin.bone_name_hash_bytes.len() == joints * 4,
        "bone name hash and inverse bind counts differ"
    );
    ensure!(
        prefix.channels.len() == 14
            && prefix
                .channels
                .iter()
                .enumerate()
                .filter(|(_, c)| c.dimension != 0)
                .map(|(i, c)| (i, [c.stream, c.offset, c.format, c.dimension]))
                .eq(REVIEWED_LAYOUT.iter().copied()),
        "unsupported explicit F32/UI32 skin channel layout"
    );
    // Both 24-byte streams are aligned to a 16-byte boundary. The
    // 32-byte stream cannot have trailing alignment beyond its used bytes.
    let first = n.checked_mul(24).context("skin stream size overflow")?;
    let padded = first
        .checked_add(15)
        .context("skin stream align overflow")?
        & !15;
    let start = padded
        .checked_mul(2)
        .context("skin stream offset overflow")?;
    let length = n.checked_mul(32).context("skin stream size overflow")?;
    let end = start
        .checked_add(length)
        .context("skin stream end overflow")?;
    ensure!(
        end == prefix.vertex_data.len(),
        "skin stream byte count mismatch"
    );
    let weight_stream_bytes = &prefix.vertex_data[start..end];
    let inverse_binds = skin
        .inverse_bind_bytes
        .chunks_exact(64)
        .map(matrix)
        .collect::<Result<Vec<_>>>()?;
    let bone_name_hashes = skin
        .bone_name_hash_bytes
        .chunks_exact(4)
        .map(word)
        .collect::<Result<Vec<_>>>()?;
    let vertices = weight_stream_bytes
        .chunks_exact(32)
        .enumerate()
        .map(|(i, b)| weights(b, joints).with_context(|| format!("skin vertex {i}")))
        .collect::<Result<Vec<_>>>()?;
    Ok(SkinData {
        inverse_binds,
        bone_name_hashes,
        root_bone_name_hash: skin.root_bone_name_hash,
        vertices,
        inverse_bind_bytes: skin.inverse_bind_bytes,
        weight_stream_bytes,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const VERSION: &str = "2019.4.26f1";
    const VERTICES: usize = 3;
    const SKIN_START: usize = 160;
    const VERTEX_BYTES: usize = SKIN_START + 32 * VERTICES;
    const LAYOUT: &[(usize, [u8; 4])] = &[
        (0, [0, 0, 0, 3]),
        (1, [0, 12, 0, 3]),
        (4, [1, 0, 0, 2]),
        (5, [1, 8, 0, 2]),
        (6, [1, 16, 0, 2]),
        (12, [2, 0, 0, 4]),
        (13, [2, 16, 10, 4]),
    ];

    #[derive(Debug)]
    struct Sample {
        bytes: Vec<u8>,
        bind_start: usize,
        variable_count: usize,
        compression: usize,
        vertex_data: usize,
        channel_data: usize,
        tail: usize,
    }

    fn put(buf: &mut Vec<u8>, n: u32) {
        buf.extend(n.to_le_bytes());
    }

    fn string(buf: &mut Vec<u8>, name: &str) {
        put(buf, name.len() as u32);
        buf.extend(name.as_bytes());
        while buf.len() % 4 != 0 {
            buf.push(0);
        }
    }

    fn sample() -> Sample {
        let mut b = Vec::new();
        string(&mut b, "OffsetBind");
        put(&mut b, 1); // one indexed submesh (not decoded here)
        b.extend([0; 48]);
        // Non-empty morph data precedes inverse binds.
        put(&mut b, 1);
        b.extend([0; 40]);
        put(&mut b, 1);
        b.extend([0; 12]);
        put(&mut b, 1);
        string(&mut b, "fixture-face");
        b.extend([0; 12]);
        put(&mut b, 1);
        put(&mut b, 100.0f32.to_bits());
        put(&mut b, 4);
        let bind_start = b.len();
        for t in 0..4 {
            let mut m = [
                [1., 0., 0., 0.],
                [0., 1., 0., 0.],
                [0., 0., 1., 0.],
                [0., 0., 0., 1.],
            ];
            m[0][0] = 1.0 + t as f32;
            m[0][3] = 15.0 + t as f32;
            for f in m.into_iter().flatten() {
                put(&mut b, f.to_bits());
            }
        }
        put(&mut b, 4);
        for n in 101..105 {
            put(&mut b, n);
        }
        put(&mut b, 17); // root Bone Name hash
        put(&mut b, 0); // bone AABBs
        let variable_count = b.len();
        put(&mut b, 0); // variable bone count words
        let compression = b.len();
        b.extend([0; 4]);
        put(&mut b, 0); // index format
        put(&mut b, 0); // no index bytes needed in this test
        put(&mut b, VERTICES as u32);
        put(&mut b, 14);
        let channel_data = b.len();
        for i in 0..14 {
            let row = LAYOUT
                .iter()
                .find_map(|(slot, value)| (*slot == i).then_some(*value))
                .unwrap_or([0; 4]);
            b.extend(row);
        }
        put(&mut b, VERTEX_BYTES as u32);
        let vertex_data = b.len();
        b.extend([0x55; SKIN_START]); // opaque position, normal, UV, and padding lanes
        for (weights, joints) in [
            ([0.25f32, 0.75, -0.0, 0.0], [2, 0, u32::MAX, 3]),
            ([1.0, 0.0, 0.0, 0.0], [1, 0, 0, 0]),
            ([0.125, 0.125, 0.25, 0.5], [0, 1, 2, 3]),
        ] {
            for f in weights {
                put(&mut b, f.to_bits());
            }
            for j in joints {
                put(&mut b, j);
            }
        }
        let tail = b.len();
        for i in 0..10 {
            b.extend([0; 4]); // item count
            if matches!(i, 0 | 1 | 2 | 3 | 7) {
                b.extend([0; 8]); // packed float scale and start
            }
            b.extend([0; 8]); // bytes count, bit size, align
        }
        b.extend([0; 32 + 8 + 8 + 12]); // mesh bounds, collision, stats, inline stream
        Sample {
            bytes: b,
            bind_start,
            variable_count,
            compression,
            vertex_data,
            channel_data,
            tail,
        }
    }

    #[test]
    fn decodes_exact_order_and_preserves_padding_slots_and_byte_spans() {
        let f = sample();
        let s = decode_inline(&f.bytes, VERSION).unwrap();
        assert_eq!(s.inverse_binds.len(), 4);
        assert_eq!(s.inverse_binds[2][0], [3., 0., 0., 17.]);
        assert_eq!(s.inverse_binds[2][3], [0., 0., 0., 1.]);
        assert_eq!(s.bone_name_hashes, [101, 102, 103, 104]);
        assert_eq!(s.root_bone_name_hash, 17);
        assert_eq!(s.vertices.len(), VERTICES);
        assert_eq!(
            s.vertices[0].weights.map(f32::to_bits),
            [0.25f32, 0.75, -0.0, 0.0].map(f32::to_bits)
        );
        assert_eq!(s.vertices[0].joint_indices, [2, 0, u32::MAX, 3]);
        assert_eq!(
            s.inverse_bind_bytes,
            &f.bytes[f.bind_start..f.bind_start + 4 * 64]
        );
        assert_eq!(
            s.weight_stream_bytes,
            &f.bytes[f.vertex_data + SKIN_START..f.tail]
        );
    }

    #[test]
    fn rejects_invalid_positive_influences_without_repair() {
        let f = sample();
        let skin = f.vertex_data + SKIN_START;
        for (ofs, value) in [
            (skin, f32::NAN.to_bits()),
            (skin, 0.2f32.to_bits()), // Pinned source weights must sum to one.
            (skin, (-0.25f32).to_bits()),
            (skin + 16, 4), // positive out-of-range index
            (skin + 16, 0), // duplicate positive index
        ] {
            let mut b = f.bytes.clone();
            b[ofs..ofs + 4].copy_from_slice(&value.to_le_bytes());
            assert!(decode_inline(&b, VERSION).is_err());
        }
    }

    #[test]
    fn rejects_different_layout_or_version_instead_of_guessing() {
        let f = sample();
        assert!(decode_inline(&f.bytes, "2020.3.0f1").is_err());
        for ofs in [
            f.channel_data + 13 * 4 + 1, // overlapping stride / wrong index offset
            f.compression,
            f.tail, // compressed vertices even if inline bytes also exist
        ] {
            let mut b = f.bytes.clone();
            b[ofs] ^= 1;
            assert!(decode_inline(&b, VERSION).is_err());
        }
        let mut b = f.bytes.clone();
        b[f.variable_count..f.variable_count + 4].copy_from_slice(&1u32.to_le_bytes());
        // Insert a real variable-weight word while preserving the remaining fields.
        b.splice(f.variable_count + 4..f.variable_count + 4, [0u8; 4]);
        assert!(decode_inline(&b, VERSION).is_err());
    }

    #[test]
    fn rejects_truncation_nonfinite_bind_and_invalid_affine_form() {
        let f = sample();
        for n in [
            f.bind_start + 63,
            f.vertex_data + SKIN_START + 31,
            f.bytes.len() - 1,
        ] {
            assert!(decode_inline(&f.bytes[..n], VERSION).is_err());
        }
        for (ofs, value) in [
            (f.bind_start, f32::INFINITY.to_bits()),
            (f.bind_start + 12 * 4, 0.25f32.to_bits()),
            (f.bind_start + 15 * 4, 0.0f32.to_bits()),
        ] {
            let mut b = f.bytes.clone();
            b[ofs..ofs + 4].copy_from_slice(&value.to_le_bytes());
            assert!(decode_inline(&b, VERSION).is_err());
        }
    }
}
