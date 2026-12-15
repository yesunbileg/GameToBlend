//! Only the metadata pages used by the offline census. No sockets, raw
//! payloads, event routes, external requests or game process are involved.

use super::{http, Library};
use anyhow::{ensure, Result};
use serde::Deserialize;
use serde_json::{json, Value};
use std::io::{BufRead, Read, Write};

const MAX_REQUEST: u64 = 8 << 10;
const MAX_REPLY: usize = 32 << 20;

#[derive(Deserialize)]
#[serde(untagged, deny_unknown_fields)]
enum Request {
    Page { endpoint: String, query: String },
    End { finish: bool },
}

fn write(out: &mut impl Write, value: &Value) -> Result<()> {
    let bytes = serde_json::to_vec(value)?;
    if bytes.len() > MAX_REPLY {
        out.write_all(b"{\"code\":422,\"data\":null}")?;
    } else {
        out.write_all(&bytes)?;
    }
    out.write_all(b"\n")?;
    out.flush()?;
    Ok(())
}

pub(super) fn run(lib: &Library, input: &mut impl BufRead, out: &mut impl Write) -> Result<()> {
    write(
        out,
        &json!({"status":"CENSUS_READY", "build":lib.build, "verified_sources":lib.sources}),
    )?;
    let mut line = Vec::new();
    // Allows page retries down to a single row on this pinned source.
    for _ in 0..200_000 {
        line.clear();
        Read::take(&mut *input, MAX_REQUEST + 1).read_until(b'\n', &mut line)?;
        ensure!(
            line.pop() == Some(b'\n')
                && line.iter().find(|b| !b.is_ascii_whitespace()) == Some(&b'{'),
            "invalid census framing"
        );
        let (endpoint, query) = match serde_json::from_slice(&line)? {
            Request::End { finish } => {
                ensure!(finish, "census termination must be true");
                return Ok(());
            }
            Request::Page { endpoint, query } => (endpoint, query),
        };
        ensure!(
            query.len() <= 2048 && !query.chars().any(char::is_control),
            "invalid census query"
        );
        let result = match endpoint.as_str() {
            "/v1/status" if query.is_empty() => {
                let mut status = lib.status();
                status["provider_active"] = json!(false);
                Ok(status)
            }
            "/v1/scenes" if query.is_empty() => Ok(Value::Array(
                lib.scenes
                    .iter()
                    .map(|(name, ids)| json!({"name":name,"instances":ids.len()}))
                    .collect(),
            )),
            "/v1/instances" => lib.instances_page(&query),
            "/v1/assets" => http::search(lib, &query),
            _ => anyhow::bail!("unknown offline census route"),
        };
        // Move large instance pages into the envelope without cloning the value.
        let mut response = json!({"code":if result.is_ok() {200} else {400}});
        response["data"] = result.unwrap_or(Value::Null);
        write(out, &response)?;
    }
    anyhow::bail!("census request limit reached")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::backend::Library;
    use serde_json::{json, Value};
    use std::io::{BufRead, Cursor};

    fn probe(requests: &[Value]) -> anyhow::Result<Vec<Value>> {
        let data: Vec<String> = requests.iter().map(|v| format!("{v}\n")).collect();
        let mut input = Cursor::new(data.concat());
        let mut replies = vec![];
        run(&Library::default(), &mut input, &mut replies)?;
        let mut tail = String::new();
        input.read_line(&mut tail)?;
        assert_eq!(tail, "{\"next_job\":true}\n");
        replies
            .split(|b| *b == b'\n')
            .filter(|s| !s.is_empty())
            .map(|s| Ok(serde_json::from_slice(s)?))
            .collect()
    }

    #[test]
    fn pages_match_existing_shapes_and_stop_before_packet_jobs() {
        let rows = probe(&[
            json!({"endpoint":"/v1/status","query":""}),
            json!({"endpoint":"/v1/scenes","query":""}),
            json!({"endpoint":"/v1/instances","query":"offset=0&limit=2"}),
            json!({"endpoint":"/v1/assets","query":"limit=200"}),
            json!({"endpoint":"/v1/instances","query":"limit=33"}),
            json!({"finish":true}),
            json!({"next_job":true}),
        ])
        .unwrap();
        assert_eq!(rows.len(), 6);
        assert_eq!(rows[0]["status"], "CENSUS_READY");
        assert_eq!(rows[1]["data"]["provider_active"], false);
        assert_eq!(rows[2], json!({"code":200,"data":[]}));
        assert_eq!(rows[3]["data"]["evidence"], "SERIALIZED_SCENE");
        assert_eq!(rows[4]["data"]["total"], 0);
        assert_eq!(rows[5], json!({"code":400,"data":null}));
    }

    #[test]
    fn reject_invalid_framing_raw_access_and_unknown_fields() {
        for request in [
            "{\"finish\":true}",
            "{\"finish\":false}\n",
            "{\"finish\":true,\"finish\":true}\n",
            "{\"finish\":true,\"query\":\"\"}\n",
            "{\"endpoint\":\"/v1/assets/1/raw\",\"query\":\"\"}\n",
            "{\"endpoint\":\"/v1/events\",\"query\":\"\"}\n",
            "{\"endpoint\":\"/v1/assets\",\"query\":\"x\",\"extra\":true}\n",
            "",
        ] {
            assert!(run(&Library::default(), &mut Cursor::new(request), &mut vec![]).is_err());
        }
    }
}
