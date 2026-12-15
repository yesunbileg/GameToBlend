use crate::texture::Texture;
use anyhow::{bail, ensure, Context, Result};

const MAX_DIMENSION: u32 = 16384;
const MAX_RGBA_BYTES: usize = 256 * 1024 * 1024;

/// Validate the entire serialized texture before decoding the top level.
/// The smaller mips are never a substitute for a missing or damaged base.
pub fn texture_rgba(t: &Texture<'_>, data: &[u8]) -> Result<Vec<u8>> {
    texture_layout(t, data)?;
    rgba(t.width, t.height, t.format, data)
}

/// Declared mip levels are a contract, not a hint. Never stop checking at mip 0:
/// Blender may choose a different level. Rows remain in Unity storage order.
pub fn texture_layout(t: &Texture<'_>, data: &[u8]) -> Result<Vec<usize>> {
    ensure!(
        t.image_count == 1 && t.dimension == 2,
        "expected a single Texture2D"
    );
    ensure!(
        t.complete_image_size as usize == data.len(),
        "completeImageSize mismatch"
    );
    if t.stream_size != 0 {
        ensure!(
            !t.stream_path.is_empty()
                && t.stream_size as usize == data.len()
                && t.inline.is_empty(),
            "invalid texture stream"
        );
    } else {
        ensure!(
            t.stream_path.is_empty() && t.stream_offset == 0 && t.inline == data,
            "invalid inline texture"
        );
    }
    mip_layout(t.width, t.height, t.mips, t.format, data)
}

pub(crate) fn mip_layout(
    width: u32,
    height: u32,
    mips: i32,
    format: i32,
    data: &[u8],
) -> Result<Vec<usize>> {
    ensure!(
        width > 0 && height > 0 && width <= MAX_DIMENSION && height <= MAX_DIMENSION,
        "unsupported dimensions"
    );
    let levels = u32::try_from(mips).context("negative mip count")?;
    ensure!(
        (1..=width.max(height).ilog2() + 1).contains(&levels),
        "invalid mip count"
    );
    let mut sizes = Vec::with_capacity(levels as usize);
    let mut expected = 0usize;
    for level in 0..levels {
        let w = (width >> level).max(1) as usize;
        let h = (height >> level).max(1) as usize;
        let len = base_mip_byte_len(w, h, format)?;
        expected = expected
            .checked_add(len)
            .context("mip chain size overflow")?;
        sizes.push(len);
    }
    ensure!(
        expected == data.len(),
        "mip chain size mismatch: expected {expected}, got {}",
        data.len()
    );
    match format {
        // Four reserved 5-bit BC6H mode prefixes otherwise decode as black.
        24 => ensure!(
            data.chunks_exact(16).all(|b| b[0] & 0b10011 != 0b10011),
            "reserved BC6H mode"
        ),
        25 => validate_bc7_modes(data)?,
        17 => ensure!(
            data.chunks_exact(2).all(|h| h[1] & 0x7c != 0x7c),
            "nonfinite RGBAHalf sample"
        ),
        _ => {}
    }
    Ok(sizes)
}

