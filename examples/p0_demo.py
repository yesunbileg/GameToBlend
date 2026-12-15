"""Source-backed QA of the compiled GDATB CLI. No stock gameplay is observed.

Linux: python3 p0_demo.py /path/to/game-direct-api SOURCE_ROOT [--inspect]
The Rust backend verifies local source files. Provider events are fabricated
by this helper, never read from a game. No assets are saved or printed.
"""

import argparse
import hashlib
import http.client
import json
import os
import re
import selectors
import subprocess
import tempfile
import time
from pathlib import Path

HOUR = 3_600_000_000
DAY = 24 * HOUR
SESSION = "synthetic-p0-demo"


class DemoError(ValueError):
    """Only internal non-sensitive descriptions are allowed here."""


def check(ok, context):
    if not ok:
        raise DemoError(context)


def endpoint(stream):
    """Read only the first bounded startup line; never connect off loopback."""
    deadline = time.monotonic() + 300
    buf = bytearray()
    with selectors.DefaultSelector() as sel:
        sel.register(stream, selectors.EVENT_READ)
        while b"\n" not in buf:
            left = deadline - time.monotonic()
            check(left > 0 and sel.select(left), "backend startup timeout")
            chunk = os.read(stream.fileno(), 4096)
            check(chunk and len(buf) + len(chunk) <= 65536, "invalid backend startup")
            buf.extend(chunk)
    url = json.loads(buf.split(b"\n", 1)[0])["url"]
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})/v1", url)
    check(match and 0 < int(match[1]) <= 65535, "not a loopback endpoint")
    return int(match[1])


