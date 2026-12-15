use anyhow::{bail, ensure, Context, Result};
#[derive(Debug)]
pub struct Dds {
    pub bytes: Vec<u8>,
    pub dxgi: u32,
    pub mip_sizes: Vec<usize>,
}
pub fn package(w: u32, h: u32, mips: i32, format: i32, payload: &[u8]) -> Result<Dds> {
    let (dxgi, compressed) = match format {
        10 => (71, true),  // BC1_UNORM
        12 => (77, true),  // BC3_UNORM
        24 => (95, true),  // BC6H_UF16
        25 => (98, true),  // BC7_UNORM
        17 => (10, false), // R16G16B16A16_FLOAT (archive, not Blender transport)
        _ => bail!("unsupported DDS format"),
    };
    let sizes = crate::decode::mip_layout(w, h, mips, format, payload)?;
    let levels = u32::try_from(mips)?;
    let total = payload.len();
    let mut d = Vec::with_capacity(148 + total);
    d.extend(b"DDS ");
    let flags =
        0x1007u32 | if compressed { 0x80000 } else { 0x8 } | if levels > 1 { 0x20000 } else { 0 };
    let pitch = if compressed {
        u32::try_from(sizes[0])?
    } else {
        w.checked_mul(8).context("row pitch overflow")?
    };
    for v in [124, flags, h, w, pitch, 0, levels] {
        d.extend(v.to_le_bytes());
    }
    d.extend([0; 44]);
    for v in [32u32, 4, u32::from_le_bytes(*b"DX10"), 0, 0, 0, 0, 0] {
        d.extend(v.to_le_bytes());
    }
    let caps = 0x1000u32 | if levels > 1 { 0x400008 } else { 0 };
    for v in [caps, 0, 0, 0, 0, dxgi, 3, 0, 1, 0] {
        d.extend(v.to_le_bytes());
    }
    ensure!(d.len() == 148, "invalid DDS header size");
    d.extend(payload);
    Ok(Dds {
        bytes: d,
        dxgi,
        mip_sizes: sizes,
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn preserves_bc7_payload() {
        let b = [42; 32];
        let d = package(4, 4, 2, 25, &b).unwrap();
        assert_eq!(&d.bytes[..4], b"DDS ");
        assert_eq!(d.dxgi, 98);
        assert_eq!(d.mip_sizes, vec![16, 16]);
        assert_eq!(&d.bytes[148..], &b);
        assert!(package(4, 4, 2, 25, &b[..16]).is_err());
        let mut bad_tail = b;
        bad_tail[16] = 0;
        assert!(package(4, 4, 2, 25, &bad_tail).is_err());
    }
    #[test]
    fn half_float_payload() {
        let b = [0; 32];
        let d = package(2, 2, 1, 17, &b).unwrap();
        assert_eq!(d.dxgi, 10);
        assert_eq!(&d.bytes[148..], &b);
    }
}

#[cfg(test)]
mod texture_chain_tests {
    use super::*;

    #[test]
    fn dxt_keeps_whole_block_chain_and_edge_blocks() {
        for (format, dxgi, block_bytes) in [(10, 71, 8), (12, 77, 16)] {
            let payload: Vec<_> = (0..block_bytes * 4).map(|i| i as u8).collect();
            let d = package(5, 3, 3, format, &payload).unwrap();
            assert_eq!(d.dxgi, dxgi);
            assert_eq!(d.mip_sizes, [2 * block_bytes, block_bytes, block_bytes]);
            assert_eq!(&d.bytes[148..], payload);
            assert_eq!(&d.bytes[128..132], &dxgi.to_le_bytes());
            assert_eq!(&d.bytes[20..24], &((2 * block_bytes) as u32).to_le_bytes());
            assert!(package(5, 3, 3, format, &payload[1..]).is_err());
            assert!(package(5, 3, 2, format, &payload).is_err());
        }
    }

    #[test]
    fn reserved_bc6h_mode_in_smallest_mip_is_not_black() {
        for prefix in [0b10011, 0b10111, 0b11011, 0b11111] {
            let mut data = [0u8; 3 * 16];
            data[32] = prefix | 0b11100000;
            assert!(package(4, 4, 3, 24, &data).is_err());
            data[32] = 0b00001111;
            assert!(package(4, 4, 3, 24, &data).is_ok());
        }
    }

    #[test]
    fn nonfinite_in_rgba_half_mip_is_not_finite_hdr() {
        for invalid in [0x7c00u16, 0xfc00, 0x7e01] {
            let mut data = [0u8; 24];
            data[22..].copy_from_slice(&invalid.to_le_bytes());
            assert!(package(2, 1, 2, 17, &data).is_err());
        }
    }
}
