"""Parse observed file-open syscall trace lines for audio and game asset paths."""

from __future__ import annotations

import re
from typing import Any

_SYSCALL_RE = re.compile(r"\b(?P<syscall>open|openat|openat2)\s*\(")
_RET_RE = re.compile(r"\)\s*=\s*(?P<ret>-?\d+)\b(?:\s+(?P<errno>[A-Z0-9_]+))?")
_STRACE_PATH_RE = re.compile(r'"(?P<path>(?:\\.|[^"\\])+)"')
_KEY_PATH_RE = re.compile(r"\b(?:pathname|filename|path)\s*=\s*\"(?P<path>(?:\\.|[^\"\\])+)\"")

_ASSET_EXTENSIONS: frozenset[str] = frozenset(
    {
        # Audio & Wwise
        ".wem",
        ".bnk",
        ".pck",
        ".wav",
        ".ogg",
        ".mp3",
        ".flac",
        ".aiff",
        ".aif",
        ".m4a",
        ".aac",
        ".opus",
        ".sng",
        ".fsb",
        ".bank",
        # Unity / game assets & bundles
        ".assets",
        ".ress",
        ".resource",
        ".unity3d",
        ".bundle",
        ".ab",
        ".assetbundle",
        ".pak",
        ".uasset",
        ".ubulk",
        ".upexp",
        # 3D / textures / data assets
        ".fbx",
        ".obj",
        ".glb",
        ".gltf",
        ".blend",
        ".png",
        ".jpg",
        ".jpeg",
        ".tga",
        ".dds",
        ".ktx",
        ".ktx2",
        ".astc",
        ".exr",
        ".hdr",
        ".mat",
        ".prefab",
        ".anim",
        ".controller",
        ".shader",
    }
)

_BLOCKED_PREFIXES: tuple[str, ...] = (
    "/proc/",
    "/sys/",
    "/dev/",
    "/etc/",
    "/run/",
    "/var/lib/",
    "/var/log/",
    "/usr/lib/",
    "/usr/share/",
    "/lib/",
    "/lib64/",
)


def _unescape_c_string(raw: str) -> str:
    try:
        return raw if "\\" not in raw else bytes(raw, "utf-8").decode("unicode_escape")
    except UnicodeDecodeError:
        return raw


def _extract_path(line: str) -> str | None:
    key_match = _KEY_PATH_RE.search(line)
    if key_match is not None:
        return _unescape_c_string(key_match.group("path"))

    for match in _STRACE_PATH_RE.finditer(line):
        candidate = _unescape_c_string(match.group("path"))
        if candidate:
            return candidate
    return None


def _is_asset_path(path: str) -> bool:
    clean = path.split("?", 1)[0].split("#", 1)[0].rstrip("/")
    if not clean:
        return False
    lower = clean.lower()
    if any(lower.startswith(prefix) for prefix in _BLOCKED_PREFIXES):
        return False
    return any(lower.endswith(ext) for ext in _ASSET_EXTENSIONS) or any(part in lower.split("/") for part in ("streamingassets", "assetbundles", "bundles", "soundbanks", "generatedsoundbanks", "decodedbanks"))


def parse_trace(log: str) -> list[dict[str, Any]]:
    """Parse trace text and return records for open/openat/openat2 asset accesses."""
    if not isinstance(log, str):
        raise TypeError("log must be a str")

    records: list[dict[str, Any]] = []
    for raw_line in log.splitlines():
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            continue

        call_match = _SYSCALL_RE.search(line)
        if call_match is None:
            continue

        ret_match = _RET_RE.search(line)
        if ret_match is None:
            continue

        path = _extract_path(line)
        if not path or not _is_asset_path(path):
            continue

        ret_val = int(ret_match.group("ret"))
        opened = ret_val >= 0

        records.append(
            {
                "syscall": call_match.group("syscall"),
                "path": path,
                "opened": opened,
                "ret": ret_val,
                "errno": None if opened else ret_match.group("errno"),
                "line": line,
            }
        )

    return records
