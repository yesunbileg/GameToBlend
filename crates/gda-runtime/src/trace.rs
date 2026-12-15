#![forbid(unsafe_code)]

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OpenEvent {
    pub path: String,
    pub opened: bool,
    pub raw: String,
}

pub fn parse(log: &str) -> Vec<OpenEvent> {
    let mut out = Vec::new();
    for line in log.lines() {
        if line.contains("<unfinished") || line.contains("<resumed") {
            continue;
        }
        let Some(ev) = parse_line(line) else {
            continue;
        };
        if is_asset_path(&ev.path) {
            out.push(ev);
        }
    }
    out
}

fn parse_line(line: &str) -> Option<OpenEvent> {
    let syscall_pos = find_syscall(line)?;
    let after_name = line.get(syscall_pos..)?;
    let open_paren = after_name.find('(')?;
    let args_start = syscall_pos.checked_add(open_paren)?.checked_add(1)?;
    let args_slice = line.get(args_start..)?;

    let (path, after_quote_idx) = extract_quoted_path(args_slice)?;
    let rest_after_path = args_slice.get(after_quote_idx..)?;

    let eq_rel = find_result_eq(rest_after_path)?;
    let ret_slice = rest_after_path.get(eq_rel.checked_add(1)?..)?.trim_start();
    let opened = parse_syscall_result(ret_slice)?;

    Some(OpenEvent {
        path,
        opened,
        raw: line.to_string(),
    })
}

fn find_syscall(line: &str) -> Option<usize> {
    for name in ["openat2", "openat", "open"] {
        let mut search_from = 0usize;
        while let Some(rel) = line.get(search_from..)?.find(name) {
            let idx = search_from.checked_add(rel)?;
            let before_ok = idx == 0
                || !line
                    .as_bytes()
                    .get(idx.checked_sub(1)?)
                    .is_some_and(|b| b.is_ascii_alphanumeric() || *b == b'_');
            let after_idx = idx.checked_add(name.len())?;
            let after_ok = line
                .as_bytes()
                .get(after_idx)
                .is_some_and(|b| *b == b'(' || b.is_ascii_whitespace());
            if before_ok && after_ok {
                return Some(idx);
            }
            search_from = idx.checked_add(1)?;
        }
    }
    None
}

fn extract_quoted_path(s: &str) -> Option<(String, usize)> {
    let quote_rel = s.find('"')?;
    let mut bytes_out: Vec<u8> = Vec::new();
    let raw = s.as_bytes();
    let mut i = quote_rel.checked_add(1)?;

    while i < raw.len() {
        let b = *raw.get(i)?;
        if b == b'"' {
            let end_idx = i.checked_add(1)?;
            let path = String::from_utf8(bytes_out).ok()?;
            return Some((path, end_idx));
        }
        if b == b'\\' {
            i = i.checked_add(1)?;
            let esc = *raw.get(i)?;
            match esc {
                b'"' => bytes_out.push(b'"'),
                b'\\' => bytes_out.push(b'\\'),
                b'n' => bytes_out.push(b'\n'),
                b'r' => bytes_out.push(b'\r'),
                b't' => bytes_out.push(b'\t'),
                b'0'..=b'7' => {
                    let mut val: u16 = u16::from(esc.checked_sub(b'0')?);
                    for _ in 0..2 {
                        let next_idx = i.checked_add(1)?;
                        if let Some(&nb) = raw.get(next_idx) {
                            if (b'0'..=b'7').contains(&nb) {
                                val = val
                                    .checked_mul(8)?
                                    .checked_add(u16::from(nb.checked_sub(b'0')?))?;
                                i = next_idx;
                            } else {
                                break;
                            }
                        } else {
                            break;
                        }
                    }
                    let byte_val = u8::try_from(val).ok()?;
                    bytes_out.push(byte_val);
                }
                other => bytes_out.push(other),
            }
            i = i.checked_add(1)?;
        } else {
            bytes_out.push(b);
            i = i.checked_add(1)?;
        }
    }
    None
}

