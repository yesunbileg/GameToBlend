use crate::mesh::MeshPrefix;
use anyhow::{bail, ensure, Context, Result};
use std::io::Write;
#[derive(Debug)]
pub struct Geometry {
    pub positions: Vec<[f32; 3]>,
    pub normals: Option<Vec<[f32; 3]>>,
    pub uv: Option<Vec<[f32; 2]>>,
    pub groups: Vec<Vec<[u32; 3]>>,
}
fn size(f: u8) -> Result<usize> {
    match f {
        0 | 10 | 11 => Ok(4),
        1 | 4 | 5 | 8 | 9 => Ok(2),
        2 | 3 | 6 | 7 => Ok(1),
        _ => bail!("unsupported vertex format {f}"),
    }
}
fn half(x: u16) -> f32 {
    let s = if x & 0x8000 != 0 { -1.0 } else { 1.0 };
    let e = (x >> 10) & 31;
    let f = x & 1023;
    if e == 0 {
        s * f as f32 * 2f32.powi(-24)
    } else if e == 31 {
        f32::NAN
    } else {
        s * (1. + f as f32 / 1024.) * 2f32.powi(e as i32 - 15)
    }
}
fn component(f: u8, b: &[u8]) -> Result<f32> {
    let v = match f {
        0 => f32::from_le_bytes(b.try_into()?),
        1 => half(u16::from_le_bytes(b.try_into()?)),
        2 => b[0] as f32 / 255.,
        3 => (b[0] as i8 as f32 / 127.).max(-1.),
        4 => u16::from_le_bytes(b.try_into()?) as f32 / 65535.,
        5 => (i16::from_le_bytes(b.try_into()?) as f32 / 32767.).max(-1.),
        6 => b[0] as f32,
        7 => b[0] as i8 as f32,
        8 => u16::from_le_bytes(b.try_into()?) as f32,
        9 => i16::from_le_bytes(b.try_into()?) as f32,
        10 => u32::from_le_bytes(b.try_into()?) as f32,
        11 => i32::from_le_bytes(b.try_into()?) as f32,
        _ => bail!("unsupported format"),
    };
    ensure!(v.is_finite(), "nonfinite vertex");
    Ok(v)
}
fn layout(m: &MeshPrefix<'_>, data: &[u8]) -> Result<([usize; 32], [usize; 32])> {
    let n = m.vertex_count as usize;
    ensure!(n > 0 && n <= 5_000_000, "unsupported vertex count");
    ensure!(
        !m.channels.is_empty() && m.channels.len() <= 32,
        "invalid channel count"
    );
    let mut stride = [0usize; 32];
    let mut off = [0usize; 32];
    let mut max = 0;
    for c in &m.channels {
        let d = (c.dimension & 15) as usize;
        if d == 0 {
            continue;
        }
        let s = c.stream as usize;
        ensure!(s < 32 && d <= 4, "unsupported channel");
        stride[s] = stride[s]
            .checked_add(size(c.format)? * d)
            .context("stride overflow")?;
        max = max.max(s);
    }
    let mut p = 0usize;
    for s in 0..=max {
        off[s] = p;
        p = p
            .checked_add(n.checked_mul(stride[s]).context("stream overflow")?)
            .context("stream overflow")?;
        if s != max {
            p = p.checked_add(15).context("alignment overflow")? & !15;
        }
    }
    ensure!(p <= data.len(), "vertex stream truncated");
    for c in &m.channels {
        let d = (c.dimension & 15) as usize;
        if d > 0 {
            ensure!(
                c.offset as usize + size(c.format)? * d <= stride[c.stream as usize],
                "channel outside stride"
            );
        }
    }
    Ok((off, stride))
}

fn channel<const D: usize>(
    m: &MeshPrefix<'_>,
    data: &[u8],
    off: &[usize; 32],
    stride: &[usize; 32],
    slot: usize,
    n: usize,
) -> Result<Option<Vec<[f32; D]>>> {
    let Some(c) = m.channels.get(slot) else {
        return Ok(None);
    };
    let d = (c.dimension & 15) as usize;
    if d == 0 {
        return Ok(None);
    }
    ensure!(d >= D, "channel dimension");
    let z = size(c.format)?;
    let s = c.stream as usize;
    let mut v = Vec::with_capacity(n);
    for i in 0..n {
        let start = off[s] + i * stride[s] + c.offset as usize;
        let mut a = [0.; D];
        for k in 0..D {
            let p = start + k * z;
            a[k] = component(c.format, data.get(p..p + z).context("component range")?)?;
        }
        v.push(a);
    }
    Ok(Some(v))
}

/// Return exact authored 2D coordinates, never a copy of another UV set.
/// Unity's TexCoord0..7 are channel slots 4..11 in this supported layout.
pub fn uv_layer(m: &MeshPrefix<'_>, data: &[u8], layer: usize) -> Result<Option<Vec<[f32; 2]>>> {
    ensure!(layer < 8, "UV layer outside 0..8");
    let (off, stride) = layout(m, data)?;
    if let Some(c) = m.channels.get(4 + layer) {
        ensure!(matches!(c.dimension & 15, 0 | 2), "expected 2D UV channel");
    }
    channel::<2>(m, data, &off, &stride, 4 + layer, m.vertex_count as usize)
}

