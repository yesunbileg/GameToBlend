//! Loopback API for a local tool or a cooperating event provider.
use super::*;
use gda_runtime::{
    discovery::Discovery,
    events::{identifier, Event, Evidence},
};
use std::{
    borrow::Cow,
    collections::BTreeSet,
    io::{self, Read, Write},
    net::{TcpListener, TcpStream},
    sync::Mutex,
    time::{Duration, Instant},
};

pub(super) struct Reply<'a> {
    pub(super) code: u16,
    bytes: Cow<'a, [u8]>,
    digest: Option<String>,
}

fn response(code: u16, value: Value) -> Reply<'static> {
    Reply {
        code,
        bytes: Cow::Owned(value.to_string().into_bytes()),
        digest: None,
    }
}

fn error(code: u16, msg: &str) -> Reply<'static> {
    response(code, json!({"error":msg}))
}

pub(super) fn local_request<'a>(
    host: &str,
    hosts: impl IntoIterator<Item = &'a str>,
    origin: bool,
) -> bool {
    !origin && hosts.into_iter().eq([host])
}

pub(super) fn search(lib: &Library, query: &str) -> Result<Value> {
    let (mut q, mut kind) = (String::new(), String::new());
    let (mut offset, mut limit) = (0usize, 50usize);
    for (name, value) in url::form_urlencoded::parse(query.as_bytes()) {
        match name.as_ref() {
            "q" => q = value.to_lowercase(),
            "type" => kind = value.into_owned(),
            "offset" => offset = value.parse()?,
            "limit" => limit = value.parse()?,
            _ => anyhow::bail!("unknown parameter"),
        }
    }
    ensure!(
        q.len() <= 256 && (1..=200).contains(&limit),
        "invalid search"
    );
    let results: Vec<_> = lib
        .assets
        .values()
        .filter(|a| {
            (kind.is_empty() || a.category == kind)
                && (q.is_empty()
                    || a.name.to_lowercase().contains(&q)
                    || a.authored.iter().any(|p| p.to_lowercase().contains(&q)))
        })
        .collect();
    let total = results.len();
    let items: Vec<_> = results
        .into_iter()
        .skip(offset)
        .take(limit)
        .map(Asset::info)
        .collect();
    Ok(json!({"total":total,"offset":offset,"items":items}))
}

#[derive(Default)]
struct Action {
    observed: BTreeSet<String>,
    linked: BTreeSet<String>,
    unresolved: usize,
    truncated: bool,
}

impl Action {
    fn observe(&mut self, id: &str, selection: &Value) {
        self.observed.insert(id.to_owned());
        self.linked.remove(id);
        self.truncated |= selection["truncated"] == true;
        if let Some(missing) = selection["unresolved"].as_array() {
            self.unresolved += missing.len();
        }
        if let Some(assets) = selection["linked"].as_array() {
            for asset in assets {
                if let Some(target) = asset["id"].as_str() {
                    if !self.observed.contains(target) {
                        self.linked.insert(target.to_owned());
                    }
                }
            }
        }
    }
}

#[derive(Default)]
struct Feed {
    current: Option<(String, Discovery)>,
    actions: HashMap<String, Action>,
}

impl Feed {
    fn abort(&mut self, session: &str) -> bool {
        if self.current.as_ref().is_some_and(|(s, _)| s == session) {
            self.current = None;
            self.actions.clear();
            return true;
        }
        false
    }