/// Decodes Unity texture base-mip bytes into tightly packed RGBA8 bytes.
///
/// Supported Unity `TextureFormat` values:
/// - `1` (`Alpha8`): RGB set to `255`, alpha from source byte.
/// - `3` (`RGB24`): 3 bytes per pixel (`R, G, B`), alpha set to `255`.
/// - `4` (`RGBA32`): 4 bytes per pixel (`R, G, B, A`).
/// - `10` (`DXT1` / `BC1`): 8 bytes per 4x4 block; supports 4-color opaque and
///   3-color + transparent (`c0 <= c1`, index `3` -> `(0, 0, 0, 0)`) modes.
/// - `12` (`DXT5` / `BC3`): 16 bytes per 4x4 block; 8-byte interpolated alpha block
///   plus 8-byte forced four-color BC1 RGB block.
/// - `25` (`BC7`): 16 bytes per 4x4 RGBA block, all eight modes.
/// - `26` (`BC4`): 8 bytes per 4x4 single-channel block; output uses explicit red
///   channel semantics (`R = value, G = 0, B = 0, A = 255`).
/// - `27` (`BC5`): 16 bytes per 4x4 two-channel block; output uses explicit RG
///   channel semantics (`R = x, G = y, B = 0, A = 255`).
///
/// Row order is preserved as stored without flipping. If `data` contains an
/// entire mip chain, only the expected base-level prefix is consumed.
pub fn rgba(width: u32, height: u32, format: i32, data: &[u8]) -> Result<Vec<u8>> {
    if width == 0 || height == 0 {
        bail!("invalid dimensions {width}x{height}: width and height must be nonzero");
    }
    if width > MAX_DIMENSION || height > MAX_DIMENSION {
        bail!("dimensions {width}x{height} exceed maximum supported dimension {MAX_DIMENSION}");
    }

    let w = width as usize;
    let h = height as usize;
    let pixel_count = w.checked_mul(h).context("pixel count overflow")?;
    let rgba_len = pixel_count
        .checked_mul(4)
        .context("RGBA byte size overflow")?;
    if rgba_len > MAX_RGBA_BYTES {
        bail!("decoded RGBA size {rgba_len} exceeds maximum {MAX_RGBA_BYTES} bytes");
    }

    ensure!(!matches!(format, 17 | 24), "HDR requires EXR, not RGBA8");
    let base_len = base_mip_byte_len(w, h, format)?;
    if data.len() < base_len {
        bail!(
            "insufficient data for format {format} at {width}x{height}: need at least {base_len} bytes, got {}",
            data.len()
        );
    }
    let base = &data[..base_len];

    let mut out = vec![0u8; rgba_len];
    match format {
        1 => decode_alpha8(base, &mut out),
        3 => decode_rgb24(base, &mut out),
        4 => decode_rgba32(base, &mut out),
        10 => decode_bc1(base, w, h, &mut out)?,
        12 => decode_bc3(base, w, h, &mut out)?,
        25 => decode_bc7(base, w, h, &mut out)?,
        26 => decode_bc4(base, w, h, &mut out)?,
        27 => decode_bc5(base, w, h, &mut out)?,
        _ => bail!("unsupported Unity texture format: {format}"),
    }

    Ok(out)
}

fn base_mip_byte_len(width: usize, height: usize, format: i32) -> Result<usize> {
    let pixels = width.checked_mul(height).context("pixel count overflow")?;
    match format {
        1 => Ok(pixels),
        3 => pixels.checked_mul(3).context("RGB24 byte length overflow"),
        4 => pixels.checked_mul(4).context("RGBA32 byte length overflow"),
        17 => pixels
            .checked_mul(8)
            .context("RGBAHalf byte length overflow"),
        10 | 26 => {
            let (bx, by) = block_dims(width, height);
            let blocks = bx.checked_mul(by).context("block count overflow")?;
            blocks
                .checked_mul(8)
                .context("8-byte block buffer overflow")
        }
        12 | 24 | 25 | 27 => {
            let (bx, by) = block_dims(width, height);
            let blocks = bx.checked_mul(by).context("block count overflow")?;
            blocks
                .checked_mul(16)
                .context("16-byte block buffer overflow")
        }
        _ => bail!("unsupported Unity texture format: {format}"),
    }
}

#[inline]
fn block_dims(width: usize, height: usize) -> (usize, usize) {
    (width.div_ceil(4), height.div_ceil(4))
}

fn decode_alpha8(src: &[u8], out: &mut [u8]) {
    for (i, &a) in src.iter().enumerate() {
        let dst = i * 4;
        out[dst] = 255;
        out[dst + 1] = 255;
        out[dst + 2] = 255;
        out[dst + 3] = a;
    }
}

