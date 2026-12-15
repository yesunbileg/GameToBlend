from __future__ import annotations

import hashlib
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterable

DEFAULT_MAX_BYTES: int = 16 * 1024 * 1024
_CHUNK_SIZE: int = 64 * 1024


class CdnClientError(Exception):
    """Base error for CDN client validation and fetch failures."""


class InvalidUrlError(CdnClientError, ValueError):
    """Raised when a URL fails strict allowlist or structure validation."""


class FetchError(CdnClientError):
    """Raised when fetching or verifying a CDN resource fails."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise FetchError(f"Redirects are not allowed (status {code})")


def _normalize_allowed_hosts(allowed_hosts: Iterable[str]) -> set[str]:
    normalized: set[str] = set()
    for host in allowed_hosts:
        if not isinstance(host, str):
            continue
        cleaned = host.strip().lower().rstrip(".")
        if cleaned:
            normalized.add(cleaned)
    return normalized


def validate_url(url: str, allowed_hosts: Iterable[str]) -> str:
    """Validate strict HTTPS URL against allowed_hosts, rejecting auth/userinfo or custom ports."""
    if not isinstance(url, str) or not url:
        raise InvalidUrlError("URL must be a non-empty string")

    if any(ch.isspace() for ch in url):
        raise InvalidUrlError("URL must not contain whitespace")

    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise InvalidUrlError("Only https scheme is allowed")

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise InvalidUrlError("Userinfo or authentication credentials in URL are not allowed")

    try:
        port = parsed.port
    except ValueError as exc:
        raise InvalidUrlError("Invalid port in URL") from exc

    if port is not None and port != 443:
        raise InvalidUrlError(f"Nonstandard port is not allowed: {port}")

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise InvalidUrlError("URL must include a valid hostname")

    hosts = _normalize_allowed_hosts(allowed_hosts)
    if host not in hosts:
        raise InvalidUrlError(f"Host is not in allowed_hosts: {host}")

    netloc = f"[{host}]" if ":" in host else host
    return urllib.parse.urlunsplit(
        ("https", netloc, parsed.path, parsed.query, parsed.fragment)
    )


def _normalize_sha256(expected_sha256: str) -> str:
    if not isinstance(expected_sha256, str):
        raise FetchError("expected_sha256 must be a string")
    digest = expected_sha256.strip().lower()
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise FetchError("expected_sha256 must be a 64-character hex digest")
    return digest


def fetch(
    url: str,
    destination: str | os.PathLike[str],
    allowed_hosts: Iterable[str],
    expected_sha256: str,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> Path:
    """Bounded verified GET fetch with no redirects and atomic no-clobber write."""
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise FetchError("max_bytes must be a positive integer")

    verified_url = validate_url(url, allowed_hosts)
    expected_digest = _normalize_sha256(expected_sha256)
    dest_path = Path(destination)

    if dest_path.exists() or dest_path.is_symlink():
        raise FetchError(f"Destination already exists: {dest_path}")

    parent_dir = dest_path.parent
    if not parent_dir.exists() or not parent_dir.is_dir():
        raise FetchError(f"Destination parent directory does not exist: {parent_dir}")

    opener = urllib.request.build_opener(_NoRedirectHandler())
    request = urllib.request.Request(
        verified_url,
        headers={
            "Accept": "*/*",
            "User-Agent": "game-direct-api-cdn-client/1.0",
        },
        method="GET",
    )

    hasher = hashlib.sha256()
    total_bytes = 0
    tmp_path: Path | None = None

    try:
        with opener.open(request, timeout=30) as response:
            status = getattr(response, "status", None) or response.getcode()
            if status != 200:
                raise FetchError(f"Unexpected HTTP status: {status}")

            fd, raw_tmp = tempfile.mkstemp(prefix=".tmp_cdn_", dir=str(parent_dir))
            tmp_path = Path(raw_tmp)
            try:
                with os.fdopen(fd, "wb") as tmp_file:
                    while True:
                        chunk = response.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > max_bytes:
                            raise FetchError(f"Response exceeded max_bytes limit ({max_bytes})")
                        hasher.update(chunk)
                        tmp_file.write(chunk)
                    tmp_file.flush()
                    os.fsync(tmp_file.fileno())
            except Exception:
                if tmp_path.exists() or tmp_path.is_symlink():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
                raise

        actual_digest = hasher.hexdigest()
        if actual_digest != expected_digest:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise FetchError(
                f"SHA-256 mismatch: expected {expected_digest}, got {actual_digest}"
            )

        try:
            os.link(tmp_path, dest_path)
        except FileExistsError as exc:
            raise FetchError(f"Destination already exists: {dest_path}") from exc
        finally:
            if tmp_path.exists() or tmp_path.is_symlink():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

        return dest_path
    except CdnClientError:
        raise
    except urllib.error.HTTPError as exc:
        raise FetchError(f"HTTP error during fetch: {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise FetchError("Network error during fetch") from exc
    except OSError as exc:
        raise FetchError(f"Filesystem error during fetch: {exc.strerror or exc}") from exc