    fn push(&mut self, lib: &Library, session: &str, event: &Evidence) -> Result<Value> {
        ensure!(identifier(session), "invalid session");
        let lookup = |query: Lookup<'_>| lib.binding(query);
        if matches!(event.event, Event::Start { .. }) {
            ensure!(
                self.current.is_none(),
                "an event provider is already active"
            );
            let mut state = Discovery::for_feed(session, GAME, &lib.build);
            let receipt = state.push(event, lookup).map_err(anyhow::Error::msg)?;
            self.current = Some((session.into(), state));
            return Ok(json!({"receipt":receipt}));
        }
        let (active, state) = self.current.as_mut().context("no active session")?;
        ensure!(active == session, "wrong session");
        let receipt = state.push(event, lookup).map_err(anyhow::Error::msg)?;
        let mut out = json!({"receipt":receipt});
        if let Some(action) = &receipt.action {
            match &event.event {
                Event::Action { .. } => {
                    self.actions.insert(action.clone(), Action::default());
                }
                Event::End { .. } => {
                    if let Some(summary) = self.actions.remove(action) {
                        out["summary"] = json!({"observed":summary.observed,"linked":summary.linked,
                            "unresolved":summary.unresolved,"truncated":summary.truncated});
                    }
                }
                _ => {
                    if let Some(summary) = self.actions.get_mut(action) {
                        if receipt.status == "UNRESOLVED" {
                            summary.unresolved += 1;
                        }
                        if let Some(id) = &receipt.id {
                            if receipt.status == "OBSERVED" && !summary.observed.contains(id) {
                                let selection =
                                    lib.selection(lib.asset(id).context("unknown binding")?)?;
                                summary.observe(id, &selection);
                                out["selection"] = selection;
                            }
                        }
                    }
                }
            }
        }
        if matches!(event.event, Event::Finish {}) {
            out["discovery"] = state.finish_counts().map_err(anyhow::Error::msg)?;
            self.current = None;
            out["incomplete_actions"] = json!(self.actions.len());
            self.actions.clear();
        }
        Ok(out)
    }
}

pub(super) fn binary<'a>(bytes: &'a [u8], expected: Option<&str>) -> Reply<'a> {
    if bytes.is_empty() {
        return error(422, "empty source payload");
    }
    let sha = sha256_bytes(bytes);
    if expected.is_some_and(|s| s != sha) {
        return error(409, "content mismatch");
    }
    Reply {
        code: 200,
        bytes: Cow::Borrowed(bytes),
        digest: Some(sha),
    }
}

