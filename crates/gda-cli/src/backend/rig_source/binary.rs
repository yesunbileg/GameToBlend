//! Bounded little-endian readers for the player layouts, not memory offsets.
//! Unity's m_ControllerSize/m_MuscleClipSize are NOT serialized field lengths.
use super::{array, AUTHORED_MORPH_RENDERER};
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::collections::HashSet;

pub(super) struct Reader<'a> {
    bytes: &'a [u8],
    index: usize,
}

impl<'a> Reader<'a> {
    pub fn new(bytes: &'a [u8]) -> Self {
        Self { bytes, index: 0 }
    }
    pub fn end(&self) -> bool {
        self.index == self.bytes.len()
    }
    pub fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        let end = self.index.checked_add(n).context("offset overflow")?;
        let part = self
            .bytes
            .get(self.index..end)
            .with_context(|| format!("truncated field at {} (+{})", self.index, n))?;
        self.index = end;
        Ok(part)
    }
    pub fn ascii_flag(&mut self) -> Result<bool> {
        let v = self.take(1)?[0];
        ensure!(v <= 1, "invalid bool");
        Ok(v != 0)
    }
    pub fn word(&mut self) -> Result<u32> {
        Ok(u32::from_le_bytes(self.take(4)?.try_into()?))
    }
    pub fn scalar(&mut self) -> Result<f64> {
        let f = f32::from_bits(self.word()?);
        ensure!(f.is_finite(), "nonfinite float");
        Ok(f.into())
    }
    pub fn count(&mut self, limit: usize, width: usize) -> Result<usize> {
        let n = self.word()? as usize;
        ensure!(
            n <= limit && n <= (self.bytes.len() - self.index) / width,
            "invalid array length {n} at {}",
            self.index - 4
        );
        Ok(n)
    }
    pub fn array(&mut self, width: usize) -> Result<&'a [u8]> {
        let n = self.count(4_194_304, width)?;
        self.take(n * width)
    }
    pub fn align(&mut self) -> Result<()> {
        self.take((4 - self.index % 4) % 4)?;
        Ok(())
    }
    pub fn string(&mut self) -> Result<&'a str> {
        let n = self.count(65536, 1)?;
        let s = std::str::from_utf8(self.take(n)?)?;
        self.align()?;
        Ok(s)
    }
    pub fn ptr(&mut self) -> Result<(i32, i64)> {
        let file = i32::try_from(self.word()?)?;
        let path = i64::from_le_bytes(self.take(8)?.try_into()?);
        ensure!(file == 0 || path != 0, "invalid external null");
        Ok((file, path))
    }
}

pub(super) fn shapes(raw: &[u8], vertex_count: usize) -> Result<Value> {
    let mut r = Reader::new(raw);
    r.string()?;
    r.array(48)?; // SubMesh
    let mut deltas = vec![];
    let mut vertex_ids = vec![];
    for _ in 0..r.count(150_000, 40)? {
        let mut f = [0.; 9];
        for v in &mut f {
            *v = r.scalar()?;
        }
        let id = r.word()? as usize;
        ensure!(id < vertex_count, "morph vertex out of range");
        vertex_ids.push(id);
        deltas.push(json!([id, &f[..3], &f[3..6], &f[6..]]));
    }
    let mut frames = vec![];
    let mut delta_start = 0;
    for _ in 0..r.count(512, 12)? {
        let start = r.word()? as usize;
        let n = r.word()? as usize;
        let normal = r.ascii_flag()?;
        let tangent = r.ascii_flag()?;
        r.align()?;
        ensure!(
            start == delta_start && n <= deltas.len() - start,
            "invalid morph range"
        );
        ensure!(
            vertex_ids[start..start + n]
                .iter()
                .collect::<HashSet<_>>()
                .len()
                == n,
            "duplicate morph vertex"
        );
        frames.push(json!({"first":start,"count":n,"normal":normal,"tangent":tangent}));
        delta_start += n;
    }
    ensure!(delta_start == deltas.len(), "unclaimed morph deltas");
    let mut channels = vec![];
    let mut names = HashSet::new();
    let mut hashes = HashSet::new();
    let mut first = 0;
    for _ in 0..r.count(128, 16)? {
        let name = r.string()?;
        let digest = r.word()?;
        let index = r.word()? as usize;
        let count = r.word()? as usize;
        ensure!(
            index == first && count == 1 && index < frames.len(),
            "unsupported multi-frame or overlapping morph"
        );
        ensure!(
            !name.is_empty() && names.insert(name) && hashes.insert(digest),
            "duplicate or empty shape channel"
        );
        channels.push(json!({"name":name,"name_hash":digest,"frame":index}));
        first += count;
    }
    ensure!(
        first == frames.len() && first == r.count(512, 4)?,
        "unbound shape frame"
    );
    for f in &mut frames {
        let weight = r.scalar()?;
        ensure!(weight > 0., "invalid morph weight");
        f["weight"] = json!(weight);
    }
    Ok(json!({"channels":channels,"frames":frames,"deltas":deltas}))
}