pub fn decode(m: &MeshPrefix<'_>, data: &[u8]) -> Result<Geometry> {
    let n = m.vertex_count as usize;
    let (off, stride) = layout(m, data)?;
    let positions = channel::<3>(m, data, &off, &stride, 0, n)?.context("missing positions")?;
    let normals = channel::<3>(m, data, &off, &stride, 1, n)?;
    let uv = channel::<2>(m, data, &off, &stride, 4, n)?;
    let w = match m.index_format {
        0 => 2,
        1 => 4,
        _ => bail!("unsupported index format"),
    };
    let mut groups = vec![];
    for s in &m.submeshes {
        ensure!(s.topology == 0, "unsupported topology {}", s.topology);
        ensure!(s.index_count % 3 == 0, "nontriangular indices");
        let start = s.first_byte as usize;
        ensure!(start % w == 0, "unaligned indices");
        let len = (s.index_count as usize)
            .checked_mul(w)
            .context("index overflow")?;
        let bytes = m
            .indices
            .get(start..start.checked_add(len).context("index overflow")?)
            .context("index range")?;
        let mut inds = vec![];
        for c in bytes.chunks_exact(w) {
            let i = if w == 2 {
                u16::from_le_bytes(c.try_into()?) as u32
            } else {
                u32::from_le_bytes(c.try_into()?)
            };
            let i = i
                .checked_add(s.base_vertex)
                .context("base vertex overflow")?;
            ensure!((i as usize) < n, "index outside vertices");
            inds.push(i);
        }
        groups.push(
            inds.chunks_exact(3)
                .map(|a| [a[0], a[1], a[2]])
                .collect::<Vec<_>>(),
        );
    }
    ensure!(groups.iter().any(|g| !g.is_empty()), "no triangles");
    Ok(Geometry {
        positions,
        normals,
        uv,
        groups,
    })
}
pub fn obj(g: &Geometry, mut w: impl Write) -> Result<()> {
    writeln!(
        w,
        "# Unity source coordinates; geometry only; no material or rig claim"
    )?;
    for p in &g.positions {
        writeln!(w, "v {} {} {}", p[0], p[1], p[2])?;
    }
    if let Some(a) = &g.uv {
        for p in a {
            writeln!(w, "vt {} {}", p[0], p[1])?;
        }
    }
    if let Some(a) = &g.normals {
        for p in a {
            writeln!(w, "vn {} {} {}", p[0], p[1], p[2])?;
        }
    }
    for (i, a) in g.groups.iter().enumerate() {
        writeln!(w, "g submesh_{i}")?;
        for f in a {
            write!(w, "f")?;
            for idx in f {
                let j = idx + 1;
                match (g.uv.is_some(), g.normals.is_some()) {
                    (true, true) => write!(w, " {j}/{j}/{j}")?,
                    (true, false) => write!(w, " {j}/{j}")?,
                    (false, true) => write!(w, " {j}//{j}")?,
                    _ => write!(w, " {j}")?,
                }
            }
            writeln!(w)?;
        }
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::mesh::{Channel, Submesh};
    #[test]
    fn triangle() {
        let mut data = vec![];
        for p in [[1f32, 2., 3.], [4., 5., 6.], [7., 8., 9.]] {
            for f in p {
                data.extend(f.to_le_bytes());
            }
        }
        let idx = [0, 0, 1, 0, 2, 0];
        let m = MeshPrefix {
            name: "a",
            submeshes: vec![Submesh {
                first_byte: 0,
                index_count: 3,
                topology: 0,
                base_vertex: 0,
                first_vertex: 0,
                vertex_count: 3,
            }],
            index_format: 0,
            indices: &idx,
            vertex_count: 3,
            channels: vec![Channel {
                stream: 0,
                offset: 0,
                format: 0,
                dimension: 3,
            }],
            vertex_data: &data,
            tail_offset: 0,
            compression: 0,
        };
        let g = decode(&m, &data).unwrap();
        assert_eq!(g.positions[1], [4., 5., 6.]);
        assert_eq!(g.groups[0], vec![[0, 1, 2]]);
        assert!(decode(&m, &data[..10]).is_err());
    }

    #[test]
    fn secondary_uv_is_optional_and_uses_aligned_vertex_stream() {
        let blank = Channel {
            stream: 0,
            offset: 0,
            format: 0,
            dimension: 0,
        };
        let mut m = MeshPrefix {
            name: "UV",
            submeshes: vec![],
            index_format: 0,
            indices: &[],
            vertex_count: 1,
            channels: vec![blank; 6],
            vertex_data: &[],
            tail_offset: 0,
            compression: 0,
        };
        m.channels[0].dimension = 3;
        m.channels[5] = Channel {
            stream: 1,
            offset: 0,
            format: 1,
            dimension: 2,
        };
        let mut data = vec![0; 16]; // position plus alignment, *not* UV0
        data.extend([0x00, 0x3c, 0x00, 0xb8]);
        assert_eq!(uv_layer(&m, &data, 1).unwrap(), Some(vec![[1., -0.5]]));
        assert!(uv_layer(&m, &data, 0).unwrap().is_none());
        assert!(uv_layer(&m, &data, 2).unwrap().is_none());
        assert!(uv_layer(&m, &data, 8).is_err());
        assert!(uv_layer(&m, &data[..19], 1).is_err());
        data[17] = 0x7c;
        assert!(uv_layer(&m, &data, 1).is_err());
        m.channels[5].dimension = 1;
        assert!(uv_layer(&m, &data, 1).is_err());
    }
}