fn decode_rgb24(src: &[u8], out: &mut [u8]) {
    for (i, chunk) in src.chunks_exact(3).enumerate() {
        let dst = i * 4;
        out[dst] = chunk[0];
        out[dst + 1] = chunk[1];
        out[dst + 2] = chunk[2];
        out[dst + 3] = 255;
    }
}

fn decode_rgba32(src: &[u8], out: &mut [u8]) {
    out.copy_from_slice(src);
}

#[inline]
fn expand_rgb565(c: u16) -> [u8; 3] {
    let r5 = ((c >> 11) & 0x1F) as u8;
    let g6 = ((c >> 5) & 0x3F) as u8;
    let b5 = (c & 0x1F) as u8;
    let r = (r5 << 3) | (r5 >> 2);
    let g = (g6 << 2) | (g6 >> 4);
    let b = (b5 << 3) | (b5 >> 2);
    [r, g, b]
}

#[inline]
fn lerp_channel(a: u8, b: u8, num: u32, den: u32) -> u8 {
    let a = a as u32;
    let b = b as u32;
    (((a * (den - num)) + (b * num) + (den / 2)) / den) as u8
}

fn build_bc1_palette(c0_raw: u16, c1_raw: u16, force_four_color: bool) -> [[u8; 4]; 4] {
    let c0 = expand_rgb565(c0_raw);
    let c1 = expand_rgb565(c1_raw);
    let p0 = [c0[0], c0[1], c0[2], 255];
    let p1 = [c1[0], c1[1], c1[2], 255];

    if force_four_color || c0_raw > c1_raw {
        let p2 = [
            lerp_channel(c0[0], c1[0], 1, 3),
            lerp_channel(c0[1], c1[1], 1, 3),
            lerp_channel(c0[2], c1[2], 1, 3),
            255,
        ];
        let p3 = [
            lerp_channel(c0[0], c1[0], 2, 3),
            lerp_channel(c0[1], c1[1], 2, 3),
            lerp_channel(c0[2], c1[2], 2, 3),
            255,
        ];
        [p0, p1, p2, p3]
    } else {
        let p2 = [
            lerp_channel(c0[0], c1[0], 1, 2),
            lerp_channel(c0[1], c1[1], 1, 2),
            lerp_channel(c0[2], c1[2], 1, 2),
            255,
        ];
        let p3 = [0, 0, 0, 0];
        [p0, p1, p2, p3]
    }
}

fn decode_bc1_block_rgb(block: &[u8; 8], force_four_color: bool) -> [[u8; 4]; 16] {
    let c0_raw = u16::from_le_bytes([block[0], block[1]]);
    let c1_raw = u16::from_le_bytes([block[2], block[3]]);
    let indices = u32::from_le_bytes([block[4], block[5], block[6], block[7]]);
    let palette = build_bc1_palette(c0_raw, c1_raw, force_four_color);

    let mut pixels = [[0u8; 4]; 16];
    for i in 0..16 {
        let idx = ((indices >> (i * 2)) & 0x3) as usize;
        pixels[i] = palette[idx];
    }
    pixels
}

fn build_alpha_palette(a0: u8, a1: u8) -> [u8; 8] {
    let mut pal = [0u8; 8];
    pal[0] = a0;
    pal[1] = a1;
    if a0 > a1 {
        pal[2] = lerp_channel(a0, a1, 1, 7);
        pal[3] = lerp_channel(a0, a1, 2, 7);
        pal[4] = lerp_channel(a0, a1, 3, 7);
        pal[5] = lerp_channel(a0, a1, 4, 7);
        pal[6] = lerp_channel(a0, a1, 5, 7);
        pal[7] = lerp_channel(a0, a1, 6, 7);
    } else {
        pal[2] = lerp_channel(a0, a1, 1, 5);
        pal[3] = lerp_channel(a0, a1, 2, 5);
        pal[4] = lerp_channel(a0, a1, 3, 5);
        pal[5] = lerp_channel(a0, a1, 4, 5);
        pal[6] = 0;
        pal[7] = 255;
    }
    pal
}

