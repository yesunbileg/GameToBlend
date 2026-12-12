import sys
from collections import Counter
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
    files = request["files"]
    only = request.get("only")
    selected_file = request.get("selected_file")
    index_only = request.get("index_only", False)
    preview = request.get("material_preview", False)
    overrides = request.get("category_overrides")
    category_options = {"category_overrides": overrides} if overrides else {}
    if files.get("unity-native"):
        native_options = dict(category_options)
        if request.get("asset_id"):
            native_options["asset_id"] = request["asset_id"]
        if request.get("scene_exclusions"):
            native_options["scene_exclusions"] = request["scene_exclusions"]
        if request.get("static_preview"):
            native_options["static_preview"] = True
        try:
            native = extract(root, stage, files, only, selected_file,
                             index_only=index_only, material_preview=preview, **native_options)
        except Exception as exc:
            evidence["native_intake_unverified"] = True
            errors.append({"source": selected_file or "Unity native input",
                           "reason": error_text(exc)})
        else:
            entries.extend(native["entries"])
            inventory.update(native["inventory"])
            versions.extend(native["unity_versions"])
            errors.extend(native["errors"])
            for key in ("input_diagnostics", "input_evidence"):
                if records := native.get(key):
                    evidence[key] = records

    external = Path(source_files) if (source_files := request.get("source_files")) else None
    for relative in files.get("unity-package", []):
        if request.get("asset_id"):
            break
        try:
            assets, count = prepare(root, stage, relative, external=external, only=only,
                                    index_only=index_only, preview=preview, **category_options)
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
