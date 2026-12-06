import os
import struct
from pathlib import Path

from .common import Hold

UNITY_MAGIC = (b"UnityFS\0", b"UnityWeb\0", b"UnityRaw\0", b"UnityWebData1.0\0")
UNITY_NAMES = {"globalgamemanagers", "maindata", "unity default resources", "unity_builtin_extra", "data.unity3d"}
RESOURCES = {".ress", ".resource"}
UNITY_DEPENDENCIES = {"unity-native", "unity-resource", "unity-unreadable"}
ENGINE_PRIORITY = (
    ("unity-native", "unity"),
    ("unity-package", "unity-package"),
    ("unity-unreadable", "unity-unreadable"),
    *((kind, kind) for kind in ("unity-project", "godot", "unreal", "source", "archive")),
)
MAX_FILES = 100_000


def classify(path):
    size = path.stat().st_size
    with path.open("rb") as stream:
        header = stream.read(64)
    name = path.name.casefold()
    suffix = path.suffix.casefold()
    if header.startswith(UNITY_MAGIC):
        return "unity-native"
    if len(header) >= 20:
        metadata, length, version, offset = struct.unpack_from(">IIII", header)
        if 22 <= version <= 40 and len(header) >= 48:
            metadata, length, offset = struct.unpack_from(">IQQ", header, 20)
        if 9 <= version <= 40 and length == size and 0 < metadata < size and 20 <= offset <= size:
            return "unity-native"
    if suffix in RESOURCES:
        return "unity-resource"
    if name.endswith((".assets", ".bundle", ".split0")) or name in UNITY_NAMES:
        if name.endswith(".split0") or not header.startswith((b"%YAML", b"---")):
            return "unity-unreadable"
    if suffix == ".unitypackage":
        return "unity-package" if header.startswith(b"\x1f\x8b") else "archive"
    if suffix in {".apk", ".xapk"}:
        return "archive"
    if name == "projectversion.txt" and b"m_EditorVersion:" in header:
        return "unity-project"
    if name == "project.godot" or header.startswith(b"GDPC"):
        return "godot"
    if header.startswith((b"VBSP", b"\x34\x12\xaa\x55")):
        return "source"
    if suffix in {".uasset", ".utoc", ".umap", ".uproject"}:
        return "unreal"
    if name.endswith(".pak") and size >= 44:
        with path.open("rb") as stream:
            stream.seek(max(0, size - 512))
            if b"\xe1\x12\x6f\x5a" in stream.read():
                return "unreal"
    return ""


def _directory_candidates(path):
    for directory, dirs, files in os.walk(path):
        # Prune repository metadata before os.walk descends into it.
        dirs[:] = sorted(name for name in dirs if name != ".git")
        for name in sorted(files):
            yield Path(directory) / name


def _engine(found):
    if "unity-native" in found and "unity-package" in found:
        return "unity-mixed"
    return next((engine for kind, engine in ENGINE_PRIORITY if kind in found), "unknown")


def analyze(path):
    path = Path(path).resolve(strict=True)
    directory_input = path.is_dir()
    root = path if directory_input else path.parent
    if directory_input:
        candidates = _directory_candidates(path)
    elif path.is_file():
        # Read sibling serialized files only as dependencies of a selected Unity input.
        primary = classify(path)
        candidates = sorted(root.iterdir()) if primary == "unity-native" else (path,)
    else:
        raise Hold("Select a folder or a regular file.")
    found = {}
    for index, candidate in enumerate(candidates):
        if index >= MAX_FILES:
            raise Hold("Input contains too many files. Select the Unity data folder.")
        if candidate.is_symlink() or not candidate.is_file():
            continue
        kind = classify(candidate)
        if not directory_input and candidate != path and kind not in UNITY_DEPENDENCIES:
            continue
        if kind:
            found.setdefault(kind, []).append(candidate.relative_to(root).as_posix())

    for names in found.values():
        names.sort()
    return path, root, {"engine": _engine(found), "files": found, "selected_file": None if directory_input else path.name}
