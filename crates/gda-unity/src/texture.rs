use anyhow::{bail, ensure, Context, Result};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Texture<'a> {
    pub name: &'a str,
    pub width: u32,
    pub height: u32,
    pub complete_image_size: u32,
    pub format: i32,
    pub mips: i32,
    pub image_count: i32,
    pub dimension: i32,
    pub color_space: i32,
    pub filter_mode: i32,
    pub wrap_u: i32,
    pub wrap_v: i32,
    pub inline: &'a [u8],
    pub stream_offset: u32,
    pub stream_size: u32,
    pub stream_path: &'a str,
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
        let slice = &self.buf[self.pos..self.pos + len];
        self.pos += len;
        Ok(slice)
    }

    fn align4(&mut self) -> Result<()> {
        let rem = self.pos % 4;
        if rem != 0 {
            let pad = 4 - rem;
            let _ = self
                .take(pad)
                .context("unexpected EOF during 4-byte alignment")?;
        }
        Ok(())
    }

    fn read_i32(&mut self) -> Result<i32> {
        let bytes = self.take(4).context("failed to read i32")?;
        Ok(i32::from_le_bytes(bytes.try_into().unwrap()))
    }

    fn read_u32(&mut self) -> Result<u32> {
        let bytes = self.take(4).context("failed to read u32")?;
        Ok(u32::from_le_bytes(bytes.try_into().unwrap()))
    }

    fn read_bool(&mut self) -> Result<bool> {
        let bytes = self.take(1).context("failed to read bool")?;
        match bytes[0] {
            0 => Ok(false),
            1 => Ok(true),
            other => bail!("invalid bool value: {}", other),
        }
    }

    fn read_aligned_str(&mut self) -> Result<&'a str> {
        let len_i32 = self.read_i32().context("failed to read string length")?;
        ensure!(len_i32 >= 0, "negative string length: {}", len_i32);
        let len = len_i32 as usize;
        let bytes = self
            .take(len)
            .context("failed to read string UTF-8 bytes")?;
        let s = std::str::from_utf8(bytes).context("invalid UTF-8 in string")?;
        self.align4().context("failed to align after string")?;
        Ok(s)
    }
}

