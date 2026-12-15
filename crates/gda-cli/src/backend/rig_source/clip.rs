//! Player class 74: local Transform channels only. Decode the authored
//! clock, never infer a next state, a callback, a missing key or a root path.
use super::binary::Reader;
use anyhow::{ensure, Context, Result};
use serde::Serialize;
use serde_json::{json, Value};
use std::collections::HashSet;

#[derive(Serialize, Default, Clone)]
pub(super) struct Stream {
    initial: f64,
    /// [seconds, a, b, c, value]. Local time since key, not normalized.
    keys: Vec<[f64; 5]>,
}
impl Stream {
    pub fn value(&self, t: f64) -> f64 {
        let next = self.keys.partition_point(|row| row[0] <= t);
        if next == 0 {
            return self.initial;
        }
        let [start, a, b, c, d] = self.keys[next - 1];
        if next == self.keys.len() {
            return d;
        }
        let dt = t - start;
        ((a * dt + b) * dt + c) * dt + d
    }
}

pub(super) fn read_stream(b: &[u8], n: usize) -> Result<Vec<Stream>> {
    if b.is_empty() && n == 0 {
        return Ok(vec![]);
    }
    ensure!(n <= 65536, "oversized stream");
    let mut r = Reader::new(b);
    let mut streams = vec![Stream::default(); n];
    let mut prev = f32::NEG_INFINITY;
    let mut seen = vec![usize::MAX; n];
    let mut seq = 0;
    while !r.end() {
        let t = f32::from_bits(r.word()?);
        let size = r.count(n, 20)?;
        ensure!(t > prev, "nonmonotone streamed clock");
        if t == f32::INFINITY {
            ensure!(
                size == 0 && r.end() && (seq > 0 || n == 0),
                "bad stream terminator"
            );
            return Ok(streams);
        }
        if seq == 0 {
            ensure!(t == f32::MIN && size == n, "missing stream initializer");
        }
        for _ in 0..size {
            let i = r.word()? as usize;
            ensure!(i < n && seen[i] != seq, "bad or duplicate stream index");
            seen[i] = seq;
            let row = [t.into(), r.scalar()?, r.scalar()?, r.scalar()?, r.scalar()?];
            if seq == 0 {
                streams[i].initial = row[4];
            } else {
                streams[i].keys.push(row);
            }
        }
        prev = t;
        seq += 1;
    }
    anyhow::bail!("missing stream terminator")
}

#[derive(Serialize)]
pub(super) struct Dense {
    frames: usize,
    curves: usize,
    fps: f64,
    begin: f64,
    samples: Vec<f64>,
}
impl Dense {
    pub fn read(r: &mut Reader<'_>) -> Result<Self> {
        let frames = r.word()? as usize;
        let curves = r.word()? as usize;
        let fps = r.scalar()?;
        let begin = r.scalar()?;
        let count = r.count(4_194_304, 4)?;
        ensure!(
            frames <= 1_000_000
                && curves <= 65536
                && frames.checked_mul(curves) == Some(count)
                && (curves == 0 || (frames > 0 && fps > 0.)),
            "invalid dense dimensions or clock"
        );
        let samples = (0..count).map(|_| r.scalar()).collect::<Result<_>>()?;
        Ok(Self {
            frames,
            curves,
            fps,
            begin,
            samples,
        })
    }
    pub fn values(&self, t: f64) -> Vec<f64> {
        if self.curves == 0 {
            return vec![];
        }
        let pos = ((t - self.begin) * self.fps).clamp(0., (self.frames - 1) as f64);
        let a = pos.floor() as usize;
        let b = (a + 1).min(self.frames - 1);
        let lerp = pos - a as f64;
        (0..self.curves)
            .map(|i| {
                let v = self.samples[a * self.curves + i];
                v + (self.samples[b * self.curves + i] - v) * lerp
            })
            .collect()
    }
}

