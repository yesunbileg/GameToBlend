"""CLI for evidence-based game asset discovery."""
import argparse
import json
from pathlib import Path
from .runtime.observer import parse_trace
from .runtime.capture import capture
from .cdn.client import fetch, CdnClientError
from .extraction.banks import inspect_bank
from .extraction.unity import extract_unity_audio
from .extraction.inventory import inventory
from .verification.manifest import verify_files


def main(argv=None):
    parser = argparse.ArgumentParser(prog="game-direct-api")
    commands = parser.add_subparsers(dest="command", required=True)
    trace = commands.add_parser("trace")
    trace.add_argument("log", type=Path)
    observed = commands.add_parser("capture")
    observed.add_argument("--log", type=Path, required=True)
    observed.add_argument("--timeout", type=int, default=30)
    observed.add_argument("target", nargs=argparse.REMAINDER)
    inv = commands.add_parser("inventory")
    inv.add_argument("source", type=Path)
    inv.add_argument("output", type=Path)
    inv.add_argument("--pattern", default="*")
    inv.add_argument("--type", action="append", default=[])
    bank = commands.add_parser("bank")
    bank.add_argument("file", type=Path)
    unity = commands.add_parser("unity-audio")
    unity.add_argument("source", type=Path)
    unity.add_argument("output", type=Path)
    unity.add_argument("--pattern", default="*")
    verify = commands.add_parser("verify")
    verify.add_argument("manifest", type=Path)
    verify.add_argument("--root", type=Path)
    download = commands.add_parser("fetch")
    download.add_argument("url")
    download.add_argument("output", type=Path)
    download.add_argument("--host", action="append", required=True)
    download.add_argument("--sha256", required=True)
    download.add_argument("--max-bytes", type=int, default=16*1024*1024)
    args = parser.parse_args(argv)
    try:
        status = 0
        if args.command == "trace":
            result = parse_trace(args.log.read_text(errors="replace"))
        elif args.command == "capture":
            target = args.target[1:] if args.target[:1] == ["--"] else args.target
            result = capture(target,args.log,timeout=args.timeout)
            status = 2 if result["status"] != "exited" or result["exit_code"] != 0 else 0
        elif args.command == "inventory":
            result = inventory(args.source,args.output,args.pattern,args.type)
            status = 2 if result["errors"] else 0
        elif args.command == "bank":
            result = inspect_bank(args.file.read_bytes())
            status = int(result["status"] == "invalid")
        elif args.command == "unity-audio":
            report = extract_unity_audio(args.source, args.output, args.pattern)
            result = {"containers":report["containers"],"objects":report["objects"],
                      "banks":len(report["banks"]),"media":len(report["media"]),
                      "errors":report["errors"],"manifest":str(args.output/"manifest.json")}
            status = 2 if report["errors"] else 0
        elif args.command == "verify":
            data = json.loads(args.manifest.read_text())
            rows = data if isinstance(data,list) else data["banks"] + data["media"]
            checked = verify_files(args.root or args.manifest.parent, rows)
            failed = [row for row in checked if not row["ok"]]
            result = {"checked":len(checked),"failed":failed}
            status = 2 if failed else 0
        else:
            dest = fetch(args.url,args.output,args.host,args.sha256,args.max_bytes)
            result = {"file":str(dest),"sha256":args.sha256}
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return status
    except (OSError, ValueError, RuntimeError, ImportError, CdnClientError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