fn decode_alpha_block(block: &[u8; 8]) -> [u8; 16] {
    let a0 = block[0];
    let a1 = block[1];
    let palette = build_alpha_palette(a0, a1);

    // 48-bit little-endian index stream across bytes 2..8.
    let mut bits: u64 = 0;
    for (i, &b) in block[2..8].iter().enumerate() {
        bits |= (b as u64) << (i * 8);
    }

    let mut alphas = [0u8; 16];
    for i in 0..16 {
        let idx = ((bits >> (i * 3)) & 0x7) as usize;
        alphas[i] = palette[idx];
    }
    alphas
}

fn decode_bc1(src: &[u8], width: usize, height: usize, out: &mut [u8]) -> Result<()> {
    let (bx_count, by_count) = block_dims(width, height);
    for by in 0..by_count {
        for bx in 0..bx_count {
            let b_idx = by * bx_count + bx;
            let start = b_idx * 8;
            let block: &[u8; 8] = src[start..start + 8]
                .try_into()
                .context("invalid BC1 block slice")?;
            let pixels = decode_bc1_block_rgb(block, false);
            write_block_to_rgba(pixels, bx, by, width, height, out);
        }
    }
    Ok(())
}

fn decode_bc3(src: &[u8], width: usize, height: usize, out: &mut [u8]) -> Result<()> {
    let (bx_count, by_count) = block_dims(width, height);
    for by in 0..by_count {
        for bx in 0..bx_count {
            let b_idx = by * bx_count + bx;
            let start = b_idx * 16;
            let alpha_bytes: &[u8; 8] = src[start..start + 8]
                .try_into()
                .context("invalid BC3 alpha block slice")?;
            let color_bytes: &[u8; 8] = src[start + 8..start + 16]
                .try_into()
                .context("invalid BC3 color block slice")?;

            let alphas = decode_alpha_block(alpha_bytes);
            let mut pixels = decode_bc1_block_rgb(color_bytes, true);
            for i in 0..16 {
                pixels[i][3] = alphas[i];
            }
            write_block_to_rgba(pixels, bx, by, width, height, out);
        }
    }
    Ok(())
}

// All callers have checked the exact block count. A BC7 mode starts with
// 0..7 zero bits followed by a one. Some decoders silently return transparent
// black for the reserved prefix, which would look like valid texture data.
pub(crate) fn validate_bc7_modes(src: &[u8]) -> Result<()> {
    ensure!(
        src.chunks_exact(16).all(|block| block[0] != 0),
        "reserved BC7 mode"
    );
    Ok(())
}

fn decode_bc7(src: &[u8], width: usize, height: usize, out: &mut [u8]) -> Result<()> {
    validate_bc7_modes(src)?;
    let (columns, _) = block_dims(width, height);
    for (i, block) in src.chunks_exact(16).enumerate() {
        let mut pixels = [[0u8; 4]; 16];
        bcdec_rs::bc7(block, pixels.as_flattened_mut(), 16);
        write_block_to_rgba(pixels, i % columns, i / columns, width, height, out);
    }
    Ok(())
}

fn decode_bc4(src: &[u8], width: usize, height: usize, out: &mut [u8]) -> Result<()> {
    let (bx_count, by_count) = block_dims(width, height);
    for by in 0..by_count {
        for bx in 0..bx_count {
            let b_idx = by * bx_count + bx;
            let start = b_idx * 8;
            let block: &[u8; 8] = src[start..start + 8]
                .try_into()
                .context("invalid BC4 block slice")?;
            let values = decode_alpha_block(block);
            let mut pixels = [[0u8; 4]; 16];
            for i in 0..16 {
                pixels[i] = [values[i], 0, 0, 255];
            }
            write_block_to_rgba(pixels, bx, by, width, height, out);
        }
    }
    Ok(())
}

