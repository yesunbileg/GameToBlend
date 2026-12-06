from gametoblend.common import read
from gametoblend.pipeline import install_outputs


def test_distinct_hold_entries_with_shared_id_prefix_keep_their_own_reports(tmp_path):
    library = tmp_path / "library"
    (library / "HOLD").mkdir(parents=True)
    staging = tmp_path / "stage"
    staging.mkdir()
    entries = [
        {"id": "123456789abc" + suffix * 12, "name": "灯" * 80, "category": "Objects",
         "status": "HOLD", "reasons": [reason]}
        for suffix, reason in (("0", "missing mesh"), ("1", "missing source material"))
    ]

    install_outputs(entries, library, staging)

    assert len({entry["report"] for entry in entries}) == len(entries)
    for entry in entries:
        report = library / entry["report"]
        assert report.suffix == ".json"
        assert len(report.name.encode("utf-8")) <= 255
        assert read(report) == entry
