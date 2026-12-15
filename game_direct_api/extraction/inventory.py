"""Read-only Unity object inventory with exact source identities."""
import collections
import json
from pathlib import Path


def inventory(source, output, pattern="*", types=()):
    import UnityPy
    source = Path(source).resolve(strict=True)
    output = Path(output).resolve()
    if not source.is_dir() or output.is_relative_to(source):
        raise ValueError("output must be outside the source directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    counts = collections.Counter()
    errors = []
    containers = records = 0
    wanted = set(types)
    with output.open("x", encoding="utf-8") as out:
        for path in sorted(source.rglob(pattern)):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                with path.open("rb") as f:
                    magic = f.read(8)
                if not magic.startswith(b"UnityFS") and path.suffix != ".assets":
                    continue
                env = UnityPy.load(path.read_bytes())
                containers += 1
                for obj in env.objects:
                    kind = obj.type.name
                    counts[kind] += 1
                    if wanted and kind not in wanted:
                        continue
                    row = {"source":path.relative_to(source).as_posix(),
                           "container":str(obj.assets_file.name),
                           "path_id":obj.path_id,"type":kind}
                    out.write(json.dumps(row,ensure_ascii=True)+"\n")
                    records += 1
            except Exception as exc:
                errors.append({"source":path.relative_to(source).as_posix(),"error":str(exc)})
    return {"containers":containers,"counts":dict(counts),"records":records,
            "pattern":pattern,"errors":errors,"output":str(output)}
