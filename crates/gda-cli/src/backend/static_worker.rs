//! Bounded offline worker for the unchanged scoped static packet recipe.
//! One verified in-memory Library serves every accepted request on stdin.

use super::{static_packet, Library};
use anyhow::{ensure, Context, Result};
use gda_core::valid_sha;
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    fs,
    io::{self, BufRead, Read, Write},
    path::{Path, PathBuf},
};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Job {
    owner_id: String,
    renderer_id: String,
    #[serde(default)]
    slots: bool,
}

const MAX_LINE: usize = 8 * 1024;
const MAX_JOBS: usize = 120_000;

pub(crate) fn run(root: &Path, work: &Path, census: bool) -> Result<()> {
    let root = root
        .canonicalize()
        .context("resolve static worker source")?;
    let work = private_work(&root, work)?;
    // The only index construction in this path. The prepare closure below
    // borrows verified source bytes; it never reopens the source per job.
    let lib = Library::open(&root)?;
    let startup = json!({
        "status":"INDEX_READY",
        "build":lib.build,
        "verified_sources":lib.sources
    });
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    if census {
        super::census::run(&lib, &mut input, &mut output)?;
    }
    serve(
        input,
        output,
        &work,
        &startup,
        MAX_JOBS,
        |job| {
            if job.slots {
                static_packet::prepare_profile(&lib, &job.owner_id, &job.renderer_id, true)
            } else {
                static_packet::prepare(&lib, &job.owner_id, &job.renderer_id)
            }
        },
        |packet, destination| packet.publish(destination),
    )
}

fn private_work(root: &Path, work: &Path) -> Result<PathBuf> {
    ensure!(
        cfg!(unix),
        "private static worker requires Unix directory permissions"
    );
    let meta = fs::symlink_metadata(work).context("open private static worker directory")?;
    ensure!(
        meta.is_dir() && !meta.file_type().is_symlink(),
        "private static worker directory must already exist and not be a symlink"
    );
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        ensure!(
            meta.permissions().mode() & 0o7777 == 0o700,
            "private static worker directory must have mode 0700"
        );
    }
    let absolute = work
        .canonicalize()
        .context("resolve private static worker directory")?;
    ensure!(
        !absolute.starts_with(root) && !root.starts_with(&absolute),
        "private static worker directory must not overlap source"
    );
    ensure!(
        absolute.read_dir()?.next().is_none(),
        "private static worker directory must be empty"
    );
    Ok(absolute)
}

fn next_job(reader: &mut impl BufRead, row: &mut Vec<u8>) -> Result<Option<Job>> {
    row.clear();
    let n = Read::take(reader, (MAX_LINE + 1) as u64).read_until(b'\n', row)?;
    if n == 0 {
        return Ok(None);
    }
    ensure!(
        row.pop() == Some(b'\n') && row.len() <= MAX_LINE,
        "static worker request must be newline-terminated and at most 8 KiB"
    );
    ensure!(
        row.iter().copied().find(|b| !b.is_ascii_whitespace()) == Some(b'{'),
        "static worker request must be a JSON object"
    );
    let job: Job = serde_json::from_slice(row).context("invalid static worker request")?;
    ensure!(
        valid_sha(&job.owner_id) && valid_sha(&job.renderer_id),
        "static worker needs exact owner and renderer IDs"
    );
    Ok(Some(job))
}

fn reply(out: &mut impl Write, value: &Value) -> Result<()> {
    serde_json::to_writer(&mut *out, value).context("encode static worker reply")?;
    out.write_all(b"\n")?;
    out.flush().context("flush static worker reply")
}