def request(port, route, event=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        if event is None:
            conn.request("GET", "/v1/" + route)
        else:
            conn.request("POST", "/v1/" + route, json.dumps(event).encode(),
                         {"Content-Type": "application/json"})
        reply = conn.getresponse()
        check(reply.status == 200, f"unexpected HTTP {reply.status}")
        check(reply.getheader("Content-Type") == "application/json", "bad media type")
        check(0 < int(reply.getheader("Content-Length")) <= 2**20, "bad reply size")
        return json.loads(reply.read())
    finally:
        conn.close()


def fixture(status, asset):
    return [
        dict(at_us=0, event="start", game=status["game"], build=status["build"], session=SESSION),
        dict(at_us=1, event="bind", handle="h", id=asset["id"], sha256=asset["sha256"]),
        dict(at_us=HOUR, event="action", id="demo"),
        dict(at_us=HOUR + 1, event="render", action="demo", handle="h"),
        dict(at_us=DAY, event="end", action="demo"),
        dict(at_us=DAY + 1, event="finish"),
    ]


def verify_discovery(report, asset=None):
    check(report["stock_runtime_verified"] is False and report["evidence"] == "PROVIDER_REPORTED",
          "misclassified fixture evidence")
    expected = dict(events=6, requested=0, loaded=0, bound=1, resolved=1, uses=1,
                    observed=1, unresolved=0, incomplete_actions=0)
    check(all(report["counts"][k] == v for k, v in expected.items()), "wrong discovery counts")
    if asset is None:
        check("assets" not in report, "HTTP returned more than session totals")
        return
    check(list(report["assets"]) == [asset["id"]], "unexpected asset in discovery")
    item = report["assets"][asset["id"]]
    check(item["sha256"] == asset["sha256"] and item["category"] == asset["type"],
          "discovery identity mismatch")
    check(item["first_loaded"]["at_us"] == 1 and item["first_observed"]["at_us"] == HOUR + 1
          and item["observed_actions"] == ["demo"], "misattributed discovery action")


def exercise(port):
    status = request(port, "status")
    check(not status["provider_active"] and status["verified_sources"] > 0, "not a fresh index")
    asset = request(port, "assets?type=material&limit=1")["items"][0]
    check(asset["type"] == "material" and all(re.fullmatch("[a-f0-9]{64}", asset[k])
          for k in ("id", "sha256")), "invalid material identity")
    rows = fixture(status, asset)
    replies = [request(port, "events/" + SESSION, row) for row in rows]
    expected = ["ACCEPTED", "LOADED", "ACCEPTED", "OBSERVED", "ACCEPTED", "ACCEPTED"]
    for index, (row, reply, label) in enumerate(zip(rows, replies, expected), 1):
        r = reply["receipt"]
        check((r["sequence"], r["status"], r["at_us"]) == (index, label, row["at_us"]),
              "wrong event receipt")
    check("selection" not in replies[1], "a bind should not count as a use")
    selection = replies[3]["selection"]
    check(selection["root"] == asset, "selection identity mismatch")
    summary = replies[4]["summary"]
    check(summary["observed"] == [asset["id"]], "wrong fixture use")
    check(summary["linked"] == sorted({s["id"] for s in selection["linked"]} - {asset["id"]}),
          "dependency was mistaken for a use")
    check(summary["unresolved"] == len(selection["unresolved"]) and
          summary["truncated"] == selection["truncated"], "incomplete graph not disclosed")
    verify_discovery(replies[5]["discovery"])
    check(not request(port, "status")["provider_active"], "session remained open")
    return status, asset, rows, summary


def invoke(exe, *args, timeout=15):
    result = subprocess.run([exe, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, check=True, timeout=timeout)
    return json.loads(result.stdout)


def simulate(exe, directory, status, asset):
    plan = dict(game=status["game"], build=status["build"], initial="initial", until_us=DAY,
                states=[dict(id="initial", next=dict(to="visible", after_us=HOUR)),
                        dict(id="visible", assets=[asset["id"]],
                             next=dict(to="complete", after_us=DAY - HOUR)),
                        dict(id="complete")])
    path = directory / "plan.json"
    data = json.dumps(plan, separators=(",", ":")).encode()
    path.write_bytes(data)
    report = invoke(exe, "simulate", path)
    check(report["mode"] == "simulated" and report["runtime_observed"] is False,
          "misclassified simulation")
    check(report["plan_sha256"] == hashlib.sha256(data).hexdigest() and
          report["candidate_ids"] == [asset["id"]], "plan identity mismatch")
    check(report["timeline"] == [dict(state="initial", at_us=0), dict(state="visible", at_us=HOUR),
          dict(state="complete", at_us=DAY)] and report["until_us"] == DAY and
          report["final_state"] == "complete", "wrong virtual clock")
    return report["plan_sha256"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--inspect", action="store_true", help="reindex once to verify offline replay")
    args = parser.parse_args()
    exe = args.binary.resolve(strict=True)
    with subprocess.Popen([exe, "backend", args.source], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            status, asset, rows, summary = exercise(endpoint(proc.stdout))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    with tempfile.TemporaryDirectory() as temp:
        d = Path(temp)
        digest = simulate(exe, d, status, asset)
        if args.inspect:
            log = d / "synthetic.jsonl"
            log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            replay = invoke(exe, "inspect-events", log, SESSION, status["game"], status["build"],
                            args.source, timeout=300)
            check(replay["source_checked"] is True and replay["mode"] == "provider_reported"
                  and replay["event_count"] == len(rows) and replay["session"] == SESSION
                  and replay["build"] == status["build"] and replay["game"] == status["game"],
                  "replay was not source-checked")
            verify_discovery(replay["discovery"], asset)
    print(json.dumps(dict(mode="synthetic_fixture", stock_runtime_verified=False,
                          verified_sources=status["verified_sources"], asset_id=asset["id"],
                          synthetic_events=len(rows), dependencies=len(summary["linked"]),
                          unresolved=summary["unresolved"], truncated=summary["truncated"],
                          simulated_us=DAY, plan_sha256=digest, source_replayed=args.inspect)))


if __name__ == "__main__":
    try:
        main()
    except DemoError as error:
        raise SystemExit(f"GDATB demo failed: {error}") from None
    except (OSError, subprocess.SubprocessError, http.client.HTTPException, ValueError,
            KeyError, TypeError, IndexError) as error:
        # Errors may include source paths or diagnostics. Never forward them.
        raise SystemExit(f"GDATB demo failed: {type(error).__name__}") from None