// One fixed-length request per loopback connection. The limits also apply
// when the client disconnects early or omits the end of the headers.
fn dispatch<'a>(
    reader: &mut impl Read,
    host: &str,
    lib: &'a Library,
    feed: &Mutex<Feed>,
) -> Reply<'a> {
    let mut buf = [0; 16384];
    let mut len = 0;
    loop {
        let Ok(n @ 1..) = reader.read(&mut buf[len..]) else {
            return error(400, "incomplete request");
        };
        let start = len.saturating_sub(3);
        len += n;
        if buf[start..len].windows(4).any(|w| w == b"\r\n\r\n") {
            break;
        }
        if len == buf.len() {
            return error(400, "invalid request headers");
        }
    }
    let mut headers = [httparse::EMPTY_HEADER; 64];
    let mut req = httparse::Request::new(&mut headers);
    let Ok(httparse::Status::Complete(offset)) = req.parse(&buf[..len]) else {
        return error(400, "invalid request headers");
    };
    let values = |field: &'static str| {
        req.headers
            .iter()
            .filter(move |h| h.name.eq_ignore_ascii_case(field))
            .map(|h| std::str::from_utf8(h.value).unwrap_or(""))
    };
    if !local_request(
        host,
        values("Host"),
        values("Origin").next().is_some() || values("Sec-Fetch-Site").next().is_some(),
    ) {
        return error(403, "local clients only");
    }
    if values("Transfer-Encoding").next().is_some() || values("Content-Length").count() > 1 {
        return error(400, "expected a fixed length");
    }
    let url = req.path.unwrap_or_default();
    if url.len() > 2048 {
        return error(414, "URL too long");
    }
    let (path, query) = url.split_once('?').unwrap_or((url, ""));
    if req.method == Some("GET") {
        if path == "/v1/status" {
            let mut status = lib.status();
            status["provider_active"] = json!(feed.lock().is_ok_and(|f| f.current.is_some()));
            return response(200, status);
        }
        if path == "/v1/scenes" {
            return response(
                200,
                json!(lib
                    .scenes
                    .iter()
                    .map(|(name, ids)| json!({"name":name,"instances":ids.len()}))
                    .collect::<Vec<_>>()),
            );
        }
        if path == "/v1/instances" {
            return match lib.instances_page(query) {
                Ok(data) => response(200, data),
                Err(_) => error(400, "invalid scene or range"),
            };
        }
        if path == "/v1/assets" {
            return match search(lib, query) {
                Ok(data) => response(200, data),
                Err(_) => error(400, "invalid query"),
            };
        }
        if let Some(tail) = path.strip_prefix("/v1/assets/") {
            let (id, part) = tail.split_once('/').unwrap_or((tail, ""));
            let Some(asset) = lib.asset(id) else {
                return error(404, "unknown asset ID");
            };
            match part {
                "" => {
                    return match lib.selection(asset) {
                        Ok(selection) => response(200, selection),
                        Err(_) => error(422, "selection unavailable"),
                    }
                }
                "raw" | "payload" => {
                    let bytes = if part == "raw" {
                        lib.raw(asset)
                    } else {
                        lib.payload(asset)
                    };
                    let Ok(bytes) = bytes else {
                        return error(422, "payload unavailable");
                    };
                    return binary(bytes, (part == "raw").then_some(asset.sha256.as_str()));
                }
                _ => {}
            }
        }
    } else if let Some(session) = path.strip_prefix("/v1/events/") {
        if req.method == Some("DELETE") {
            return if feed.lock().is_ok_and(|mut f| f.abort(session)) {
                response(200, json!({"status":"ABORTED"}))
            } else {
                error(404, "unknown session")
            };
        }
        if req.method == Some("POST") {
            if !values("Content-Type").eq(["application/json"]) {
                return error(415, "expected application/json");
            }
            let Some(n @ 1..=8192) = values("Content-Length")
                .next()
                .and_then(|s| s.parse::<usize>().ok())
            else {
                return error(413, "expected 1 to 8192 bytes");
            };
            let mut body = vec![0; n];
            let have = (len - offset).min(n);
            body[..have].copy_from_slice(&buf[offset..offset + have]);
            if reader.read_exact(&mut body[have..]).is_err() {
                return error(400, "incomplete event");
            }
            let Ok(event) = serde_json::from_slice::<Evidence>(&body) else {
                return error(400, "invalid event");
            };
            let Ok(mut state) = feed.lock() else {
                return error(500, "provider unavailable");
            };
            let result = state.push(lib, session, &event);
            drop(state);
            return match result {
                Ok(data) => response(200, data),
                Err(_) => error(409, "invalid event, build, session or order"),
            };
        }
    }
    error(404, "unknown route")
}

struct TimedRead<'a> {
    socket: &'a TcpStream,
    deadline: Instant,
}
impl Read for TimedRead<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let remaining = self
            .deadline
            .checked_duration_since(Instant::now())
            .ok_or(io::ErrorKind::TimedOut)?;
        self.socket.set_read_timeout(Some(remaining))?;
        self.socket.read(buf)
    }
}

fn exchange(
    mut stream: TcpStream,
    host: &str,
    lib: &Library,
    feed: &Mutex<Feed>,
) -> io::Result<()> {
    let mut reader = TimedRead {
        socket: &stream,
        deadline: Instant::now() + Duration::from_secs(5),
    };
    let reply = dispatch(&mut reader, host, lib, feed);
    stream.set_write_timeout(Some(Duration::from_secs(5)))?;
    let label = match reply.code {
        200 => "OK",
        400 => "Bad Request",
        403 => "Forbidden",
        404 => "Not Found",
        409 => "Conflict",
        413 => "Content Too Large",
        414 => "URI Too Long",
        415 => "Unsupported Media Type",
        422 => "Unprocessable Content",
        _ => "Server Error",
    };
    let headers = match reply.digest {
        Some(hash) => format!("Content-Type: application/octet-stream\r\nX-Content-SHA256: {hash}"),
        None => "Content-Type: application/json".to_owned(),
    };
    write!(stream,"HTTP/1.1 {} {label}\r\n{headers}\r\nContent-Length: {}\r\nConnection: close\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n\r\n",reply.code,reply.bytes.len())?;
    stream.write_all(&reply.bytes)
}

