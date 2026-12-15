//! Loopback API for a local tool or a cooperating event provider.
use super::*;
use gda_runtime::{
    correlate::Session,
    events::{identifier, Event, Evidence},
};
use std::{collections::BTreeSet, io::Cursor};
use tiny_http::{Header, Method, Request, Response, Server};

type Reply = Response<Cursor<Vec<u8>>>;

fn response(code: u16, value: Value) -> Reply {
    Response::from_data(value.to_string().into_bytes())
        .with_status_code(code)
        .with_header(Header::from_bytes("Content-Type", "application/json").unwrap())
}

fn error(code: u16, msg: &str) -> Reply {
    response(code, json!({"error":msg}))
}

pub(super) fn local_request<'a>(
    host: &str,
    hosts: impl IntoIterator<Item = &'a str>,
    origin: bool,
) -> bool {
    !origin && hosts.into_iter().eq([host])
}

fn search(lib: &Library, query: &str) -> Result<Value> {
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
    current: Option<(String, Session)>,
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
            let mut state = Session::new(session, GAME, &lib.build);
            let receipt = state.push(event, lookup)?;
            self.current = Some((session.into(), state));
            return Ok(json!({"receipt":receipt}));
        }
        let (active, state) = self.current.as_mut().context("no active session")?;
        ensure!(active == session, "wrong session");
        let receipt = state.push(event, lookup)?;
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
        if matches!(event.event, Event::Finish) {
            self.current = None;
            out["incomplete_actions"] = json!(self.actions.len());
            self.actions.clear();
        }
        Ok(out)
    }
}

pub(super) fn binary(bytes: &[u8], expected: Option<&str>) -> Reply {
    if bytes.is_empty() {
        return error(422, "empty source payload");
    }
    let sha = sha256_bytes(bytes);
    if expected.is_some_and(|s| s != sha) {
        return error(409, "content mismatch");
    }
    Response::from_data(bytes.to_vec())
        .with_header(Header::from_bytes("Content-Type", "application/octet-stream").unwrap())
        .with_header(Header::from_bytes("X-Content-SHA256", sha).unwrap())
}

fn handle(req: &mut Request, host: &str, lib: &Library, feed: &mut Feed) -> Reply {
    let hosts = req
        .headers()
        .iter()
        .filter(|h| h.field.equiv("Host"))
        .map(|h| h.value.as_str());
    let origin = req
        .headers()
        .iter()
        .any(|h| h.field.equiv("Origin") || h.field.equiv("Sec-Fetch-Site"));
    if !local_request(host, hosts, origin) {
        return error(403, "local clients only");
    }
    if req.url().len() > 2048 {
        return error(414, "URL too long");
    }
    let url = req.url().to_owned();
    let (path, query) = url.split_once('?').unwrap_or((&url, ""));
    if req.method() == &Method::Get {
        if path == "/v1/status" {
            let mut status = lib.status();
            status["provider_active"] = json!(feed.current.is_some());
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
    } else if req.method() == &Method::Delete {
        if let Some(session) = path.strip_prefix("/v1/events/") {
            return if feed.abort(session) {
                response(200, json!({"status":"ABORTED"}))
            } else {
                error(404, "unknown session")
            };
        }
    } else if req.method() == &Method::Post {
        if let Some(session) = path.strip_prefix("/v1/events/") {
            if !req
                .headers()
                .iter()
                .any(|h| h.field.equiv("Content-Type") && h.value.as_str() == "application/json")
            {
                return error(415, "expected application/json");
            }
            let Some(n @ 1..=8192) = req.body_length() else {
                return error(413, "expected 1 to 8192 bytes");
            };
            let mut buf = vec![0; n];
            if req.as_reader().read_exact(&mut buf).is_err() {
                return error(400, "incomplete event");
            }
            let Ok(e) = serde_json::from_slice::<Evidence>(&buf) else {
                return error(400, "invalid event");
            };
            return match feed.push(lib, session, &e) {
                Ok(data) => response(200, data),
                Err(_) => error(409, "invalid event, build, session or order"),
            };
        }
    }
    error(404, "unknown route")
}

pub(super) fn serve(lib: Library, port: u16) -> Result<()> {
    let server = Server::http(("127.0.0.1", port)).map_err(|e| anyhow::anyhow!("{e}"))?;
    let host = server
        .server_addr()
        .to_ip()
        .context("local address")?
        .to_string();
    let mut feed = Feed::default();
    println!(
        "{}",
        json!({"url":format!("http://{host}/v1"),"status":lib.status()})
    );
    for mut req in server.incoming_requests() {
        let mut reply = handle(&mut req, &host, &lib, &mut feed);
        reply.add_header(Header::from_bytes("Cache-Control", "no-store").unwrap());
        reply.add_header(Header::from_bytes("X-Content-Type-Options", "nosniff").unwrap());
        if req.respond(reply).is_err() {
            eprintln!("client disconnected");
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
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
}