fn decode_bc5(src: &[u8], width: usize, height: usize, out: &mut [u8]) -> Result<()> {
    let (bx_count, by_count) = block_dims(width, height);
    for by in 0..by_count {
        for bx in 0..bx_count {
            let b_idx = by * bx_count + bx;
            let start = b_idx * 16;
            let x_bytes: &[u8; 8] = src[start..start + 8]
                .try_into()
                .context("invalid BC5 X block slice")?;
            let y_bytes: &[u8; 8] = src[start + 8..start + 16]
                .try_into()
                .context("invalid BC5 Y block slice")?;
            let xs = decode_alpha_block(x_bytes);
            let ys = decode_alpha_block(y_bytes);
            let mut pixels = [[0u8; 4]; 16];
            for i in 0..16 {
                pixels[i] = [xs[i], ys[i], 0, 255];
            }
            write_block_to_rgba(pixels, bx, by, width, height, out);
        }
    }
    Ok(())
}

#[inline]
fn write_block_to_rgba(
    pixels: [[u8; 4]; 16],
    bx: usize,
    by: usize,
    width: usize,
    height: usize,
    out: &mut [u8],
) {
    let max_py = (height - by * 4).min(4);
    let max_px = (width - bx * 4).min(4);
    for py in 0..max_py {
        let y = by * 4 + py;
        for px in 0..max_px {
            let x = bx * 4 + px;
            let rgba = pixels[py * 4 + px];
            let dst = (y * width + x) * 4;
            out[dst] = rgba[0];
            out[dst + 1] = rgba[1];
            out[dst + 2] = rgba[2];
            out[dst + 3] = rgba[3];
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bc7_block(mode: u8) -> [u8; 16] {
        let mut bytes = std::array::from_fn(|i| i as u8);
        bytes[0] = 1 << mode;
        bytes
    }

    #[test]
    fn bc7_all_modes_keep_rgba_and_row_order() {
        // First texel of each synthetic block, checked with Pillow's BCN decoder.
        let expected = [
            [113, 5, 120, 255],
            [12, 34, 56, 255],
            [22, 55, 50, 255],
            [1, 58, 91, 255],
            [49, 16, 5, 88],
            [2, 24, 161, 193],
            [7, 69, 48, 8],
            [44, 32, 153, 64],
        ];
        for (mode, first) in expected.iter().enumerate() {
            let pixels = rgba(4, 4, 25, &bc7_block(mode as u8)).unwrap();
            assert_eq!(&pixels[..4], first);
        }
        let data = [bc7_block(0), bc7_block(2), bc7_block(4), bc7_block(6)].concat();
        let pixels = rgba(5, 5, 25, &data).unwrap();
        assert_eq!(pixels.len(), 100);
        for (i, mode) in [(0, 0), (4, 2), (20, 4), (24, 6)] {
            assert_eq!(&pixels[i * 4..i * 4 + 4], &expected[mode]);
        }
        assert_eq!(&pixels[72..76], &[140, 8, 140, 255]);
    }

    #[test]
    fn bc7_rejects_reserved_mode_and_short_blocks() {
        assert!(rgba(4, 4, 25, &[0; 16]).is_err());
        assert!(rgba(5, 4, 25, &[1; 31]).is_err());
    }

    fn pack_rgb565(r: u8, g: u8, b: u8) -> u16 {
        let r5 = ((r >> 3) & 0x1F) as u16;
        let g6 = ((g >> 2) & 0x3F) as u16;
        let b5 = ((b >> 3) & 0x1F) as u16;
        (r5 << 11) | (g6 << 5) | b5
    }

    fn make_bc1_block(c0: u16, c1: u16, indices: [u8; 16]) -> [u8; 8] {
        let mut block = [0u8; 8];
        block[0..2].copy_from_slice(&c0.to_le_bytes());
        block[2..4].copy_from_slice(&c1.to_le_bytes());
        let mut packed: u32 = 0;
        for (i, &idx) in indices.iter().enumerate() {
            packed |= ((idx & 0x3) as u32) << (i * 2);
        }
        block[4..8].copy_from_slice(&packed.to_le_bytes());
        block
    }

    fn make_alpha_block(a0: u8, a1: u8, indices: [u8; 16]) -> [u8; 8] {
        let mut block = [0u8; 8];
        block[0] = a0;
        block[1] = a1;
        let mut bits: u64 = 0;
        for (i, &idx) in indices.iter().enumerate() {
            bits |= ((idx & 0x7) as u64) << (i * 3);
        }
        for i in 0..6 {
            block[2 + i] = ((bits >> (i * 8)) & 0xFF) as u8;
        }
        block
    }

    #[test]
    fn raw_alpha8_rgb24_rgba32_and_mip_prefix() {
        // 2x2 Alpha8 with trailing mip bytes.
        let a8_with_mips = vec![10u8, 80, 160, 250, 99, 98, 97];
        let out_a8 = rgba(2, 2, 1, &a8_with_mips).unwrap();
        assert_eq!(
            out_a8,
            vec![255, 255, 255, 10, 255, 255, 255, 80, 255, 255, 255, 160, 255, 255, 255, 250,]
        );

        // 2x2 RGB24 preserves stored row order without flipping.
        let rgb24_data = vec![
            1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 255, 255, 255, // extra mip byte ignored
        ];
        let out_rgb = rgba(2, 2, 3, &rgb24_data).unwrap();
        assert_eq!(
            out_rgb,
            vec![1, 2, 3, 255, 4, 5, 6, 255, 7, 8, 9, 255, 10, 11, 12, 255,]
        );

        // 1x2 RGBA32.
        let rgba32_data = vec![11, 22, 33, 44, 55, 66, 77, 88];
        let out_rgba = rgba(1, 2, 4, &rgba32_data).unwrap();
        assert_eq!(out_rgba, rgba32_data);
    }

    #[test]
    fn bc1_transparent_and_opaque_edge_block() {
        // Transparent mode: c0 <= c1 -> index 3 is transparent black (0, 0, 0, 0).
        let c0_low = pack_rgb565(0, 0, 0);
        let c1_high = pack_rgb565(248, 252, 248);
        assert!(c0_low < c1_high);

        let mut indices = [0u8; 16];
        indices[0] = 0; // c0
        indices[1] = 1; // c1
        indices[2] = 2; // 1/2 midpoint
        indices[3] = 3; // transparent

        let block = make_bc1_block(c0_low, c1_high, indices);
        let out = rgba(4, 4, 10, &block).unwrap();
        assert_eq!(&out[0..4], &[0, 0, 0, 255]);
        assert_eq!(&out[4..8], &[255, 255, 255, 255]);
        assert_eq!(&out[8..12], &[128, 128, 128, 255]);
        assert_eq!(&out[12..16], &[0, 0, 0, 0]);

        // Opaque 4-color mode: c0 > c1 -> index 3 is 2/3 c1 + 1/3 c0.
        let c0_high = pack_rgb565(248, 0, 0);
        let c1_low = pack_rgb565(0, 0, 0);
        assert!(c0_high > c1_low);
        let mut opaque_idx = [0u8; 16];
        opaque_idx[0] = 3;
        let opaque_block = make_bc1_block(c0_high, c1_low, opaque_idx);
        let out_opaque = rgba(4, 4, 10, &opaque_block).unwrap();
        assert_eq!(&out_opaque[0..4], &[85, 0, 0, 255]);
    }

    #[test]
    fn bc3_alpha_edge_modes_and_forced_four_color_bc1() {
        // Alpha edge mode a0 <= a1: indices 6 -> 0, 7 -> 255.
        let mut a_idx_low = [0u8; 16];
        a_idx_low[0] = 0; // 20
        a_idx_low[1] = 1; // 120
        a_idx_low[2] = 6; // 0
        a_idx_low[3] = 7; // 255
        let alpha_low = make_alpha_block(20, 120, a_idx_low);

        // Even when c0 <= c1, BC3 forces 4-color mode (index 3 is interpolated, not transparent).
        let c0 = pack_rgb565(0, 0, 0);
        let c1 = pack_rgb565(248, 252, 248);
        let mut c_idx = [0u8; 16];
        c_idx[3] = 3;
        let color = make_bc1_block(c0, c1, c_idx);

        let mut bc3_block = [0u8; 16];
        bc3_block[0..8].copy_from_slice(&alpha_low);
        bc3_block[8..16].copy_from_slice(&color);

        let out = rgba(4, 4, 12, &bc3_block).unwrap();
        assert_eq!(out[3], 20);
        assert_eq!(out[7], 120);
        assert_eq!(out[11], 0);
        assert_eq!(out[15], 255);
        assert_eq!(&out[12..16], &[170, 170, 170, 255]);

        // Alpha edge mode a0 > a1: 8-alpha interpolation.
        let mut a_idx_high = [0u8; 16];
        a_idx_high[0] = 0; // 255
        a_idx_high[1] = 1; // 0
        a_idx_high[2] = 4; // 4/7 * 255 + 3/7 * 0 = 146
        let alpha_high = make_alpha_block(255, 0, a_idx_high);
        bc3_block[0..8].copy_from_slice(&alpha_high);
        let out_high = rgba(4, 4, 12, &bc3_block).unwrap();
        assert_eq!(out_high[3], 255);
        assert_eq!(out_high[7], 0);
        assert_eq!(out_high[11], 146);
    }

    #[test]
    fn bc4_bc5_non_block_crop_and_validation() {
        // Non-multiple-of-4 dimensions (3x2) crop to 3x2 from a single 4x4 block.
        let mut bc4_idx = [0u8; 16];
        bc4_idx[0] = 0; // 200
        bc4_idx[5] = 1; // 50
        let bc4_block = make_alpha_block(200, 50, bc4_idx);
        let out_bc4 = rgba(3, 2, 26, &bc4_block).unwrap();
        assert_eq!(out_bc4.len(), 3 * 2 * 4);
        assert_eq!(&out_bc4[0..4], &[200, 0, 0, 255]);
        // Pixel (1, 1) -> index 5 in 4x4 block.
        let p11 = (1 * 3 + 1) * 4;
        assert_eq!(&out_bc4[p11..p11 + 4], &[50, 0, 0, 255]);

        // BC5 explicit RG semantics (G and B = 0, A = 255).
        let mut x_idx = [0u8; 16];
        x_idx[0] = 0; // 180
        let mut y_idx = [0u8; 16];
        y_idx[0] = 0; // 90
        let mut bc5_block = [0u8; 16];
        bc5_block[0..8].copy_from_slice(&make_alpha_block(180, 10, x_idx));
        bc5_block[8..16].copy_from_slice(&make_alpha_block(90, 20, y_idx));
        let out_bc5 = rgba(4, 4, 27, &bc5_block).unwrap();
        assert_eq!(&out_bc5[0..4], &[180, 90, 0, 255]);

        // Validation errors: zero size, oversize dim, unsupported format, truncated data.
        assert!(rgba(0, 4, 10, &bc4_block).is_err());
        assert!(rgba(4, 0, 10, &bc4_block).is_err());
        assert!(rgba(16385, 4, 1, &[0u8; 16]).is_err());
        assert!(rgba(4, 4, 99, &bc4_block).is_err());
        assert!(rgba(4, 4, 10, &[0u8; 7]).is_err());
    }
}