pub(super) fn serve(lib: Library, port: u16) -> Result<()> {
    let server = TcpListener::bind(("127.0.0.1", port))?;
    let host = server.local_addr()?.to_string();
    let feed = Mutex::new(Feed::default());
    println!(
        "{}",
        json!({"url":format!("http://{host}/v1"),"status":lib.status()})
    );
    std::thread::scope(|s| {
        for _ in 0..4 {
            s.spawn(|| {
                for request in server.incoming() {
                    let Ok(stream) = request else { break };
                    let _ = exchange(stream, &host, &lib, &feed);
                }
            });
        }
    });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bounded_http_request_and_event_response() {
        let lib = Library {
            build: "v1".into(),
            ..Default::default()
        };
        let feed = std::sync::Mutex::new(Feed::default());
        let send =
            |request: &str| dispatch(&mut request.as_bytes(), "127.0.0.1:8080", &lib, &feed).code;
        let base="POST /v1/events/test HTTP/1.1\r\nHost: 127.0.0.1:8080\r\nContent-Type: application/json\r\n";
        let start = r#"{"event":"start","game":"wz2","build":"v1","at_us":1,"session":"test"}"#;
        assert_eq!(send(&format!("{base}Content-Length: 8193\r\n\r\n")), 413);
        assert_eq!(send(&format!("{base}Content-Length: 30\r\n\r\n{{}}")), 400);
        assert_eq!(
            send(&format!(
                "{base}Content-Length: {}\r\n\r\n{start}",
                start.len()
            )),
            200
        );
        assert_eq!(
            send("GET /v1/status HTTP/1.1\r\nHost: 127.0.0.1:8080\r\n\r\n"),
            200
        );
        assert_eq!(
            send("DELETE /v1/events/test HTTP/1.1\r\nHost: 127.0.0.1:8080\r\n\r\n"),
            200
        );
    }
    #[test]
    fn action_summary_deduplicates_and_promotes_explicit_use() {
        let mut action = Action::default();
        let graph =
            json!({"truncated":false,"linked":[{"id":"mesh"},{"id":"material"}],"unresolved":[]});
        action.observe("prefab", &graph);
        action.observe("mesh", &json!({"truncated":false,"linked":[]}));
        action.observe("prefab", &graph);
        assert_eq!(action.linked, BTreeSet::from(["material".to_string()]));
        assert_eq!(action.observed.len(), 2);
    }

    #[test]
    fn disconnected_provider_can_be_replaced_without_restarting_library() {
        let mut feed = Feed::default();
        let lib = Library {
            build: "v1".into(),
            ..Library::default()
        };
        let event = Evidence {
            at_us: 0,
            event: Event::Start {
                session: "p1".into(),
                game: GAME.into(),
                build: "v1".into(),
            },
        };
        feed.push(&lib, "p1", &event).unwrap();
        assert!(feed.push(&lib, "p1", &event).is_err());
        assert!(!feed.abort("p2"));
        assert!(feed.abort("p1"));
        assert!(!feed.abort("p1"));
        feed.push(&lib, "p1", &event).unwrap();
    }

    fn post(lib: &Library, feed: &Mutex<Feed>, event: Value) -> Value {
        let body = event.to_string();
        let host = "127.0.0.1:8080";
        let req = format!(
            "POST /v1/events/test HTTP/1.1\r\nHost: {host}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}",
            body.len()
        );
        let r = dispatch(&mut req.as_bytes(), host, lib, feed);
        assert_eq!(r.code, 200);
        serde_json::from_slice(r.bytes.as_ref()).unwrap()
    }

    #[test]
    fn live_discovery_aborted_stream_does_not_contaminate_replacement() {
        let lib = Library {
            build: "v1".into(),
            ..Default::default()
        };
        let feed = Mutex::new(Feed::default());
        let send = |row| post(&lib, &feed, row);
        let start = json!({"at_us":0,"event":"start","session":"test","game":GAME,"build":"v1"});
        send(start.clone());
        send(json!({"at_us":1,"event":"action","id":"aborted"}));
        assert!(feed.lock().unwrap().abort("test"));
        assert!(send(start).get("discovery").is_none());
        send(json!({"at_us":1,"event":"action","id":"enter"}));
        send(json!({"at_us":2,"event":"request","action":"enter","request":"hint"}));
        let bind = send(
            json!({"at_us":3,"event":"bind","handle":"missing","id":"1".repeat(64),"sha256":"2".repeat(64)}),
        );
        assert_eq!(bind["receipt"]["status"], "UNRESOLVED");
        send(json!({"at_us":4,"event":"render","action":"enter","handle":"missing"}));
        let end = send(json!({"at_us":5,"event":"end","action":"enter"}));
        assert_eq!(end["summary"]["unresolved"], 1);
        assert!(end.get("discovery").is_none());
        let done = send(json!({"at_us":6,"event":"finish"}));
        assert_eq!(done["incomplete_actions"], 0);
        assert_eq!(
            done["discovery"],
            json!({
                "evidence":"PROVIDER_REPORTED","stock_runtime_verified":false,
                "counts":{"events":7,"requested":1,"loaded":0,"bound":1,"uses":1,
                    "resolved":0,"observed":0,"unresolved":2,"incomplete_actions":0}
            })
        );
        assert!(feed.lock().unwrap().current.is_none());
    }

    #[test]
    fn live_discovery_keeps_selection_and_observation_distinct() {
        let mut lib = Library {
            build: "v1".into(),
            ..Default::default()
        };
        // A media selection carries no serialized object edges. No source file needed.
        let key = AssetKey::new(GAME, &lib.build, &"a".repeat(64), "bank", -42).unwrap();
        let id = asset_id(&key, Some(3));
        let digest = sha256_bytes(b"fixture");
        lib.insert(Asset {
            id: id.clone(),
            key,
            member: 0,
            category: "audio",
            name: "sound".into(),
            authored: vec![],
            media_id: Some(3),
            sha256: digest.clone(),
            offset: 0,
            size: 7,
        })
        .unwrap();
        let feed = Mutex::new(Feed::default());
        let send = |row| post(&lib, &feed, row);
        send(json!({"at_us":0,"event":"start","session":"test","game":GAME,"build":"v1"}));
        let bound = send(json!({"at_us":1,"event":"bind","handle":"h","id":id,"sha256":digest}));
        assert_eq!(bound["receipt"]["status"], "LOADED");
        assert!(bound.get("selection").is_none());
        send(json!({"at_us":2,"event":"action","id":"listen"}));
        let play = json!({"at_us":3,"event":"play","action":"listen","handle":"h"});
        assert_eq!(send(play.clone())["selection"]["root"]["id"], id);
        assert!(send(play).get("selection").is_none());
        let done = send(json!({"at_us":4,"event":"finish"}));
        assert_eq!(done["incomplete_actions"], 1);
        assert_eq!(done["discovery"]["counts"]["incomplete_actions"], 1);
        assert_eq!(done["discovery"]["counts"]["resolved"], 1);
        assert_eq!(done["discovery"]["counts"]["observed"], 2);
        assert!(done["discovery"].get("assets").is_none());
        assert!(done["discovery"].get("unresolved_sample").is_none());
        assert!(!done.to_string().contains(&id));
    }
}
