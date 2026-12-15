//! Optional observation of an explicitly supplied local command.
use crate::{events::Evidence, trace};
use anyhow::Result;
use gda_core::sha256_bytes;
use serde::Serialize;
use std::{
    ffi::OsString,
    path::{Component, Path},
    time::Duration,
};

pub struct CaptureSpec<'a> {
    pub root: &'a Path,
    pub game: &'a str,
    pub build: &'a str,
    pub timeout: Duration,
    pub command: Vec<OsString>,
}

#[derive(Debug, Serialize)]
pub struct FileOpen {
    pub path_sha256: String,
    pub opened: bool,
}

#[derive(Debug, Serialize)]
pub struct ScopedTrace {
    pub opens: Vec<FileOpen>,
    pub incomplete: bool,
}

#[derive(Debug, Serialize)]
pub struct ObservationReport {
    pub session: String,
    pub game: String,
    pub build: String,
    pub coverage: &'static str,
    pub trace: ScopedTrace,
    pub events: Vec<Evidence>,
}

pub fn scoped_opens(log: &str, root: &Path) -> ScopedTrace {
    let mut incomplete =
        log.contains("<unfinished") || log.contains("resumed>") || log.contains("\"...");
    let mut opens = Vec::new();
    for ev in trace::parse(log) {
        let path = Path::new(&ev.path);
        if !path.is_absolute() || path.components().any(|c| c == Component::ParentDir) {
            incomplete = true;
            continue;
        }
        if let Ok(rel) = path.strip_prefix(root) {
            opens.push(FileOpen {
                path_sha256: sha256_bytes(rel.as_os_str().as_encoded_bytes()),
                opened: ev.opened,
            });
        }
    }
    ScopedTrace { opens, incomplete }
}

#[cfg(not(target_os = "linux"))]
pub fn capture(_: &CaptureSpec<'_>) -> Result<ObservationReport> {
    anyhow::bail!("command capture requires Linux with strace")
}

#[cfg(target_os = "linux")]
pub fn capture(spec: &CaptureSpec<'_>) -> Result<ObservationReport> {
    use crate::events::{identifier, parse_events};
    use anyhow::{ensure, Context};
    use rustix::process::{kill_process_group, Pid, Signal};
    use std::{
        fs::{self, File},
        io::Read,
        os::unix::{
            fs::{MetadataExt, OpenOptionsExt, PermissionsExt},
            process::CommandExt,
        },
        process::{Command, Stdio},
        time::Instant,
    };
    const LIMIT: u64 = 16 * 1024 * 1024;
    fn create(path: &Path) -> Result<File> {
        Ok(File::options()
            .mode(0o600)
            .create_new(true)
            .read(true)
            .write(true)
            .open(path)?)
    }
    fn read(path: &Path, file: File) -> Result<String> {
        let original = file.metadata()?;
        let current = fs::symlink_metadata(path)?;
        ensure!(
            current.is_file() && current.dev() == original.dev() && current.ino() == original.ino(),
            "observation file replaced"
        );
        let mut s = String::new();
        file.take(LIMIT + 1).read_to_string(&mut s)?;
        ensure!(s.len() as u64 <= LIMIT, "observation too large");
        Ok(s)
    }
    let (program, args) = spec
        .command
        .split_first()
        .context("missing local command")?;
    let root = spec.root.canonicalize()?;
    ensure!(
        root.is_dir() && root.parent().is_some(),
        "expected a specific game directory"
    );
    ensure!(
        identifier(spec.game) && identifier(spec.build) && !spec.timeout.is_zero(),
        "bad capture settings"
    );
    let dir = tempfile::Builder::new()
        .permissions(fs::Permissions::from_mode(0o700))
        .prefix("gda-")
        .rand_bytes(24)
        .tempdir()?;
    let session = dir
        .path()
        .file_name()
        .context("session")?
        .to_string_lossy()
        .into_owned();
    let events = dir.path().join("events");
    let trace = dir.path().join("opens");
    let event_file = create(&events)?;
    let trace_file = create(&trace)?;
    let start = Instant::now();
    let mut child = Command::new("strace")
        .args([
            "--kill-on-exit",
            "-f",
            "-qq",
            "-s",
            "4096",
            "-e",
            "trace=open,openat,openat2",
            "-o",
        ])
        .arg(&trace)
        .arg("--")
        .arg(program)
        .args(args)
        .env_remove("DISPLAY")
        .env_remove("WAYLAND_DISPLAY")
        .env("GDATB_SESSION", &session)
        .env("GDATB_EVENTS", &events)
        .env("GDATB_GAME", spec.game)
        .env("GDATB_BUILD", spec.build)
        .env("GDATB_ROOT", &root)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .process_group(0)
        .spawn()
        .context("cannot start strace")?;
    let result = (|| -> Result<_> {
        loop {
            if let Some(status) = child.try_wait()? {
                return Ok(status);
            }
            ensure!(start.elapsed() < spec.timeout, "capture timed out");
            for path in [&trace, &events] {
                let meta = fs::symlink_metadata(path)?;
                ensure!(
                    meta.is_file() && meta.len() <= LIMIT,
                    "invalid or oversized observation"
                );
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    })();
    if result.is_err() {
        if let Some(group) = Pid::from_raw(child.id() as i32) {
            let _ = kill_process_group(group, Signal::KILL);
        }
        let _ = child.kill();
        let _ = child.wait();
    }
    ensure!(result?.success(), "trace or local command failed");
    let trace = scoped_opens(&read(&trace, trace_file)?, &root);
    let stream = read(&events, event_file)?;
    let events = if stream.is_empty() {
        vec![]
    } else {
        parse_events(&stream, &session, spec.game, spec.build)?
    };
    Ok(ObservationReport {
        session,
        game: spec.game.into(),
        build: spec.build.into(),
        coverage: if events.is_empty() {
            "FILE_ONLY"
        } else {
            "PROVIDER_EVENTS"
        },
        trace,
        events,
    })
}
