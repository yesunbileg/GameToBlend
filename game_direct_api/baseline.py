"""Verify baseline file identities and required executables."""
import hashlib
import shutil
from pathlib import Path

def validate_baseline(root, manifest):
    root = Path(root).resolve(strict=True)
    errors = []
    for row in manifest["files"]:
        rel = Path(row["path"])
        target = root / rel
        if rel.is_absolute() or ".." in rel.parts or not target.resolve().is_relative_to(root) or any(p.is_symlink() for p in [target, *target.parents] if p != root and p.is_relative_to(root)):
            errors.append({"kind":"unsafe_path","path":str(rel)})
            continue
        try:
            with target.open("rb") as f:
                digest = hashlib.file_digest(f,"sha256").hexdigest()
            if digest != row["sha256"] or target.stat().st_size != row["size"]:
                errors.append({"kind":"digest_mismatch","path":str(rel)})
        except OSError as exc:
            errors.append({"kind":"missing_or_unreadable","path":str(rel),"error":str(exc)})
    for name in manifest["required_tools"]:
        if shutil.which(name) is None:
            errors.append({"kind":"missing_tool","tool":name})
    return errors
