#![forbid(unsafe_code)]

use std::fs::OpenOptions;
use std::io::Write;
use std::path::Path;

/// Returns an exact slice of `data` starting at `offset` with length `size`.
pub fn slice(data: &[u8], offset: usize, size: usize) -> anyhow::Result<&[u8]> {
    let end = offset
        .checked_add(size)
        .ok_or_else(|| anyhow::anyhow!("slice range overflow: offset={offset}, size={size}"))?;
    data.get(offset..end).ok_or_else(|| {
        anyhow::anyhow!(
            "slice out of bounds: offset={offset}, size={size}, len={}",
            data.len()
        )
    })
}

/// Exclusively creates `path`, writes `bytes`, and syncs to disk without overwriting existing files.
///
/// Removes `path` only if creation succeeded and a subsequent write or sync failed.
pub fn write_new(path: &Path, bytes: &[u8]) -> anyhow::Result<()> {
    let mut file = OpenOptions::new().write(true).create_new(true).open(path)?;

    if let Err(err) = write_and_sync(&mut file, bytes) {
        drop(file);
        let _ = std::fs::remove_file(path);
        return Err(err);
    }

    Ok(())
}

fn write_and_sync(file: &mut std::fs::File, bytes: &[u8]) -> anyhow::Result<()> {
    file.write_all(bytes)?;
    file.sync_all()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    use std::fs;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU64, Ordering};

    static COUNTER: AtomicU64 = AtomicU64::new(0);

    fn unique_temp_dir(name: &str) -> PathBuf {
        let id = COUNTER.fetch_add(1, Ordering::Relaxed);
        let mut dir = std::env::temp_dir();
        dir.push(format!("rust_task_{name}_{}_{id}", std::process::id()));
        fs::create_dir_all(&dir).expect("create temp staging dir");
        dir
    }

    #[test]
    fn slice_exact_and_edge_cases() {
        let data = b"0123456789abcdef";
        assert_eq!(slice(data, 4, 6).unwrap(), b"456789");
        assert_eq!(slice(data, 0, data.len()).unwrap(), data);
        assert_eq!(slice(data, data.len(), 0).unwrap(), b"");
        assert!(slice(data, 14, 4).is_err());
        assert!(slice(data, data.len() + 1, 0).is_err());
    }

    #[test]
    fn slice_overflow_returns_err() {
        let data = b"abcdef";
        assert!(slice(data, usize::MAX, 1).is_err());
        assert!(slice(data, usize::MAX - 2, 5).is_err());
        assert!(slice(data, 1, usize::MAX).is_err());
    }

    #[test]
    fn write_new_creates_file_and_prevents_clobber() {
        let dir = unique_temp_dir("no_clobber");
        let target = dir.join("artifact.bin");

        write_new(&target, b"initial-payload").expect("first write_new should succeed");
        assert_eq!(fs::read(&target).unwrap(), b"initial-payload");

        let err =
            write_new(&target, b"overwritten-payload").expect_err("second write_new must fail");
        assert!(!err.to_string().is_empty());
        assert_eq!(
            fs::read(&target).unwrap(),
            b"initial-payload",
            "existing file must not be overwritten"
        );

        let _ = fs::remove_dir_all(&dir);
    }
}
