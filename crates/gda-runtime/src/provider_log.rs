//! Read one bounded, already completed log from a cooperating provider.
//! A GDATB marker is an opt-in convention, not a Unity stock-player event
//! or an authenticity guarantee. Never infer events from generic diagnostics.
use crate::events::{parse_events, Event, Evidence};
use std::io::{BufRead, Read};

const MAX_BYTES: u64 = 16 * 1024 * 1024;
const MARKER: &str = "GDATB_EVENT_V1 ";

/// Accept either v1 JSONL or dedicated marked lines in a UTF-8 player log.
/// Readers must be finite (e.g. a regular file, not a live tail). The caller
/// must verify the expected provider, session and build before correlation.
/// Unrelated player diagnostics never leave the adapter.
pub fn read_provider_log<R: BufRead>(reader: R) -> Result<Vec<Evidence>, String> {
    let mut input = String::new();
    reader
        .take(MAX_BYTES + 1)
        .read_to_string(&mut input)
        .map_err(|_| "cannot read UTF-8 provider log")?;
    if input.len() as u64 > MAX_BYTES {
        return Err("provider log exceeds 16 MiB".into());
    }
    let input = input.strip_prefix('\u{feff}').unwrap_or(&input);
    let mut marked = String::new();
    let stream = if input.lines().any(|line| line.starts_with(MARKER)) {
        for line in input.lines() {
            if let Some(payload) = line.strip_prefix(MARKER) {
                marked.push_str(payload);
                marked.push('\n');
            } else if line.trim_start().starts_with('{') || line.contains("GDATB_EVENT_") {
                // Do not accidentally drop a second stream, malformed marker,
                // unsupported version or prefixed/timestamped event.
                return Err("mixed or ambiguous provider log format".into());
            }
        }
        marked.as_str()
    } else {
        input
    };

    let first = stream
        .lines()
        .next()
        .filter(|s| s.len() <= 8192)
        .ok_or("missing or oversized provider start")?;
    let header: Evidence = serde_json::from_str(first).map_err(|_| "invalid provider start")?;
    let Event::Start {
        session,
        game,
        build,
    } = header.event
    else {
        return Err("missing provider start".into());
    };
    // Reuse exactly the v1 parser's field, order, count and size limits.
    // Suppress parser details that could expose arbitrary log content.
    parse_events(stream, &session, &game, &build)
        .map_err(|_| "invalid or incomplete provider event stream".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{repeat, BufReader};

    const START: &str =
        r#"{"at_us":0,"event":"start","session":"sample","game":"fixture","build":"v1"}"#;
    const FINISH: &str = r#"{"at_us":4,"event":"finish"}"#;

    #[test]
    fn owned_fixture_preserves_only_provider_rows() {
        let rows = [
            START,
            r#"{"at_us":1,"event":"action","id":"enter"}"#,
            r#"{"at_us":1,"event":"request","action":"enter","request":"rock"}"#,
            r#"{"at_us":3,"event":"end","action":"enter"}"#,
            FINISH,
        ];
        let raw = rows.join("\n");
        let mut log = String::from("\u{feff}Player initialized\r\n");
        for line in rows {
            log.push_str(&format!(
                "{MARKER}{line}\r\nUnityEngine.Debug:Log (object)\r\n"
            ));
        }
        let a = read_provider_log(raw.as_bytes()).unwrap();
        let b = read_provider_log(BufReader::with_capacity(1, log.as_bytes())).unwrap();
        assert_eq!(a.len(), 5);
        assert_eq!(
            serde_json::to_vec(&a).unwrap(),
            serde_json::to_vec(&b).unwrap()
        );
        assert!(matches!(a[2].event, Event::Request { .. }));
    }

    #[test]
    fn never_promotes_arbitrary_log_content() {
        for bad in [
            String::new(),
            String::from("open(\"/data/fixture\", O_RDONLY) = 4\nScene loaded"),
            format!("quoted {MARKER}{START}\n{MARKER}{FINISH}"),
            format!("{START}\n{MARKER}{FINISH}\n"),
            format!("{MARKER}{START}\n{FINISH}"),
            format!("{MARKER}{START}\nGDATB_EVENT_V2 {{}}\n{MARKER}{FINISH}"),
            format!("{MARKER}{START}\n  {MARKER}{FINISH}\n{MARKER}{FINISH}"),
            format!("{MARKER}{START}\n{MARKER}not-valid\n{MARKER}{FINISH}"),
            format!("{MARKER}{START}\n{MARKER}{START}\n{MARKER}{FINISH}"),
            format!("{MARKER}{START}\n{MARKER}{FINISH}\n{MARKER}{FINISH}"),
            format!("{START}\n{{\"at_us\":9,\"event\":\"action\",\"id\":\"a\"}}\n{FINISH}"),
            format!("{START}\n"),
            format!("{START}\n\n{FINISH}"),
            format!("{FINISH}\n"),
        ] {
            assert!(read_provider_log(bad.as_bytes()).is_err());
        }
    }

    #[test]
    fn rejects_malformed_data_without_echoing_log_content() {
        let sensitive = format!("{MARKER}{START}\n{MARKER}private_diagnostic\n{MARKER}{FINISH}");
        let err = read_provider_log(sensitive.as_bytes()).unwrap_err();
        assert!(!err.contains("private_diagnostic"));
        assert!(read_provider_log(&[0xff_u8][..]).is_err());
    }

    #[test]
    fn byte_budget_covers_even_non_event_lines() {
        let mut input = BufReader::new(repeat(b'x').take(MAX_BYTES + 2));
        assert!(read_provider_log(&mut input).is_err());
        let mut remaining = Vec::new();
        input.read_to_end(&mut remaining).unwrap();
        assert_eq!(remaining, [b'x']);
    }

    #[test]
    fn payload_bound_does_not_include_marker_or_newline() {
        for prefix in ["", MARKER] {
            let padded = format!("{START:<8192}");
            let good = format!("{prefix}{padded}\r\n{prefix}{FINISH}\r\n");
            assert_eq!(read_provider_log(good.as_bytes()).unwrap().len(), 2);
            let bad = format!("{prefix}{padded} \r\n{prefix}{FINISH}\r\n");
            assert!(read_provider_log(bad.as_bytes()).is_err());
        }
    }
}
