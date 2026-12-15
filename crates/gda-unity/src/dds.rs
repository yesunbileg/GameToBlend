use anyhow::{bail, ensure, Context, Result};
#[derive(Debug)]
pub struct Dds {
    pub bytes: Vec<u8>,
    pub dxgi: u32,
    pub mip_sizes: Vec<usize>,
}
pub fn package(w: u32, h: u32, mips: i32, format: i32, payload: &[u8]) -> Result<Dds> {
    ensure!(
        w > 0 && h > 0 && w <= 16384 && h <= 16384,
        "unsupported dimensions"
    );
    let levels = u32::try_from(mips)?;
    ensure!(
        levels > 0 && levels <= 1 + w.max(h).ilog2(),
        "invalid mip count"
    );
    let (dxgi, compressed) = match format {
        24 => (95, true),
        25 => (98, true),
        17 => (10, false),
        _ => bail!("unsupported DDS format"),
    };
    let mut sizes = Vec::new();
    for i in 0..levels {
        let a = (w >> i).max(1) as usize;
        let b = (h >> i).max(1) as usize;
        let n = if compressed {
            a.div_ceil(4)
                .checked_mul(b.div_ceil(4))
                .and_then(|n| n.checked_mul(16))
        } else {
            a.checked_mul(b).and_then(|n| n.checked_mul(8))
        }
        .context("mip size overflow")?;
        sizes.push(n);
    }
    let total = sizes
        .iter()
        .try_fold(0usize, |a, b| a.checked_add(*b).context("mip sum overflow"))?;
    ensure!(
        total == payload.len(),
        "DDS mip byte length mismatch expected {total}, got {}",
        payload.len()
    );
    if format == 25 {
        crate::decode::validate_bc7_modes(payload)?;
    }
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
