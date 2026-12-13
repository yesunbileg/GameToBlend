"""A cached publication is reused only when its manifest has the published schema."""
import pytest

from gametoblend.cache import reusable_publication
from gametoblend.common import dump, file_hash
from gametoblend.pipeline import required_checks

RUN = "20261213T000000Z-0123abcd"


def entries():
    ready = {"id": "a" * 24, "name": "Ready", "category": "Objects", "status": "READY", "recipe": "native",
             "features": {}, "file": "Objects/ready.blend", "preview": "previews/ready.png"}
    ready["qa"] = sorted(required_checks(ready, ready))
    return [
        ready,
        {"id": "b" * 24, "name": "Texture", "category": "Textures", "status": "FILE", "file": "Textures/t.png"},
        {"id": "c" * 24, "name": "Held", "category": "Objects", "status": "HOLD", "reasons": ["Source gap"],
         "report": "HOLD/held.json"},
        {"id": "d" * 24, "name": "Clip", "category": "Animations", "status": "INDEXED"},
    ]


def publish(tmp_path, change=None):
    game = tmp_path / "game"
    run = game / RUN
    blobs = {"Objects/ready.blend": b"blend", "previews/ready.png": b"png", "Textures/t.png": b"texture"}
    for relative, data in blobs.items():
        (run / relative).parent.mkdir(parents=True, exist_ok=True)
        (run / relative).write_bytes(data)
    (run / "HOLD").mkdir()
    rows = entries()
    for row in rows:
        if "file" in row:
            row["sha256"] = file_hash(run / row["file"])
        if "preview" in row:
            row["preview_sha256"] = file_hash(run / row["preview"])
    summary = {"READY": 1, "FILE": 1, "PREVIEW": 0, "HOLD": 1, "INDEXED": 1}
    report = {"format": 1, "run_id": RUN, "entries": rows, "summary": summary}
    if change:
        change(report)
    for row in report["entries"]:
        if isinstance(row, dict) and row.get("status") == "HOLD" and isinstance(row.get("report"), str):
            dump(run / row["report"], row)
    catalog = run / "blender_assets.cats.txt"
    catalog.write_text("VERSION 1\n", encoding="utf-8")
    dump(run / "asset_index.json", report)
    receipt = {"manifest": f"{RUN}/asset_index.json", "sha256": file_hash(run / "asset_index.json"),
               "catalog_sha256": file_hash(catalog)}
    return game, receipt


def test_complete_publication_is_reused(tmp_path):
    game, receipt = publish(tmp_path)
    path, report = reusable_publication(game, receipt, required_checks)
    assert path == game / RUN and report["summary"]["READY"] == 1


def without(field, status="READY"):
    def change(report):
        row = next(row for row in report["entries"] if row["status"] == status)
        del row[field]
    return change


def first(update):
    return lambda report: report["entries"][0].update(update)


@pytest.mark.parametrize("change", [
    without("file"), without("sha256"), without("preview"), without("preview_sha256"),
    without("qa"), without("recipe"), without("file", "FILE"), without("sha256", "FILE"),
    without("report", "HOLD"), without("reasons", "HOLD"),
    first({"qa": ["asset_catalog"]}),
    first({"qa": []}),
    first({"sha256": "A" * 64}),
    first({"status": "BUILD"}),
    first({"id": "b" * 24}),
    first({"report": "HOLD/held.json"}),
    lambda report: report.update(format=2),
    lambda report: report.update(run_id="20261213T000000Z-ffffffff"),
    lambda report: report["summary"].update(READY=2),
    lambda report: report["summary"].pop("INDEXED"),
    lambda report: report.update(entries=report["entries"][1:], summary={
        "READY": 0, "FILE": 1, "PREVIEW": 0, "HOLD": 1, "INDEXED": 1}),
    lambda report: report["entries"].append("not an entry"),
], ids=lambda change: getattr(change, "__name__", "change"))
def test_malformed_publication_is_not_reused(tmp_path, change):
    game, receipt = publish(tmp_path, change)
    assert reusable_publication(game, receipt, required_checks) is None


@pytest.mark.parametrize("receipt_change", [
    lambda receipt: receipt.update(sha256="0" * 64),
    lambda receipt: receipt.update(catalog_sha256="not a digest"),
    lambda receipt: receipt.update(manifest=f"/{RUN}/asset_index.json"),
    lambda receipt: receipt.update(manifest=f"other/{RUN}/asset_index.json"),
    lambda receipt: receipt.pop("manifest"),
])
def test_malformed_receipt_is_not_reused(tmp_path, receipt_change):
    game, receipt = publish(tmp_path)
    receipt_change(receipt)
    assert reusable_publication(game, receipt, required_checks) is None
    assert reusable_publication(game, ["not", "a", "receipt"], required_checks) is None


def test_changed_hold_report_is_not_reused(tmp_path):
    game, receipt = publish(tmp_path)
    dump(game / RUN / "HOLD" / "held.json", {"status": "HOLD", "reasons": ["edited"]})
    assert reusable_publication(game, receipt, required_checks) is None