fn find_result_eq(s: &str) -> Option<usize> {
    let mut depth: usize = 0;
    let mut in_quotes = false;
    let mut escaped = false;
    let bytes = s.as_bytes();

    for (idx, &b) in bytes.iter().enumerate() {
        if in_quotes {
            if escaped {
                escaped = false;
            } else if b == b'\\' {
                escaped = true;
            } else if b == b'"' {
                in_quotes = false;
            }
            continue;
        }
        match b {
            b'"' => in_quotes = true,
            b'(' | b'{' | b'[' => depth = depth.checked_add(1)?,
            b')' | b'}' | b']' => depth = depth.saturating_sub(1),
            b'=' if depth == 0 => return Some(idx),
            _ => {}
        }
    }
    None
}

fn parse_syscall_result(s: &str) -> Option<bool> {
    let token = s.split(|c: char| c.is_whitespace() || c == '<').next()?;
    if token == "?" {
        return None;
    }
    let val: i64 = token.parse().ok()?;
    Some(val >= 0)
}

fn is_asset_path(path: &str) -> bool {
    if path.is_empty() {
        return false;
    }
    let lower = path.to_ascii_lowercase();
    for seg in ["/streamingassets/", "/bundles/"] {
        if lower.contains(seg) {
            return true;
        }
    }
    if lower.ends_with("/streamingassets") || lower.ends_with("/bundles") {
        return true;
    }
    let file_name = lower.rsplit('/').next().unwrap_or(lower.as_str());
    if matches!(
        file_name,
        "level0"
            | "level1"
            | "globalgamemanagers"
            | "unity_builtin_extra"
            | "unity default resources"
    ) {
        return true;
    }
    let Some((_, ext)) = file_name.rsplit_once('.') else {
        return false;
    };
    matches!(
        ext,
        "png"
            | "jpg"
            | "jpeg"
            | "webp"
            | "bmp"
            | "tga"
            | "exr"
            | "hdr"
            | "wav"
            | "ogg"
            | "mp3"
            | "flac"
            | "aac"
            | "bank"
            | "bnk"
            | "wem"
            | "pck"
            | "fsb"
            | "assets"
            | "ress"
            | "fbx"
            | "obj"
            | "glb"
            | "gltf"
            | "dae"
            | "blend"
            | "asset"
            | "bundle"
            | "unity3d"
            | "pak"
            | "uasset"
            | "umap"
            | "prefab"
            | "mat"
            | "anim"
            | "controller"
            | "ttf"
            | "otf"
            | "woff"
            | "woff2"
            | "shader"
            | "hlsl"
            | "glsl"
            | "cginc"
            | "mp4"
            | "webm"
            | "mov"
            | "avi"
            | "bytes"
            | "bin"
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn parses_successful_open_and_openat_with_pid_and_fd() {
        let log = "1042 open(\"/game/Data/StreamingAssets/level1\", O_RDONLY) = 4\n\
               [pid 1043] openat(AT_FDCWD, \"/game/Textures/hero.png\", O_RDONLY|O_CLOEXEC) = 5\n";
        let events = parse(log);
        assert_eq!(events.len(), 2);
        assert_eq!(events[0].path, "/game/Data/StreamingAssets/level1");
        assert!(events[0].opened);
        assert_eq!(events[1].path, "/game/Textures/hero.png");
        assert!(events[1].opened);
    }

    #[test]
    fn parses_failed_openat2_and_ignores_unfinished() {
        let log = "2001 openat2(3, \"/game/Bundles/missing_pack\", 0x7fff1234, 24) = -2 ENOENT (No such file or directory)\n\
               2002 open(\"/game/Textures/deferred.png\", O_RDONLY <unfinished ...>\n\
               2002 <... open resumed> ) = 6\n";
        let events = parse(log);
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].path, "/game/Bundles/missing_pack");
        assert!(!events[0].opened);
    }

    #[test]
    fn decodes_escaped_octal_and_preserves_utf8() {
        // "монгол.png" in UTF-8 bytes:
        // м: d0 bc, о: d0 be, н: d0 bd, г: d0 b3, о: d0 be, л: d0 bb
        let log = "3000 openat(AT_FDCWD, \"/assets/\\320\\274\\320\\276\\320\\275\\320\\263\\320\\276\\320\\273\\\"test\\134.png\", O_RDONLY) = 7\n";
        let events = parse(log);
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].path, "/assets/монгол\"test\\.png");
        assert!(events[0].opened);
    }
}
