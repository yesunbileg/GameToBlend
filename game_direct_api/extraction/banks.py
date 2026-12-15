"""Inspect Wwise soundbank (.bnk) containers for BKHD, DIDX, and DATA chunks."""

from __future__ import annotations

import struct
from typing import Any

_CHUNK_HEADER_SIZE = 8
_DIDX_ENTRY_SIZE = 12


def _iter_chunks(data: bytes) -> tuple[dict[bytes, tuple[int, int]] | None, str | None]:
    """Parse sequential 4-byte tag + little-endian uint32 size chunks."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        return None, "bank data must be bytes-like"
    buf = memoryview(data)
    total = len(buf)
    pos = 0
    chunks: dict[bytes, tuple[int, int]] = {}

    while pos < total:
        if pos + _CHUNK_HEADER_SIZE > total:
            return None, f"truncated chunk header at offset {pos}"
        tag = bytes(buf[pos : pos + 4])
        (size,) = struct.unpack_from("<I", buf, pos + 4)
        payload_start = pos + _CHUNK_HEADER_SIZE
        payload_end = payload_start + size
        if payload_end > total:
            return None, f"chunk {tag!r} extends past buffer end ({payload_end} > {total})"
        if tag in chunks:
            return None, f"duplicate chunk tag {tag!r} at offset {pos}"
        chunks[tag] = (payload_start, payload_end)
        pos = payload_end

    return chunks, None


def inspect_bank(data: bytes) -> dict[str, Any]:
    """Inspect a Wwise soundbank byte buffer and return structural summary."""
    chunks, err = _iter_chunks(data)
    if err is not None or chunks is None:
        return {
            "status": "invalid",
            "error": err or "invalid chunk stream",
            "media": [],
        }

    if bytes(memoryview(data)[:4]) != b"BKHD" or b"BKHD" not in chunks:
        return {
            "status": "invalid",
            "error": "missing required BKHD chunk",
            "media": [],
        }

    bkhd_start, bkhd_end = chunks[b"BKHD"]
    if (bkhd_end - bkhd_start) < 4:
        return {
            "status": "invalid",
            "error": "BKHD chunk is too short to contain bank header version",
            "media": [],
        }

    (bank_version,) = struct.unpack_from("<I", memoryview(data), bkhd_start)

    has_didx = b"DIDX" in chunks
    has_data = b"DATA" in chunks
    if has_didx != has_data:
        return {
            "status": "invalid",
            "error": "DIDX and DATA chunks must both be present when indexing media",
            "media": [],
        }

    if not has_didx and not has_data:
        return {
            "status": "no_media",
            "bank_version": bank_version,
            "media": [],
        }

    didx_start, didx_end = chunks[b"DIDX"]
    didx_len = didx_end - didx_start
    if didx_len % _DIDX_ENTRY_SIZE != 0:
        return {
            "status": "invalid",
            "error": f"DIDX chunk length {didx_len} is not a multiple of {_DIDX_ENTRY_SIZE}",
            "media": [],
        }

    data_start, data_end = chunks[b"DATA"]
    data_len = data_end - data_start
    buf = memoryview(data)
    seen_ids: set[int] = set()
    media: list[dict[str, int]] = []

    for offset_in_didx in range(didx_start, didx_end, _DIDX_ENTRY_SIZE):
        media_id, rel_offset, length = struct.unpack_from("<III", buf, offset_in_didx)
        if media_id in seen_ids:
            return {
                "status": "invalid",
                "error": f"duplicate media id {media_id} in DIDX",
                "media": [],
            }
        if length <= 0:
            return {
                "status": "invalid",
                "error": f"invalid media length {length} for id {media_id}",
                "media": [],
            }
        if rel_offset + length > data_len:
            return {
                "status": "invalid",
                "error": (
                    f"media id {media_id} range [{rel_offset}, {rel_offset + length}) "
                    f"exceeds DATA chunk size {data_len}"
                ),
                "media": [],
            }
        seen_ids.add(media_id)
        media.append({
            "id": media_id,
            "offset": data_start + rel_offset,
            "length": length,
        })

    if not media:
        return {
            "status": "no_media",
            "bank_version": bank_version,
            "media": [],
        }

    return {
        "status": "embedded_media",
        "bank_version": bank_version,
        "media": media,
    }


__all__ = ["inspect_bank"]
