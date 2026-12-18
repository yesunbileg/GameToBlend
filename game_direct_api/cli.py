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
    creator = commands.add_parser("library", help="build a verified offline Blender Asset Library")
    creator.add_argument("--source", type=Path, required=True)
    creator.add_argument("--output", type=Path, required=True)
    creator.add_argument("--binary", type=Path)
    creator.add_argument("--blender", type=Path)
    creator.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    creator.add_argument("--resume", action="store_true")
    creator.add_argument("--complete", action="store_true",
                         help="discover source-backed assets and verify an isolated library")
    creator.add_argument("--skip-maps", action="store_true",
                         help="skip map .blend assemblies in complete mode; retain source placement indexing")
    creator.add_argument("--max-jobs", type=int)
    creator.add_argument("--scene-report", type=Path, action="append", default=[],
                         help="include a reviewed partial scene (repeatable)")
    creator.add_argument("--rig-report", type=Path, action="append", default=[],
                         help="include reviewed rig takes (repeatable)")
    creator.add_argument("--profile", choices=("all","diffuse","trainstation","expanded"), default="all")
    audit = commands.add_parser("library-check", help="verify a sealed library without game files")
    audit.add_argument("directory", type=Path)
    audit.add_argument("--blender", type=Path, help="also reopen and Append relocated copies")
    locate = commands.add_parser("library-search", help="search a sealed catalog by name, tag or ID")
    locate.add_argument("directory", type=Path)
    locate.add_argument("query")
    locate.add_argument("--limit", type=int, default=50)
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
    audio = commands.add_parser("audio-preview", help="pack two pinned source audio events into Blender")
    audio.add_argument("--source", type=Path, required=True)
    audio.add_argument("--output", type=Path, required=True)
    audio.add_argument("--decoder", type=Path, required=True, help="pinned optional vgmstream r2168 CLI")
    audio.add_argument("--binary", type=Path)
    audio.add_argument("--blender", type=Path)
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
        if args.command == "library":
            from .library import build
            result = build(args.source, args.output, binary=args.binary, blender=args.blender,
                           workers=args.workers, resume=args.resume,
                           max_jobs=args.max_jobs, profile=args.profile,
                           scene_reports=args.scene_report, rig_reports=args.rig_report,
                           complete=args.complete, skip_maps=args.skip_maps)
            status = 2 if result.get("variants", {}).get("FAILED") else 0
        elif args.command == "library-check":
            from .library import audit
            result = audit(args.directory, blender=args.blender)
        elif args.command == "library-search":
            from .library_catalog import search
            result = search(args.directory, args.query, args.limit)
        elif args.command == "trace":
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
        elif args.command == "audio-preview":
            from .audio_preview import build
            result = build(args.source, args.output, decoder=args.decoder,
                           binary=args.binary, blender=args.blender)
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