fn serve<R: BufRead, W: Write, T>(
    mut input: R,
    mut output: W,
    work: &Path,
    startup: &Value,
    limit: usize,
    mut prepare: impl FnMut(&Job) -> Result<T>,
    mut publish: impl FnMut(T, &Path) -> Result<Value>,
) -> Result<()> {
    reply(&mut output, startup)?;
    let mut buffer = Vec::with_capacity(MAX_LINE + 1);
    let mut seq = 0;
    while let Some(job) = next_job(&mut input, &mut buffer)? {
        ensure!(seq < limit, "static worker job cap reached");
        let destination = work.join(format!("{seq:06}"));
        static_packet::ensure_absent(&destination)?;
        let mut result = match prepare(&job) {
            Ok(packet) => {
                let value = publish(packet, &destination)?;
                ensure!(
                    value["status"] == "STATIC_INPUT",
                    "invalid static packet receipt"
                );
                value
            }
            Err(e) => {
                let reason: String = e
                    .to_string()
                    .chars()
                    .take(512)
                    .map(|c| if c.is_control() { ' ' } else { c })
                    .collect();
                json!({"status":"HOLD","reason":reason})
            }
        };
        result["seq"] = json!(seq);
        reply(&mut output, &result)?;
        seq += 1;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use anyhow::bail;
    use serde_json::json;
    use std::{
        fs,
        sync::atomic::{AtomicU64, Ordering},
    };

    struct Sandbox(PathBuf);
    impl Sandbox {
        fn new() -> Self {
            static NEXT: AtomicU64 = AtomicU64::new(0);
            loop {
                let p = std::env::temp_dir().join(format!(
                    "gdatb-static-worker-test-{}-{}",
                    std::process::id(),
                    NEXT.fetch_add(1, Ordering::Relaxed)
                ));
                match mkdir_private(&p) {
                    Ok(()) => return Self(p),
                    Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
                    Err(e) => panic!("{e}"),
                }
            }
        }
    }
    impl Drop for Sandbox {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0); // disposable test sandbox only
        }
    }

    fn mkdir_private(p: &Path) -> std::io::Result<()> {
        let mut d = fs::DirBuilder::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            d.mode(0o700);
        }
        d.create(p)
    }
    fn request() -> String {
        format!(
            "{}\n",
            json!({"owner_id":"a".repeat(64),"renderer_id":"b".repeat(64)})
        )
    }
    fn ready() -> Value {
        json!({"status":"INDEX_READY","build":"0".repeat(64),"verified_sources":77})
    }
    fn replies(bytes: &[u8]) -> Vec<Value> {
        serde_json::Deserializer::from_slice(bytes)
            .into_iter()
            .collect::<Result<Vec<_>, _>>()
            .unwrap()
    }

    #[test]
    fn ordered_slots_are_explicit_and_boolean() {
        let parse = |line: String| {
            next_job(&mut line.as_bytes(), &mut Vec::new())
                .map(|job| job.unwrap().slots)
        };
        assert!(!parse(request()).unwrap());
        assert!(parse(request().replace('}', r#","slots":true}"#)).unwrap());
        assert!(parse(request().replace('}', r#","slots":1}"#)).is_err());
    }

    #[test]
    fn two_jobs_share_one_session_and_hold_does_not_create_packet() {
        let t = Sandbox::new();
        let source = t.0.join("source");
        let work = t.0.join("work");
        mkdir_private(&source).unwrap();
        mkdir_private(&work).unwrap();
        let path = private_work(&source, &work).unwrap();
        let mut seen = 0;
        let mut out = vec![];
        serve(
            request().repeat(2).as_bytes(),
            &mut out,
            &path,
            &ready(),
            3,
            |job| {
                assert_eq!(job.owner_id, "a".repeat(64));
                assert_eq!(job.renderer_id, "b".repeat(64));
                seen += 1;
                if seen == 1 {
                    bail!("unsupported scene components")
                }
                Ok(())
            },
            |(), dest| {
                mkdir_private(dest)?;
                fs::write(dest.join("manifest.json"), b"fixture")?;
                Ok(json!({"status":"STATIC_INPUT","manifest_sha256":"f".repeat(64)}))
            },
        )
        .unwrap();
        let reports = replies(&out);
        assert_eq!(seen, 2);
        assert_eq!(reports.len(), 3);
        assert_eq!(reports[0], ready());
        assert_eq!(
            reports[1],
            json!({"seq":0,"status":"HOLD","reason":"unsupported scene components"})
        );
        assert_eq!(reports[2]["seq"], 1);
        assert_eq!(reports[2]["status"], "STATIC_INPUT");
        assert!(!work.join("000000").exists());
        assert_eq!(
            fs::read(work.join("000001/manifest.json")).unwrap(),
            b"fixture"
        );
    }

    #[test]
    fn input_framing_caps_and_strict_ids() {
        let t = Sandbox::new();
        let wrong_path = format!(
            "{}\n",
            json!({"owner_id":"a".repeat(64),"renderer_id":"b".repeat(64),"output":"elsewhere"})
        );
        let wrong_id = format!(
            "{}\n",
            json!({"owner_id":"too short","renderer_id":"b".repeat(64)})
        );
        let duplicate = format!(
            "{{\"owner_id\":\"{}\",\"owner_id\":\"{}\",\"renderer_id\":\"{}\"}}\n",
            "a".repeat(64),
            "a".repeat(64),
            "b".repeat(64)
        );
        for bad in [
            wrong_path,
            wrong_id,
            duplicate,
            format!("{}\n", json!(["a".repeat(64), "b".repeat(64)])),
            request().trim_end().to_owned(),
            format!("{}\n", " ".repeat(MAX_LINE + 1)),
        ] {
            let mut out = vec![];
            let err = serve(
                bad.as_bytes(),
                &mut out,
                &t.0,
                &ready(),
                9,
                |_| -> Result<()> { panic!("no plan from malformed input") },
                |(), _| panic!("no publication"),
            )
            .unwrap_err();
            assert!(!err.to_string().contains("not implemented"));
            assert_eq!(replies(&out), vec![ready()]);
            assert!(t.0.read_dir().unwrap().next().is_none());
        }
    }

    #[test]
    fn caps_jobs_and_keeps_existing_collision_untouched() {
        let t = Sandbox::new();
        let req = request();
        let mut out = vec![];
        let mut seen = 0;
        let err = serve(
            req.repeat(2).as_bytes(),
            &mut out,
            &t.0,
            &ready(),
            1,
            |_| {
                seen += 1;
                bail!("hold")
            },
            |(), _| panic!("not publishing"),
        )
        .unwrap_err();
        assert!(err.to_string().contains("job cap"));
        assert_eq!(seen, 1);
        let sub = t.0.join("000000");
        mkdir_private(&sub).unwrap();
        fs::write(sub.join("sentinel"), b"existing").unwrap();
        let err = serve(
            req.as_bytes(),
            Vec::new(),
            &t.0,
            &ready(),
            5,
            |_| -> Result<()> { panic!("pre-existing path") },
            |(), _| panic!("not publishing"),
        )
        .unwrap_err();
        assert!(err.to_string().contains("already exists"));
        assert_eq!(fs::read(sub.join("sentinel")).unwrap(), b"existing");
    }

    #[test]
    fn work_must_exist_outside_source_private_and_empty() {
        let t = Sandbox::new();
        let src = t.0.join("source");
        let work = t.0.join("work");
        let in_src = src.join("inside");
        mkdir_private(&src).unwrap();
        mkdir_private(&work).unwrap();
        mkdir_private(&in_src).unwrap();
        assert!(private_work(&src, &work).is_ok());
        assert!(private_work(&src, &in_src).is_err());
        assert!(private_work(&src, &t.0.join("missing")).is_err());
        #[cfg(unix)]
        {
            use std::os::unix::fs::{symlink, PermissionsExt};
            let alias = t.0.join("alias");
            symlink(&work, &alias).unwrap();
            assert!(private_work(&src, &alias).is_err());
            fs::set_permissions(&work, fs::Permissions::from_mode(0o755)).unwrap();
            assert!(private_work(&src, &work).is_err());
            fs::set_permissions(&work, fs::Permissions::from_mode(0o700)).unwrap();
        }
        fs::write(work.join("nonempty"), b"no").unwrap();
        assert!(private_work(&src, &work).is_err());
    }
}
