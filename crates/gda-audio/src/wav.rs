use anyhow::{anyhow, Result};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WavInfo {
    pub channels: u16,
    pub rate: u32,
    pub bits: u16,
    pub frames: u64,
}

pub fn inspect(data: &[u8]) -> Result<WavInfo> {
    fn u16le(b: &[u8], p: usize) -> Result<u16> {
        let s = b
            .get(p..p.checked_add(2).ok_or_else(|| anyhow!("offset overflow"))?)
            .ok_or_else(|| anyhow!("truncated u16"))?;
        Ok(u16::from_le_bytes([s[0], s[1]]))
    }
    fn u32le(b: &[u8], p: usize) -> Result<u32> {
        let s = b
            .get(p..p.checked_add(4).ok_or_else(|| anyhow!("offset overflow"))?)
            .ok_or_else(|| anyhow!("truncated u32"))?;
        Ok(u32::from_le_bytes([s[0], s[1], s[2], s[3]]))
    }

    if data.len() < 12 || &data[0..4] != b"RIFF" || &data[8..12] != b"WAVE" {
        return Err(anyhow!("invalid RIFF/WAVE header"));
    }
    let declared = usize::try_from(u32le(data, 4)?).map_err(|_| anyhow!("RIFF size overflow"))?;
    let end = declared
        .checked_add(8)
        .ok_or_else(|| anyhow!("RIFF size overflow"))?;
    if end != data.len() || end < 12 {
        return Err(anyhow!("RIFF size mismatch"));
    }

    let mut pos = 12usize;
    let mut fmt: Option<(u16, u16, u32, u32, u16)> = None;
    let mut data_size: Option<u32> = None;

    while pos < end {
        if end - pos < 8 {
            return Err(anyhow!("truncated chunk header"));
        }
        let id = &data[pos..pos + 4];
        let size = u32le(data, pos + 4)?;
        let payload = pos
            .checked_add(8)
            .ok_or_else(|| anyhow!("chunk offset overflow"))?;
        let size_usize = usize::try_from(size).map_err(|_| anyhow!("chunk size overflow"))?;
        let payload_end = payload
            .checked_add(size_usize)
            .ok_or_else(|| anyhow!("chunk size overflow"))?;
        let next = payload_end
            .checked_add(size_usize & 1)
            .ok_or_else(|| anyhow!("chunk padding overflow"))?;
        if next > end {
            return Err(anyhow!("truncated chunk or padding"));
        }

        if id == b"fmt " {
            if fmt.is_some() {
                return Err(anyhow!("duplicate fmt chunk"));
            }
            if size < 16 {
                return Err(anyhow!("fmt chunk too short"));
            }
            let format = u16le(data, payload)?;
            let channels = u16le(data, payload + 2)?;
            let rate = u32le(data, payload + 4)?;
            let byte_rate = u32le(data, payload + 8)?;
            let align = u16le(data, payload + 12)?;
            let bits = u16le(data, payload + 14)?;
            if format != 1 {
                return Err(anyhow!("unsupported audio format"));
            }
            if channels == 0 || rate == 0 {
                return Err(anyhow!("invalid channels or sample rate"));
            }
            if !matches!(bits, 8 | 16 | 24 | 32) {
                return Err(anyhow!("unsupported PCM bit width"));
            }
            let expected_align = channels
                .checked_mul(bits / 8)
                .ok_or_else(|| anyhow!("block alignment overflow"))?;
            let expected_rate = rate
                .checked_mul(u32::from(expected_align))
                .ok_or_else(|| anyhow!("byte rate overflow"))?;
            if align != expected_align || byte_rate != expected_rate {
                return Err(anyhow!("invalid block alignment or byte rate"));
            }
            fmt = Some((channels, bits, rate, byte_rate, align));
        } else if id == b"data" {
            if data_size.is_some() {
                return Err(anyhow!("duplicate data chunk"));
            }
            if size == 0 {
                return Err(anyhow!("empty data chunk"));
            }
            data_size = Some(size);
        }
        pos = next;
    }

    let (channels, bits, rate, _, align) = fmt.ok_or_else(|| anyhow!("missing fmt chunk"))?;
    let bytes = data_size.ok_or_else(|| anyhow!("missing data chunk"))?;
    if bytes % u32::from(align) != 0 {
        return Err(anyhow!("data is not an integral number of frames"));
    }
    let frames = u64::from(bytes / u32::from(align));
    if frames == 0 {
        return Err(anyhow!("empty audio"));
    }

    Ok(WavInfo {
        channels,
        rate,
        bits,
        frames,
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    fn make_wav(channels: u16, rate: u32, bits: u16, samples: &[u8]) -> Vec<u8> {
        fn chunk(out: &mut Vec<u8>, id: &[u8; 4], payload: &[u8]) {
            out.extend_from_slice(id);
            out.extend_from_slice(&(payload.len() as u32).to_le_bytes());
            out.extend_from_slice(payload);
            if payload.len() % 2 != 0 {
                out.push(0);
            }
        }
        let align = channels * (bits / 8);
        let mut fmt = Vec::new();
        fmt.extend_from_slice(&1u16.to_le_bytes());
        fmt.extend_from_slice(&channels.to_le_bytes());
        fmt.extend_from_slice(&rate.to_le_bytes());
        fmt.extend_from_slice(&(rate * u32::from(align)).to_le_bytes());
        fmt.extend_from_slice(&align.to_le_bytes());
        fmt.extend_from_slice(&bits.to_le_bytes());

        let mut out = b"RIFF\0\0\0\0WAVE".to_vec();
        chunk(&mut out, b"fmt ", &fmt);
        chunk(&mut out, b"data", samples);
        let size = (out.len() - 8) as u32;
        out[4..8].copy_from_slice(&size.to_le_bytes());
        out
    }

    #[test]
    fn valid_mono_pcm() {
        let wav = make_wav(1, 44100, 16, &[1, 2, 3, 4]);
        let info = inspect(&wav).unwrap();
        assert_eq!(
            info,
            WavInfo {
                channels: 1,
                rate: 44100,
                bits: 16,
                frames: 2
            }
        );
    }

    #[test]
    fn valid_stereo_pcm() {
        let wav = make_wav(2, 48000, 24, &[0; 12]);
        let info = inspect(&wav).unwrap();
        assert_eq!(info.channels, 2);
        assert_eq!(info.rate, 48000);
        assert_eq!(info.bits, 24);
        assert_eq!(info.frames, 2);
    }

    #[test]
    fn valid_8_bit_pcm_with_odd_padding() {
        let wav = make_wav(1, 8000, 8, &[42, 43, 44]);
        assert_eq!(inspect(&wav).unwrap().frames, 3);
    }

    #[test]
    fn rejects_bad_signature() {
        let mut wav = make_wav(1, 44100, 16, &[0, 0]);
        wav[0] = b'X';
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_declared_size_mismatch() {
        let mut wav = make_wav(1, 44100, 16, &[0, 0]);
        wav[4..8].copy_from_slice(&1u32.to_le_bytes());
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_truncated_input() {
        let wav = make_wav(1, 44100, 16, &[0, 0]);
        for n in 0..wav.len() {
            assert!(inspect(&wav[..n]).is_err(), "accepted length {n}");
        }
    }

    #[test]
    fn rejects_unsupported_format() {
        let mut wav = make_wav(1, 44100, 16, &[0, 0]);
        wav[20..22].copy_from_slice(&3u16.to_le_bytes());
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_invalid_bit_width() {
        let wav = make_wav(1, 44100, 16, &[0, 0]);
        let mut bad = wav;
        bad[34..36].copy_from_slice(&12u16.to_le_bytes());
        assert!(inspect(&bad).is_err());
    }

    #[test]
    fn rejects_invalid_alignment() {
        let mut wav = make_wav(2, 44100, 16, &[0; 4]);
        wav[32..34].copy_from_slice(&2u16.to_le_bytes());
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_invalid_byte_rate() {
        let mut wav = make_wav(1, 44100, 16, &[0; 2]);
        wav[28..32].copy_from_slice(&1u32.to_le_bytes());
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_incomplete_frame() {
        let wav = make_wav(2, 44100, 16, &[0; 6]);
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_empty_data() {
        let wav = make_wav(1, 44100, 16, &[]);
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_duplicate_data_chunk() {
        let mut wav = make_wav(1, 44100, 16, &[0, 0]);
        let extra = wav[36..46].to_vec();
        wav.extend_from_slice(&extra);
        let size = (wav.len() - 8) as u32;
        wav[4..8].copy_from_slice(&size.to_le_bytes());
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_duplicate_fmt_chunk() {
        let mut wav = make_wav(1, 44100, 16, &[0, 0]);
        let extra = wav[12..36].to_vec();
        wav.splice(36..36, extra);
        let size = (wav.len() - 8) as u32;
        wav[4..8].copy_from_slice(&size.to_le_bytes());
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn rejects_missing_chunks() {
        let mut wav = b"RIFF\0\0\0\0WAVE".to_vec();
        let size = (wav.len() - 8) as u32;
        wav[4..8].copy_from_slice(&size.to_le_bytes());
        assert!(inspect(&wav).is_err());
    }

    #[test]
    fn accepts_unknown_padded_chunk() {
        let mut wav = make_wav(1, 44100, 16, &[0, 0]);
        wav.splice(12..12, [b'J', b'U', b'N', b'K', 1, 0, 0, 0, 7, 0]);
        let size = (wav.len() - 8) as u32;
        wav[4..8].copy_from_slice(&size.to_le_bytes());
        assert!(inspect(&wav).is_ok());
    }
}