pub fn parse(raw: &[u8]) -> Result<Texture<'_>> {
    let mut r = Reader::new(raw);

    let name = r
        .read_aligned_str()
        .context("failed to read Texture2D name")?;
    let _forced_fallback_format = r
        .read_i32()
        .context("failed to read forcedFallbackFormat")?;
    let _downscale_fallback = r.read_bool().context("failed to read downscaleFallback")?;
    r.align4()
        .context("failed to align after downscaleFallback")?;

    let width_i32 = r.read_i32().context("failed to read width")?;
    let height_i32 = r.read_i32().context("failed to read height")?;
    let complete_image_size_i32 = r.read_i32().context("failed to read completeImageSize")?;
    let format = r.read_i32().context("failed to read format")?;
    let mips = r.read_i32().context("failed to read mipCount")?;

    ensure!(width_i32 >= 0, "negative width: {}", width_i32);
    ensure!(height_i32 >= 0, "negative height: {}", height_i32);
    ensure!(
        complete_image_size_i32 >= 0,
        "negative completeImageSize: {}",
        complete_image_size_i32
    );

    let width = width_i32 as u32;
    let height = height_i32 as u32;

    let _is_readable = r.read_bool().context("failed to read isReadable")?;
    let _read_allowed = r.read_bool().context("failed to read readAllowed")?;
    let _streaming_mipmaps = r.read_bool().context("failed to read streamingMipmaps")?;
    let _as_hcg = r.read_bool().context("failed to read ashcg")?;
    r.align4().context("failed to align after four bools")?;

    let _streaming_mipmaps_priority = r
        .read_i32()
        .context("failed to read streamingMipmapsPriority")?;
    let image_count = r.read_i32().context("failed to read imageCount")?;
    let dimension = r.read_i32().context("failed to read textureDimension")?;

    // Unity 2019.4 GLTextureSettings: filter, anisotropy, mip bias, U/V/W.
    // Retain unknown codes for inspection; only a reviewed sampler may render.
    let filter_mode = r.read_i32().context("texture filter mode")?;
    r.take(8).context("texture anisotropy/mip bias")?;
    let wrap_u = r.read_i32().context("wrap U")?;
    let wrap_v = r.read_i32().context("wrap V")?;
    r.take(4).context("wrap W")?;

    let _lightmap_format = r.read_i32().context("failed to read lightmapFormat")?;
    let color_space = r.read_i32().context("failed to read colorSpace")?;

    let data_len_i32 = r.read_i32().context("failed to read image data length")?;
    ensure!(
        data_len_i32 >= 0,
        "negative image data size: {}",
        data_len_i32
    );
    let data_len = data_len_i32 as usize;
    let inline = r
        .take(data_len)
        .context("failed to read inline image data")?;
    r.align4()
        .context("failed to align after inline image data")?;

    let stream_offset = r.read_u32().context("failed to read streaming offset")?;
    let stream_size = r.read_u32().context("failed to read streaming size")?;
    let stream_path = r
        .read_aligned_str()
        .context("failed to read streaming path")?;

    ensure!(
        r.pos == raw.len(),
        "trailing unconsumed bytes: consumed {} of {} bytes",
        r.pos,
        raw.len()
    );

    let has_inline = !inline.is_empty();
    let has_stream = stream_size > 0;
    if has_inline && has_stream {
        bail!(
            "texture has both inline data ({} bytes) and streamed payload ({} bytes)",
            inline.len(),
            stream_size
        );
    }

    Ok(Texture {
        name,
        width,
        height,
        complete_image_size: complete_image_size_i32 as u32,
        format,
        mips,
        image_count,
        dimension,
        color_space,
        filter_mode,
        wrap_u,
        wrap_v,
        inline,
        stream_offset,
        stream_size,
        stream_path,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Builder {
        buf: Vec<u8>,
    }

    impl Builder {
        fn new() -> Self {
            Self { buf: Vec::new() }
        }

        fn align4(&mut self) {
            while self.buf.len() % 4 != 0 {
                self.buf.push(0);
            }
        }

        fn push_i32(&mut self, v: i32) {
            self.buf.extend_from_slice(&v.to_le_bytes());
        }

        fn push_u32(&mut self, v: u32) {
            self.buf.extend_from_slice(&v.to_le_bytes());
        }

        fn push_bool(&mut self, v: bool) {
            self.buf.push(if v { 1 } else { 0 });
        }

        fn push_raw_byte(&mut self, b: u8) {
            self.buf.push(b);
        }

        fn push_aligned_str(&mut self, s: &str) {
            self.push_i32(s.len() as i32);
            self.buf.extend_from_slice(s.as_bytes());
            self.align4();
        }

        fn push_header_up_to_data(
            &mut self,
            name: &str,
            forced_fallback_format: i32,
            downscale_fallback: bool,
            width: i32,
            height: i32,
            complete_image_size: i32,
            format: i32,
            mip_count: i32,
            bools: [bool; 4],
            streaming_mipmaps_priority: i32,
            image_count: i32,
            texture_dimension: i32,
            settings: [u8; 24],
            lightmap_format: i32,
            color_space: i32,
        ) {
            self.push_aligned_str(name);
            self.push_i32(forced_fallback_format);
            self.push_bool(downscale_fallback);
            self.align4();
            self.push_i32(width);
            self.push_i32(height);
            self.push_i32(complete_image_size);
            self.push_i32(format);
            self.push_i32(mip_count);
            for b in bools {
                self.push_bool(b);
            }
            self.align4();
            self.push_i32(streaming_mipmaps_priority);
            self.push_i32(image_count);
            self.push_i32(texture_dimension);
            self.buf.extend_from_slice(&settings);
            self.push_i32(lightmap_format);
            self.push_i32(color_space);
        }

        fn push_data_and_stream(
            &mut self,
            inline_data: &[u8],
            stream_offset: u32,
            stream_size: u32,
            stream_path: &str,
        ) {
            self.push_i32(inline_data.len() as i32);
            self.buf.extend_from_slice(inline_data);
            self.align4();
            self.push_u32(stream_offset);
            self.push_u32(stream_size);
            self.push_aligned_str(stream_path);
        }

        fn build(self) -> Vec<u8> {
            self.buf
        }
    }

    #[test]
    fn bc7_preview_requires_the_complete_declared_mip_chain() {
        // 5x3 occupies two blocks. The 2x1 and 1x1 mips each take one block.
        fn preview(size: i32, mips: i32, payload: &[u8]) -> Result<Vec<u8>> {
            let mut b = Builder::new();
            b.push_header_up_to_data(
                "Test", 0, false, 5, 3, size, 25, mips, [false; 4], 0, 1, 2, [0; 24], 0, 1,
            );
            b.push_data_and_stream(&[], 0, payload.len() as u32, "test.resS");
            let bytes = b.build();
            crate::decode::texture_rgba(&parse(&bytes)?, payload)
        }
        let data = [0x40; 64];
        let pixels = preview(64, 3, &data).unwrap();
        assert_eq!(pixels.len(), 5 * 3 * 4);
        assert_eq!(preview(32, 1, &data[..32]).unwrap(), pixels);
        assert!(preview(32, 3, &data[..32]).is_err());
        assert!(preview(64, 1, &data).is_err());
        assert!(preview(32, 3, &data).is_err());
        for bad in [-1, 0, 4, i32::MAX] {
            assert!(preview(64, bad, &data).is_err());
        }
        let mut invalid = data;
        invalid[48] = 0;
        assert!(preview(64, 3, &invalid).is_err());
    }
    #[test]
    fn parses_synthetic_inline_texture() {
        let mut b = Builder::new();
        let inline_bytes = [0xDE, 0xAD, 0xBE, 0xEF, 0x11];
        b.push_header_up_to_data(
            "AlbedoTex",
            -1,
            false,
            64,
            128,
            5,
            4, // RGBA32
            1,
            [true, false, false, false],
            0,
            1,
            2, // Tex2D
            [0xAA; 24],
            6,
            1, // Linear
        );
        b.push_data_and_stream(&inline_bytes, 0, 0, "");
        let raw = b.build();

        let tex = parse(&raw).expect("expected inline texture to parse");
        assert_eq!(tex.name, "AlbedoTex");
        assert_eq!(tex.width, 64);
        assert_eq!(tex.height, 128);
        assert_eq!(tex.format, 4);
        assert_eq!(tex.mips, 1);
        assert_eq!(tex.image_count, 1);
        assert_eq!(tex.dimension, 2);
        assert_eq!(tex.color_space, 1);
        assert_eq!(tex.inline, &inline_bytes);
        assert_eq!(tex.stream_offset, 0);
        assert_eq!(tex.stream_size, 0);
        assert_eq!(tex.stream_path, "");
    }

    #[test]
    fn parses_synthetic_streamed_texture() {
        let mut b = Builder::new();
        b.push_header_up_to_data(
            "StreamedMap",
            0,
            true,
            2048,
            2048,
            1048576,
            12, // DXT5
            11,
            [false, true, true, false],
            5,
            1,
            2,
            [0x55; 24],
            6,
            0, // Gamma
        );
        b.push_data_and_stream(&[], 4096, 1048576, "sharedassets0.resource");
        let raw = b.build();

        let tex = parse(&raw).expect("expected streamed texture to parse");
        assert_eq!(tex.name, "StreamedMap");
        assert_eq!(tex.width, 2048);
        assert_eq!(tex.height, 2048);
        assert_eq!(tex.format, 12);
        assert_eq!(tex.mips, 11);
        assert_eq!(tex.image_count, 1);
        assert_eq!(tex.dimension, 2);
        assert_eq!(tex.color_space, 0);
        assert!(tex.inline.is_empty());
        assert_eq!(tex.stream_offset, 4096);
        assert_eq!(tex.stream_size, 1048576);
        assert_eq!(tex.stream_path, "sharedassets0.resource");
    }

    #[test]
    fn sampler_is_read_from_its_own_ordered_fields() {
        let mut b = Builder::new();
        let mut settings = [0u8; 24];
        for (i, n) in [2i32, 8, 0x3e800000, 1, 0, 2].iter().enumerate() {
            settings[i * 4..i * 4 + 4].copy_from_slice(&n.to_le_bytes());
        }
        b.push_header_up_to_data(
            "Sampler", -1, false, 1, 1, 4, 4, 1, [false; 4], 0, 1, 2, settings, 6, 1,
        );
        b.push_data_and_stream(&[1, 2, 3, 4], 0, 0, "");
        let raw = b.build();
        let t = parse(&raw).unwrap();
        assert_eq!((t.filter_mode, t.wrap_u, t.wrap_v), (2, 1, 0));
    }

    #[test]
    fn permits_zero_dimension_empty_texture() {
        let mut b = Builder::new();
        b.push_header_up_to_data(
            "EmptyZeroDim",
            -1,
            false,
            0,
            0,
            0,
            4,
            0,
            [false, false, false, false],
            0,
            0,
            2,
            [0; 24],
            6,
            0,
        );
        b.push_data_and_stream(&[], 0, 0, "");
        let raw = b.build();

        let tex = parse(&raw).expect("zero-dimension empty texture should be permitted");
        assert_eq!(tex.width, 0);
        assert_eq!(tex.height, 0);
        assert!(tex.inline.is_empty());
        assert_eq!(tex.stream_size, 0);
    }

    #[test]
    fn rejects_both_inline_and_stream_payload() {
        let mut b = Builder::new();
        b.push_header_up_to_data(
            "BothPayloads",
            -1,
            false,
            16,
            16,
            4,
            4,
            1,
            [false; 4],
            0,
            1,
            2,
            [0; 24],
            6,
            0,
        );
        b.push_data_and_stream(&[1, 2, 3, 4], 128, 64, "archive.resS");
        let raw = b.build();

        let err = parse(&raw).unwrap_err();
        assert!(err.to_string().contains("both inline data"));
    }

    #[test]
    fn rejects_negative_sizes_and_dimensions() {
        // Negative data length
        let mut b1 = Builder::new();
        b1.push_header_up_to_data(
            "NegData", -1, false, 8, 8, 0, 4, 1, [false; 4], 0, 1, 2, [0; 24], 6, 0,
        );
        b1.push_i32(-4);
        assert!(parse(&b1.build()).is_err());

        // Negative completeImageSize
        let mut b2 = Builder::new();
        b2.push_header_up_to_data(
            "NegCompleteSize",
            -1,
            false,
            8,
            8,
            -1,
            4,
            1,
            [false; 4],
            0,
            1,
            2,
            [0; 24],
            6,
            0,
        );
        b2.push_data_and_stream(&[], 0, 0, "");
        assert!(parse(&b2.build()).is_err());

        // Negative width
        let mut b3 = Builder::new();
        b3.push_header_up_to_data(
            "NegWidth", -1, false, -2, 8, 0, 4, 1, [false; 4], 0, 1, 2, [0; 24], 6, 0,
        );
        b3.push_data_and_stream(&[], 0, 0, "");
        assert!(parse(&b3.build()).is_err());
    }

    #[test]
    fn rejects_trailing_bytes() {
        let mut b = Builder::new();
        b.push_header_up_to_data(
            "Trailing", -1, false, 4, 4, 0, 4, 1, [false; 4], 0, 1, 2, [0; 24], 6, 0,
        );
        b.push_data_and_stream(&[], 0, 0, "");
        b.push_raw_byte(0xFF);
        let raw = b.build();

        let err = parse(&raw).unwrap_err();
        assert!(err.to_string().contains("trailing unconsumed bytes"));
    }

    #[test]
    fn rejects_truncated_inputs() {
        let mut b = Builder::new();
        b.push_header_up_to_data(
            "TruncatedTex",
            -1,
            false,
            32,
            32,
            8,
            4,
            1,
            [true, false, false, false],
            0,
            1,
            2,
            [0; 24],
            6,
            1,
        );
        b.push_data_and_stream(&[1, 2, 3, 4, 5, 6, 7, 8], 0, 0, "data.resS");
        let full = b.build();

        for cut in 0..full.len() {
            assert!(
                parse(&full[..cut]).is_err(),
                "expected truncation error at byte length {}",
                cut
            );
        }
    }
}