pub(super) fn static_shape_defaults(
    renderer_id: &str,
    shapes: &Value,
    weights: &[Value],
    allow_empty_padding: bool,
) -> Result<()> {
    let channels = array(&shapes["channels"])?;
    let neutral = weights.iter().all(|v| v.as_f64() == Some(0.));
    ensure!(
        weights.is_empty()
            || weights.len() == channels.len()
            || (allow_empty_padding && channels.is_empty() && neutral),
        "mismatched_shape_defaults"
    );
    if neutral {
        return Ok(());
    }
    ensure!(
        renderer_id == AUTHORED_MORPH_RENDERER
            && channels.len() == 1
            && channels[0]["name"] == "Eye_Closed",
        "non_neutral_shape_defaults"
    );
    let (Some(weight), Some(frame_index)) = (weights[0].as_f64(), channels[0]["frame"].as_u64())
    else {
        anyhow::bail!("invalid authored shape default");
    };
    let full = shapes["frames"][frame_index as usize]["weight"]
        .as_f64()
        .context("invalid full morph weight")?;
    ensure!(
        0. < full && (0. ..=full).contains(&weight),
        "shape default outside authored single frame"
    );
    Ok(())
}

fn transitions(r: &mut Reader<'_>) -> Result<()> {
    for _ in 0..r.count(65536, 44)? {
        r.array(16)?; // ConditionConstant
        r.take(28)?; // destination, full path, ID, user ID, duration, offset, exit time
        for _ in 0..2 {
            r.ascii_flag()?;
        }
        r.align()?;
        r.word()?;
        for _ in 0..2 {
            r.ascii_flag()?;
        }
        r.align()?;
    }
    Ok(())
}

fn tree(r: &mut Reader<'_>) -> Result<()> {
    for _ in 0..r.count(65536, 60)? {
        r.take(12)?;
        for width in [4, 4, 8, 4, 8, 4] {
            r.array(width)?;
        }
        for _ in 0..r.count(65536, 4)? {
            r.array(4)?;
        }
        r.array(4)?;
        r.ascii_flag()?;
        r.align()?;
        r.take(12)?;
        r.ascii_flag()?;
        r.align()?;
    }
    Ok(())
}

/// Walk the entire typed controller up to and beyond m_AnimationClips.
/// Holds if the layout, clip PPtrs or trailing behavior records do not fit.
pub(super) fn controller(raw: &[u8]) -> Result<Vec<(i32, i64)>> {
    let mut r = Reader::new(raw);
    r.string()?;
    r.word()?;
    for _ in 0..r.count(512, 40)? {
        r.take(20)?;
        r.array(8)?;
        r.take(12)?;
        r.ascii_flag()?;
        r.ascii_flag()?;
        r.align()?;
    }
    for _ in 0..r.count(512, 20)? {
        for _ in 0..r.count(65536, 56)? {
            transitions(&mut r)?;
            r.array(4)?;
            for _ in 0..r.count(65536, 4)? {
                tree(&mut r)?;
            }
            r.take(40)?;
            for _ in 0..4 {
                r.ascii_flag()?;
            }
        }
        transitions(&mut r)?;
        for _ in 0..r.count(65536, 12)? {
            for _ in 0..r.count(65536, 8)? {
                r.word()?;
                r.array(16)?;
            }
            r.word()?;
            r.ascii_flag()?;
            r.align()?;
        }
        r.take(8)?;
    }
    for width in [12, 12, 16, 12, 4, 4, 1] {
        r.array(width)?;
    }
    r.align()?;
    for _ in 0..r.count(65536, 8)? {
        r.word()?;
        r.string()?;
    }
    let mut clips = vec![];
    for _ in 0..r.count(65536, 12)? {
        let ptr = r.ptr()?;
        ensure!(ptr.1 != 0, "controller null clip");
        clips.push(ptr);
    }
    r.array(16)?;
    r.array(4)?;
    r.array(12)?;
    r.ascii_flag()?;
    r.align()?;
    ensure!(r.end(), "unexpected controller tail");
    Ok(clips)
}