#[derive(Serialize)]
pub(super) struct Binding {
    path: u32,
    attribute: u32,
    class: u32,
    custom: u8,
    script: bool,
    pointer: bool,
}
impl Binding {
    fn width(&self) -> Option<usize> {
        if self.path == 0 || self.class != 4 || self.custom != 0 || self.script || self.pointer {
            return None;
        }
        match self.attribute {
            1 | 3 => Some(3),
            2 => Some(4),
            _ => None,
        }
    }
}

pub(super) struct Clip {
    name: String,
    fps: f64,
    start: f64,
    stop: f64,
    wrap: u32,
    cycle: f64,
    flags: [bool; 11],
    streamed: Vec<Stream>,
    dense: Dense,
    constant: Vec<f64>,
    bindings: Vec<Binding>,
    pointers: usize,
    generic_root: bool,
    motion: bool,
    events: usize,
}

impl Clip {
    pub fn read(bytes: &[u8]) -> Result<Self> {
        let mut r = Reader::new(bytes);
        let name = r.string()?.to_string();
        ensure!(!r.ascii_flag()?, "legacy_curves");
        ensure!(!r.ascii_flag()?, "compressed_curves");
        r.ascii_flag()?;
        r.align()?;
        for _ in 0..7 {
            ensure!(r.word()? == 0, "explicit_curve_tables");
        }
        let fps = r.scalar()?;
        let wrap = r.word()?;
        r.take(24)?;
        r.word()?; // m_MuscleClipSize is memory size, not serialized span
                   // ClipMuscleConstant.DeltaPose: HumanPose.
        r.take(68)?;
        r.array(64)?;
        for _ in 0..2 {
            r.take(40)?;
            r.array(4)?;
            r.take(16)?;
        }
        r.array(4)?;
        r.array(12)?;
        r.take(4 * 40 + 12)?;
        let words = r.array(4)?;
        let n = r.word()? as usize;
        let streamed = read_stream(words, n)?;
        let dense = Dense::read(&mut r)?;
        let count = r.count(65536, 4)?;
        let constant = (0..count).map(|_| r.scalar()).collect::<Result<_>>()?;
        let start = r.scalar()?;
        let stop = r.scalar()?;
        r.take(8)?;
        let cycle = r.scalar()?;
        r.scalar()?;
        r.array(4)?;
        r.array(8)?;
        r.array(4)?;
        let mut flags = [false; 11];
        for v in &mut flags {
            *v = r.ascii_flag()?;
        }
        r.align()?;
        let mut bindings = vec![];
        for _ in 0..r.count(65536, 28)? {
            let path = r.word()?;
            let attribute = r.word()?;
            let script = r.ptr()? != (0, 0);
            let class = r.word()?;
            let custom = r.take(1)?[0];
            let pointer = r.ascii_flag()?;
            r.align()?;
            bindings.push(Binding {
                path,
                attribute,
                class,
                custom,
                script,
                pointer,
            });
        }
        let pointers = r.array(12)?.len() / 12;
        let generic_root = r.ascii_flag()?;
        let motion = r.ascii_flag()?;
        r.align()?;
        let events = r.count(65536, 32)?;
        for _ in 0..events {
            r.scalar()?;
            r.string()?;
            r.string()?;
            r.ptr()?;
            r.scalar()?;
            r.take(8)?;
        }
        ensure!(r.end(), "extra_clip_bytes");
        Ok(Self {
            name,
            fps,
            start,
            stop,
            wrap,
            cycle,
            flags,
            streamed,
            dense,
            constant,
            bindings,
            pointers,
            generic_root,
            motion,
            events,
        })
    }
    fn width(&self) -> usize {
        self.streamed.len() + self.dense.curves + self.constant.len()
    }
    pub fn support(&self) -> &'static str {
        if self.events != 0 {
            return "callbacks_not_replayed";
        }
        if self.width() == 0 {
            return "no_numeric_channel";
        }
        if self.generic_root || self.motion || self.pointers != 0 {
            return "root_motion_or_object_curves";
        }
        let Some(total) = self
            .bindings
            .iter()
            .map(Binding::width)
            .sum::<Option<usize>>()
        else {
            return "non_local_trs_binding";
        };
        if total != self.width() {
            return "channel_partition_mismatch";
        }
        if self.flags[0] || self.flags[2] || self.cycle != 0. || self.wrap != 0 {
            return "loop_blend_mirror_or_wrap";
        }
        if !(self.fps > 0. && self.start == 0. && self.stop > self.start) {
            return "unsupported_clock";
        }
        if self.dense.curves > 0 {
            return "dense_values_decoded_blender_proof_missing";
        }
        "local_trs_decoded_owner_and_playback_unverified"
    }
    pub fn summary(&self) -> Value {
        json!({"streamed":self.streamed.len(),"dense":self.dense.curves,"constant":self.constant.len(),
          "bindings":self.bindings.len(),"events":self.events,"loop_time":self.flags[1],"reason":self.support()})
    }
    pub fn bind(&self, paths: &[(u32, String)], worm: bool) -> Result<Value> {
        let (n, cs, bcount, end) = if worm {
            (70, 47, 33, 0.5)
        } else {
            (71, 223, 88, 1.3666667938232422)
        };
        ensure!(
            self.start == 0.
                && self.stop == end
                && self.fps == 30.
                && self.wrap == 0
                && self.cycle == 0.
                && !self.flags[0]
                && self.flags[1] == worm
                && !self.flags[2]
                && !self.generic_root
                && !self.motion
                && self.events == 0
                && self.pointers == 0,
            "unsupported clip timing or side effects"
        );
        let omitted = if worm { 7 } else { 0 };
        ensure!(
            self.bindings.len() == bcount + omitted
                && self.streamed.len() == n
                && self.dense.curves == 0
                && self.constant.len() == cs,
            "unexpected clip partition"
        );
        for (i, b) in self.bindings[bcount..].iter().enumerate() {
            ensure!(
                b.path == 0
                    && b.class == 95
                    && b.custom == 8
                    && b.attribute == 7 + i as u32
                    && !b.script
                    && !b.pointer
                    && self.constant[40 + i] == if i == 6 { 1. } else { 0. },
                "unexpected opaque Animator channel"
            );
        }
        let mut out = vec![];
        let mut seen = HashSet::new();
        let mut offset = 0;
        for binding in &self.bindings[..bcount] {
            let width = binding.width().context("unsupported binding")?;
            let id = super::unique_target(paths, binding.path)?;
            ensure!(
                seen.insert((id, binding.attribute)),
                "duplicate Action target"
            );
            out.push(json!({"node":id,"attribute":binding.attribute,"crc32":binding.path,"width":width,"offset":offset}));
            offset += width;
        }
        ensure!(offset + omitted == self.width(), "unbound scalar channels");
        ensure!(
            self.streamed
                .iter()
                .all(|s| s.keys.iter().all(|r| r[0] >= 0. && r[0] <= self.stop)),
            "out of range keys"
        );
        let mut times = (0..=(self.stop * self.fps * 2.).floor() as usize)
            .map(|i| i as f64 / (self.fps * 2.))
            .collect::<Vec<_>>();
        if times.last() != Some(&self.stop) {
            times.push(self.stop);
        }
        let mut samples = vec![];
        for &t in &times {
            let mut values = self.streamed.iter().map(|s| s.value(t)).collect::<Vec<_>>();
            values.extend(self.dense.values(t));
            values.extend_from_slice(&self.constant[..self.constant.len() - omitted]);
            ensure!(values.iter().all(|x| x.is_finite()), "bad interpolated key");
            samples.push(values);
        }
        Ok(
            json!({"name":self.name,"sample_rate":self.fps,"start":self.start,"stop":self.stop,
            "loop_time":self.flags[1],"loop_replayed":false,"opaque_count":omitted,
            "streamed":self.streamed,"dense":self.dense,"constants":self.constant,
            "bindings":out,"times":times,"samples":samples}),
        )
    }
}
