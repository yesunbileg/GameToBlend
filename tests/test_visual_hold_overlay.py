import hashlib
import json

import pytest

from gametoblend.visual_hold_overlay import apply_reviews


def encode(obj):
    return json.dumps(obj, sort_keys=True).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


S, C, L = "1" * 64, "2" * 64, "3" * 64
A, B = "a" * 24, "b" * 24
GROUP = "INDEX_MATCH_NEEDS_NATIVE_QA"
REASON = "Unbound runtime cubemap"


def review(root, *, reason=REASON):
    return dict(
        original_id=root,
        hold_group=GROUP,
        disposition="WAIT_FOR_NEW_EVIDENCE",
        hold_reason_sha256=sha(reason.encode()),
    )


def review_db(*rows):
    return encode(
        dict(
            schema_version=1,
            source_index_sha256=S,
            scene_index_sha256=C,
            reviews=list(rows),
        )
    )


def queue(*, reason=REASON, status="HOLD"):
    return encode(
        dict(
            schema_version=1,
            source_index_sha256=S,
            scene_index_sha256=C,
            ledger_sha256=L,
            reviewed_holds_sha256=sha(review_db(review(B))),
            review_counts={"UNREVIEWED": 1, "WAIT_FOR_NEW_EVIDENCE": 1},
            rows=[
                dict(
                    original_id=A,
                    status=status,
                    hold_group=GROUP,
                    hold_reason=reason,
                    review_disposition="UNREVIEWED",
                    routing="DONOR_SIGNATURE_ONLY",
                    alternate_file="",
                    evidence=[1, 2],
                ),
                dict(
                    original_id=B,
                    status="HOLD",
                    hold_group=GROUP,
                    hold_reason=REASON,
                    review_disposition="WAIT_FOR_NEW_EVIDENCE",
                    routing="DONOR_SIGNATURE_ONLY",
                    alternate_file="",
                ),
            ],
        )
    )


def test_overlay_preserves_all_source_and_status_fields():
    q, r = queue(), review_db(review(A), review(B))
    out = apply_reviews(q, r, queue_pin=sha(q), review_pin=sha(r))
    assert out["ledger_sha256"] == L
    assert out["review_counts"] == {"WAIT_FOR_NEW_EVIDENCE": 2}
    assert out["reviewed_holds_sha256"] == sha(r)
    assert out["rows"][0]["evidence"] == [1, 2]
    assert out["rows"][0]["status"] == "HOLD"


def test_changed_reason_resurfaces():
    q, r = queue(reason="new evidence"), review_db(review(A), review(B))
    out = apply_reviews(q, r, queue_pin=sha(q), review_pin=sha(r))
    assert out["review_counts"] == {"REVIEW_STALE": 1, "WAIT_FOR_NEW_EVIDENCE": 1}
    assert out["rows"][0]["original_id"] == A


def test_missing_mark_resurfaces_and_impostors_fail():
    q, r = queue(), review_db(review(A))
    out = apply_reviews(q, r, queue_pin=sha(q), review_pin=sha(r))
    assert [v["original_id"] for v in out["rows"]] == [B, A]
    for q2, r2, qp in [
        (q, r, "0" * 64),
        (queue(status="READY"), r, None),
        (q, r.replace(S.encode(), L.encode()), None),
    ]:
        with pytest.raises(ValueError):
            apply_reviews(q2, r2, queue_pin=qp or sha(q2), review_pin=sha(r2))
