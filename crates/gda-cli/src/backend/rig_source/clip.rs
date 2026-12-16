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
        self.encode(paths, bcount, omitted, true)
    }
    pub(super) fn extra(&self, paths: &[(u32, String)]) -> Result<Value> {
        let count = self.local_layout()?.len();
        // Additional takes store native coefficients, not an animation bake.
        self.encode(paths, count, self.bindings.len() - count, false)
    }
    fn encode(
        &self,
        paths: &[(u32, String)],
        bcount: usize,
        omitted: usize,
        with_samples: bool,
    ) -> Result<Value> {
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
        for &t in times.iter().filter(|_| with_samples) {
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

// Only an exact, constant identity tuple can be ignored. It supplies
// no animation and must not be interpreted as a root-motion curve.
impl Clip {
    pub(super) fn local_layout(&self) -> Result<Vec<(u32, u32)>> {
        ensure!(self.events == 0, "callbacks_not_replayed");
        ensure!(self.width() != 0, "no_numeric_channel");
        ensure!(
            !self.generic_root && !self.motion && self.pointers == 0,
            "root_motion_or_object_curves"
        );
        ensure!(
            !self.flags[0] && !self.flags[2] && self.cycle == 0. && self.wrap == 0,
            "loop_blend_mirror_or_wrap"
        );
        ensure!(
            self.fps > 0.
                && self.fps <= 240.
                && self.start == 0.
                && self.stop > 0.
                && self.stop * self.fps <= 100_000.,
            "unsupported_clock"
        );
        ensure!(
            self.dense.curves == 0,
            "dense_values_decoded_blender_proof_missing"
        );
        let count = self
            .bindings
            .iter()
            .take_while(|v| v.width().is_some())
            .count();
        ensure!(count > 0, "non_local_trs_binding");
        let suffix = &self.bindings[count..];
        if !suffix.is_empty() {
            ensure!(
                suffix.len() == 7 && self.constant.len() >= 7,
                "non_local_trs_binding"
            );
            for (i, b) in suffix.iter().enumerate() {
                ensure!(
                    b.class == 95
                        && b.path == 0
                        && b.attribute == 7 + i as u32
                        && b.custom == 8
                        && !b.pointer
                        && !b.script
                        && self.constant[self.constant.len() - 7 + i]
                            == if i == 6 { 1. } else { 0. },
                    "nonidentity_or_unknown_animator_channel"
                );
            }
        }
        let mut targets = HashSet::new();
        let mut lanes = suffix.len();
        let mut out = vec![];
        for b in &self.bindings[..count] {
            ensure!(
                targets.insert((b.path, b.attribute)),
                "duplicate_action_target"
            );
            lanes += b.width().context("invalid local TRS width")?;
            out.push((b.path, b.attribute));
        }
        ensure!(lanes == self.width(), "channel_partition_mismatch");
        ensure!(
            self.streamed
                .iter()
                .all(|s| s.keys.first().is_some_and(|k| k[0] == 0.)
                    && s.keys.last().is_some_and(|k| k[0] <= self.stop)),
            "key_outside_authored_interval"
        );
        Ok(out)
    }
}

#[cfg(test)]
mod local_tests {
    use super::*;
    fn local() -> Clip {
        let binding = |class, path, attribute, custom| Binding {
            class,
            path,
            attribute,
            custom,
            script: false,
            pointer: false,
        };
        let mut bindings = vec![binding(4, 123, 1, 0)];
        bindings.extend((7..14).map(|attr| binding(95, 0, attr, 8)));
        Clip {
            name: "test".into(),
            fps: 30.,
            start: 0.,
            stop: 0.75,
            wrap: 0,
            cycle: 0.,
            flags: [false; 11],
            streamed: vec![],
            dense: Dense {
                frames: 0,
                curves: 0,
                fps: 0.,
                begin: 0.,
                samples: vec![],
            },
            constant: vec![1., 2., 3., 0., 0., 0., 0., 0., 0., 1.],
            bindings,
            pointers: 0,
            generic_root: false,
            motion: false,
            events: 0,
        }
    }
    #[test]
    fn only_identity_suffix_is_omitted() {
        let mut c = local();
        assert_eq!(c.local_layout().unwrap(), vec![(123, 1)]);
        let out = c.extra(&[(123, "node".to_owned())]).unwrap();
        assert_eq!(out["opaque_count"], 7);
        assert_eq!(out["times"].as_array().unwrap().len(), 46);
        c.constant[9] = 0.;
        assert!(c.local_layout().is_err());
        c.constant[9] = 1.;
        c.bindings[1].attribute = 12;
        assert!(c.local_layout().is_err());
    }
    #[test]
    fn never_invent_a_clock_root_or_callback() {
        let mut c = local();
        c.fps = 0.;
        assert!(c.local_layout().is_err());
        c.fps = 30.;
        c.generic_root = true;
        assert!(c.local_layout().is_err());
        c.generic_root = false;
        c.events = 1;
        assert!(c.local_layout().is_err());
        c.events = 0;
        c.bindings[0].path = 0;
        assert!(c.local_layout().is_err());
    }
}
