use anyhow::{ensure, Context, Result};
use std::io::{self, Write};
struct Bounded {
    data: Vec<u8>,
    limit: usize,
}
impl Write for Bounded {
    fn write(&mut self, b: &[u8]) -> io::Result<usize> {
        if b.len() > self.limit - self.data.len() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "LZMA output cap",
            ));
        }
        self.data.extend_from_slice(b);
        Ok(b.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
pub fn decompress(input: &[u8], expected: usize, max: usize) -> Result<Vec<u8>> {
    ensure!(expected <= max && input.len() >= 5, "LZMA size cap/header");
    let dict = u32::from_le_bytes(input[1..5].try_into()?) as usize;
    ensure!(dict <= 128 * 1024 * 1024, "LZMA dictionary cap");
    let opts = lzma_rs::decompress::Options {
        unpacked_size: lzma_rs::decompress::UnpackedSize::UseProvided(Some(expected as u64)),
        memlimit: Some(128 * 1024 * 1024),
        allow_incomplete: false,
    };
    let mut writer = Bounded {
        data: Vec::new(),
        limit: expected,
    };
    lzma_rs::lzma_decompress_with_options(&mut &input[..], &mut writer, &opts)
        .map_err(|e| anyhow::anyhow!("LZMA: {e}"))
        .context("Unity raw LZMA")?;
    ensure!(writer.data.len() == expected, "LZMA length mismatch");
    Ok(writer.data)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn raw_unity_round_trip_and_bounds() {
        let original = b"UnityFS test LZMA payload repeated repeated repeated";
        let mut compressed = Vec::new();
        lzma_rs::lzma_compress(&mut &original[..], &mut compressed).unwrap();
        let mut raw = compressed[..5].to_vec();
        raw.extend_from_slice(&compressed[13..]);
        assert_eq!(decompress(&raw, original.len(), 1024).unwrap(), original);
        assert!(decompress(&raw, original.len(), 2).is_err());
        assert!(decompress(&raw[..4], original.len(), 1024).is_err());
        assert!(decompress(&raw, original.len() + 1, 1024).is_err());
    }
}
