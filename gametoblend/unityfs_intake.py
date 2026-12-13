"""Conservative UnityFS header admission, not bundle decoding."""
import os
import struct
from pathlib import Path

from .common import Hold

REJECTED = "unityfs_header_rejected"
UNVERIFIED = "unityfs_intake_unverified"
_SIGNATURE = b"UnityFS\0"
_VERSION_STRING_LIMIT = 32767  # Match the pinned UnityPy reader's string bound.
_HEADER = struct.Struct(">qIII")
_BLOCKS_INFO_AT_END = 0x80
_VERSION_LABEL_LIMIT = 120
_FIRST_UNITYFS_VERSION = 6
_COMPRESSION_MASK = 0x3F
_NONE, _LZMA, _LZ4, _LZ4HC = range(4)  # The compression types the pinned adapter decodes.
# Expanded metadata holds a 16-byte hash plus block and directory counts.
_MIN_EXPANDED_METADATA = 24
# An LZ4 block sequence cannot emit more than 255 bytes per input byte.
_LZ4_MAX_EXPANSION = 255
# Resource budget for the one up-front metadata allocation. Each directory node needs at
# least 21 bytes, so this still admits millions of members; the real Source needs 153.
EXPANDED_METADATA_LIMIT = 64 * 1024 * 1024


def _version_label(fields, start, field):
    end = fields.find(b"\0", start, start + _VERSION_STRING_LIMIT)
    if end == -1:
        raise Hold(f"UnityFS truncated or unterminated {field} version header")
    label = fields[start:end].decode("utf-8", errors="replace")
    if len(label) > _VERSION_LABEL_LIMIT:
        label = label[:_VERSION_LABEL_LIMIT - 3] + "..."
    return label, end + 1


def probe(path: Path) -> dict[str, int | str | bool] | None:
    """Return header-only evidence; None leaves other formats to the adapter.

    Hold means the recognized bundle cannot fit its header or declared bytes, or
    declares metadata the adapter cannot decode within its resource budget.
    A receipt is not proof of valid compression, decoded contents or runtime
    behavior. This check does not interpret or decompress any blocks.
    """
    with path.open("rb") as stream:
        if stream.read(len(_SIGNATURE)) != _SIGNATURE:
            return None
        file_size = os.fstat(stream.fileno()).st_size
        fixed_version = stream.read(4)
        if len(fixed_version) < 4:
            raise Hold("UnityFS truncated format header")
        format_version = int.from_bytes(fixed_version, "big")
        if format_version < _FIRST_UNITYFS_VERSION:
            raise Hold(f"UnityFS format version {format_version} predates the UnityFS header layout")
        # Read at most two capped strings plus the fixed-size fields.
        fields = stream.read(2 * _VERSION_STRING_LIMIT + _HEADER.size)
    player, pos = _version_label(fields, 0, "player")
    engine, pos = _version_label(fields, pos, "engine")
    if len(fields) - pos < _HEADER.size:
        raise Hold("UnityFS truncated size and metadata header")
    declared_size, compressed, expanded, flags = _HEADER.unpack_from(fields, pos)
    if declared_size > file_size:
        raise Hold(f"UnityFS declared size {declared_size} exceeds {file_size} available bytes")
    # Version >=7 always aligns in the current adapter, including v9.
    # Some v6 releases also align; use the weaker unconditional boundary.
    first_possible_metadata = len(_SIGNATURE) + 4 + pos + _HEADER.size
    if format_version >= 7:
        first_possible_metadata = (first_possible_metadata + 15) & ~15
    if not compressed or compressed > file_size - first_possible_metadata:
        raise Hold("UnityFS compressed metadata range overlaps the header or exceeds the file")
    if declared_size < first_possible_metadata + compressed:
        raise Hold(f"UnityFS declared size {declared_size} cannot hold its header and "
                   f"{compressed} metadata bytes")
    compression = flags & _COMPRESSION_MASK
    if compression not in (_NONE, _LZMA, _LZ4, _LZ4HC):
        raise Hold(f"UnityFS metadata compression type {compression} is not supported")
    if not _MIN_EXPANDED_METADATA <= expanded <= EXPANDED_METADATA_LIMIT:
        raise Hold(f"UnityFS expanded metadata size {expanded} is outside "
                   f"{_MIN_EXPANDED_METADATA}–{EXPANDED_METADATA_LIMIT} bytes")
    if compression == _NONE and expanded != compressed:
        raise Hold(f"Uncompressed UnityFS metadata declares {expanded} expanded bytes for {compressed} stored bytes")
    if compression in (_LZ4, _LZ4HC) and expanded > _LZ4_MAX_EXPANSION * compressed:
        raise Hold(f"LZ4 UnityFS metadata cannot expand {compressed} bytes to {expanded} bytes")
    return {
        "format_version": format_version,
        "player_version": player,
        "engine_version": engine,
        "file_size": file_size,
        "declared_size": declared_size,
        "compressed_metadata_bytes": compressed,
        "declared_expanded_metadata_bytes": expanded,
        "flags": flags,
        "metadata_at_end": bool(flags & _BLOCKS_INFO_AT_END),
    }
