import json

import pytest

from gametoblend.cli import main
from gametoblend.learning import Experience

ASSET = "a" * 24
SHA = "1" * 64


def seed(store, run, status, sha=SHA):
    store.record(run, {"engine": "unity", "profile": {}, "entries": [
        {"id": ASSET, "status": status, "variant": "native", "sha256": sha},
    ]}, store.path.parent, [])


def test_creator_decisions_are_not_publication_or_recipe_votes(tmp_path):
    store = Experience(tmp_path / "history.sqlite")
    seed(store, "verified-preview", "PREVIEW")
    methods_before = store.compatible("feature", "test", "rev")
    assert store.inspect()["creator_reviews"] == []
    for action in ("accept", "reject", "accept"):
        result = store.record_creator_review("verified-preview", ASSET, SHA, action)
        assert result["decision"] == action
        assert result["publication"] == "PREVIEW"
    report = Experience(store.path).inspect()
    assert [r["decision"] for r in report["creator_reviews"]] == ["accept", "reject", "accept"]
    assert report["publication_outcomes"] == {"PREVIEW": 1}
    assert report["outcomes"] == [] and store.compatible("feature", "test", "rev") == methods_before


@pytest.mark.parametrize(("run", "status", "saved", "requested"), [
    ("held", "HOLD", SHA, SHA), ("legacy", "PREVIEW", None, SHA),
    ("changed", "READY", SHA, "2" * 64),
])
def test_review_refuses_unpublished_legacy_or_different_artifact(tmp_path, run, status, saved, requested):
    store = Experience(tmp_path / "history.sqlite")
    seed(store, run, status, saved)
    with pytest.raises(ValueError, match="recorded verified Blender publication"):
        store.record_creator_review(run, ASSET, requested, "accept")
    assert store.inspect()["creator_reviews"] == []


def test_cli_checks_explicit_run_asset_hash_and_decision(tmp_path, capsys):
    store = Experience(tmp_path / "history.sqlite")
    seed(store, "ready-output", "READY")
    assert main(["creator-review", "ready-output", ASSET, SHA, "accept", "--db", str(store.path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["artifact_sha256"] == SHA and result["publication"] == "READY"
    with pytest.raises(ValueError, match="decision"):
        store.record_creator_review("ready-output", ASSET, SHA, "execute arbitrary text")
    with pytest.raises(ValueError, match="SHA-256"):
        store.record_creator_review("ready-output", ASSET, "wrong", "accept")


def test_unregistered_proposal_is_never_ranked(tmp_path):
    store = Experience(tmp_path / "history.sqlite")
    fake = "ai-generated-recipe"
    store.qualify("toolchain", "revision", {fake: {"claimed": True}})
    store.record("proposal", {"engine": "unity", "profile": {}}, tmp_path,
                 [("proposal", ASSET, "fingerprint", fake, "PASS", "untrusted proposal")])
    assert fake not in store.compatible("fingerprint", "toolchain", "revision")
