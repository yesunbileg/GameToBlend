from collections import Counter
import sys
from pathlib import Path

if __name__ == "__main__":
    # This entry point also works when mounted without the Git checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gametoblend.common import dump, error_text, read
from gametoblend.unity import extract
from gametoblend.unitypackage import prepare


def extract_inputs(root, stage, request):
    entries, inventory, versions, errors = [], Counter(), [], []
    evidence = {}
    if request["files"].get("unity-native"):
        try:
            native = extract(root, stage, request["files"], request.get("only"), request.get("selected_file"),
                             index_only=request.get("index_only", False),
                             material_preview=request.get("material_preview", False))
        except Exception as exc:
            evidence["native_intake_unverified"] = True
            errors.append({"source": request.get("selected_file") or "Unity native input",
                           "reason": error_text(exc)})
        else:
            entries.extend(native["entries"])
            inventory.update(native["inventory"])
            versions.extend(native["unity_versions"])
            errors.extend(native["errors"])
            for key in ("input_diagnostics", "input_evidence"):
                if records := native.get(key):
                    evidence[key] = records

    external = Path(request["source_files"]) if request.get("source_files") else None
    for relative in request["files"].get("unity-package", []):
        try:
            assets, count = prepare(root, stage, relative, external=external, only=request.get("only"),
                                    index_only=request.get("index_only", False),
                                    preview=request.get("material_preview", False))
        except Exception as exc:
            errors.append({"source": relative, "reason": error_text(exc)})
        else:
            entries.extend(assets)
            inventory.update(count)
    return {"entries": entries, "inventory": dict(inventory), "unity_versions": versions,
            "errors": errors, **evidence}


if __name__ == "__main__":
    stage = Path(sys.argv[1])
    request = read(stage / "input.json")
    dump(stage / "extraction.json", extract_inputs(Path("/game-input"), stage, request))
