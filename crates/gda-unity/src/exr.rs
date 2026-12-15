//! Uncompressed single-part OpenEXR v2, half-float RGBA scanlines.
//! Copy stored bits, including negative values, subnormals and RGB at A=0:
//! no transfer function, premultiplication or normalization on this path.
use crate::{decode::texture_layout, texture::Texture};
use anyhow::{ensure, Result};

fn attribute(out: &mut Vec<u8>, key: &str, kind: &str, data: &[u8]) {
    out.extend(key.as_bytes());
    out.push(0);
    out.extend(kind.as_bytes());
    out.push(0);
    out.extend((data.len() as u32).to_le_bytes());
    out.extend(data);
}

fn header(width: u32, height: u32) -> Vec<u8> {
    let mut out = Vec::with_capacity(384);
    out.extend(20000630u32.to_le_bytes());
    out.extend(2u32.to_le_bytes());
    let mut channels = Vec::new();
    for c in b"ABGR" {
        channels.extend([*c, 0]);
        channels.extend(1u32.to_le_bytes()); // HALF
        channels.extend([0; 4]); // pLinear and reserved bytes
        channels.extend(1u32.to_le_bytes()); // xSampling
        channels.extend(1u32.to_le_bytes()); // ySampling
    }
    channels.push(0);
    attribute(&mut out, "channels", "chlist", &channels);
    attribute(&mut out, "compression", "compression", &[0]);
    let mut bounds = [0; 16];
    bounds[8..12].copy_from_slice(&(width - 1).to_le_bytes());
    bounds[12..].copy_from_slice(&(height - 1).to_le_bytes());
    attribute(&mut out, "dataWindow", "box2i", &bounds);
    attribute(&mut out, "displayWindow", "box2i", &bounds);
    attribute(&mut out, "lineOrder", "lineOrder", &[0]);
    attribute(&mut out, "pixelAspectRatio", "float", &1f32.to_le_bytes());
    attribute(&mut out, "screenWindowCenter", "v2f", &[0; 8]);
    attribute(&mut out, "screenWindowWidth", "float", &1f32.to_le_bytes());
    out.push(0);
    out
}

/// Convert just mip zero. All levels are validated and can be archived in DDS.
/// Unlike DDS, EXR scanlines start with the top row: flip once in the writer.
/// The row offset table lets BC6H blocks land directly in their final channels.
pub fn texture_exr(t: &Texture<'_>, data: &[u8]) -> Result<Vec<u8>> {
    ensure!(matches!(t.format, 17 | 24), "expected an HDR texture");
    let base = &data[..texture_layout(t, data)?[0]];
    let (w, h) = (t.width as usize, t.height as usize);
    ensure!(w * h <= (256 << 20) / 8, "decoded EXR exceeds 256 MiB");
    let mut out = header(t.width, t.height);
    let offset = out.len() + 8 * h;
    let stride = w * 8 + 8;
    out.reserve(8 * h + stride * h);
    for y in 0..h {
        out.extend(((offset + y * stride) as u64).to_le_bytes());
    }
    for y in 0..h {
        out.extend((y as u32).to_le_bytes());
        out.extend((8 * t.width).to_le_bytes());
        out.resize(out.len() + 8 * w, 0);
    }
    let mut pixel = |x: usize, y: usize, rgba: [u16; 4]| {
        let row = offset + (h - 1 - y) * stride + 8;
        for (i, v) in rgba.iter().rev().enumerate() {
            let pos = row + (i * w + x) * 2;
            out[pos..pos + 2].copy_from_slice(&v.to_le_bytes());
        }
    };
    if t.format == 17 {
        for (i, b) in base.chunks_exact(8).enumerate() {
            pixel(
                i % w,
                i / w,
                std::array::from_fn(|c| u16::from_le_bytes([b[2 * c], b[2 * c + 1]])),
            );
        }
    } else {
        let columns = w.div_ceil(4);
        for (i, block) in base.chunks_exact(16).enumerate() {
            let mut rgb = [0; 48];
            bcdec_rs::bc6h_half(block, &mut rgb, 12, false);
            let (x0, y0) = ((i % columns) * 4, (i / columns) * 4);
            for y in 0..(h - y0).min(4) {
                for x in 0..(w - x0).min(4) {
                    let p = (y * 4 + x) * 3;
                    pixel(x0 + x, y0 + y, [rgb[p], rgb[p + 1], rgb[p + 2], 0x3c00]);
                }
            }
        }
    }
    Ok(out)
}
