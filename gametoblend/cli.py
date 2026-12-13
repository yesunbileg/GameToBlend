import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from .analyzer import analyze
from .indexing import source_index
from .isolation import PROJECT, TOOL_DIR, check_isolation
from .learning import Experience
from .pipeline import run, toolchain

if (PROJECT / "pyproject.toml").is_file() and (PROJECT / "bin" / "setup").is_file():
    DEFAULT_OUTPUT = PROJECT / "output"
    DEFAULT_DB = PROJECT / "learning" / "experience.db"
else:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share").expanduser()
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state").expanduser()
    DEFAULT_OUTPUT = data / "gametoblend" / "output"
    DEFAULT_DB = state / "gametoblend" / "experience.db"


def _source_files(parser):
    parser.add_argument("--source-files", type=Path, help="Companion SourceFiles for a .unitypackage")


def _filter(parser):
    parser.add_argument("--only", help="Filter by asset name or Unity container path")
    parser.add_argument("--static-preview", action="store_true",
                        help="Enable native material previews and add separate static drafts for eligible HOLD roots")


def _timeout(parser, default):
    parser.add_argument("--timeout", type=int, default=default, help="Maximum seconds per background worker")


def parser():
    cli = argparse.ArgumentParser(prog="gametoblend", description="Convert authorized Unity assets into a local Blender library")
    cmd = cli.add_subparsers(dest="command", required=True)

    probe = cmd.add_parser("analyze", help="Identify the engine and candidate files")
    probe.add_argument("source", type=Path)

    index = cmd.add_parser("index", help="Index source dependencies and select diagnostic tools")
    index.add_argument("source", type=Path)
    _source_files(index)
    index.add_argument("--category-overrides", type=Path, help="JSON mapping exact asset IDs to 3D categories")
    index.add_argument("--material-preview", action="store_true", help="Include approximate material evidence")
    _filter(index)
    index.add_argument("--owners", help="Find native renderer owners of a texture or material name or source ID")
    index.add_argument("--cache-db", type=Path, help="Reuse source discovery in a local experience database")
    _timeout(index, 900)
    convert = cmd.add_parser("run", help="Build and verify a Blender asset library")
    convert.add_argument("source", type=Path)
    convert.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    convert.add_argument("--db", type=Path, default=DEFAULT_DB)
    convert.add_argument("--permission-note", required=True, help="Short note documenting permission to use the input")
    convert.add_argument("--name", help="Library name")
    _filter(convert)
    convert.add_argument("--asset-id", action="append", help="Build a native GameObject by full ID. Repeat for a batch.")
    convert.add_argument("--rebuild", action="store_true", help="Read all inputs and build fresh artifacts")
    _source_files(convert)
    convert.add_argument("--category-overrides", type=Path, help="JSON mapping exact asset IDs to 3D categories")
    convert.add_argument("--recovery", action="store_true", help="Also export AssetStudio FBX candidates into HOLD")
    convert.add_argument("--material-preview", action="store_true", help="Build editable previews for approximate materials")
    _timeout(convert, 900)

    history = cmd.add_parser("history", help="Inspect stored passes, failures and qualified recipes")
    history.add_argument("--db", type=Path, default=DEFAULT_DB)

    review = cmd.add_parser("creator-review", help="Record feedback on exact published Blender bytes; never promote a draft")
    review.add_argument("run_id", help="run_id in asset_index.json")
    review.add_argument("asset_id", help="id of the reviewed entry")
    review.add_argument("artifact_sha256", help="sha256 of the reviewed Blender file")
    review.add_argument("decision", choices=("accept", "reject"))
    review.add_argument("--db", type=Path, default=DEFAULT_DB)

    cmd.add_parser("tools", help="Show the installed Unity and Blender tools")
    cmd.add_parser("gui", help="Open the desktop folder picker")
    return cli


def print_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def show_tools():
    binaries = {
        "AssetStudioMod": TOOL_DIR / "assetstudio",
        "AssetRipper": TOOL_DIR / "assetripper",
        "bubblewrap": shutil.which("bwrap"),
    }
    print(toolchain(), flush=True)
    for name, path in binaries.items():
        print(f"{name}  {path if path and Path(path).exists() else 'unavailable'}")
    with tempfile.TemporaryDirectory(prefix="gametoblend-tools-") as directory:
        check_isolation(Path(directory))
    print("Asset worker isolation ready")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if getattr(args, "timeout", 1) < 1:
            raise ValueError("--timeout must be at least one second")
        override_path = getattr(args, "category_overrides", None)
        options = {"category_overrides": override_path} if override_path is not None else {}
        if getattr(args, "static_preview", False):
            options["static_preview"] = True
        if args.command == "analyze":
            print_json(analyze(args.source)[2])
        elif args.command == "index":
            if args.owners is not None:
                options["owners"] = args.owners
            if args.cache_db:
                options["cache_db"] = args.cache_db
            report = source_index(args.source, args.only, args.timeout, source_files=args.source_files,
                                  material_preview=args.material_preview, **options)
            print_json(report)
            summary = report.get("summary", {})
            if report.get("errors") and not any(summary.get(key) for key in ("SOURCE_PASS", "INDEXED")):
                return 2
        elif args.command == "run":
            if args.asset_id is not None:
                options["asset_id"] = args.asset_id
            if args.rebuild:
                options["rebuild"] = True
            path, index = run(
                args.source, args.output, args.db, args.permission_note, name=args.name,
                only=args.only, recovery=args.recovery, timeout=args.timeout, material_preview=args.material_preview,
                source_files=args.source_files, progress=lambda msg: print(msg, flush=True), **options,
            )
            print(path)
            return 0 if any(index["summary"].get(status, 0) for status in ("READY", "FILE", "PREVIEW")) else 2
        elif args.command == "history":
            try:
                report = Experience(args.db).inspect()
            except (OSError, sqlite3.Error) as exc:
                raise RuntimeError(f"Cannot read experience database {args.db}. Use --db to select a readable SQLite file. {exc}") from exc
            print_json(report)
        elif args.command == "creator-review":
            try:
                print_json(Experience(args.db).record_creator_review(
                    args.run_id, args.asset_id, args.artifact_sha256, args.decision))
            except (OSError, sqlite3.Error) as exc:
                raise RuntimeError(f"Cannot update experience database {args.db}: {exc}") from exc
        elif args.command == "tools":
            show_tools()
        elif args.command == "gui":
            from .gui import launch
            launch(DEFAULT_OUTPUT, DEFAULT_DB)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"gametoblend: {exc}", file=sys.stderr)
        return 1
    return 0
