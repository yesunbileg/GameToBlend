import csv
import hashlib
import io
from zipfile import ZipFile, ZipInfo

import pytest

from gametoblend.historic_color_archive import inspect_archive

ROOT = "e" * 24
ORIGINAL = "d" * 24
OTHER = "f" * 24
MEMBER = "COLOR_PREVIEW/Objects/Pet Bowl [eeeeeeeeeeee].blend"
DATA = b"BLENDER fixture"


def digest(x):
    return hashlib.sha256(x).hexdigest()


def fixture(
    path,
    *,
    member=MEMBER,
    content=DATA,
    duplicate_root=False,
    wrong_checksum=False,
    symlink=False,
):
    b = io.StringIO(newline="")
    w = csv.writer(b)
    w.writerow(("Original geometry ID", "Source prefab ID", "Linked Blender file"))
    w.writerow((ORIGINAL, ROOT, member))
    if duplicate_root:
        w.writerow((OTHER, ROOT, member))
    with ZipFile(path, "w") as z:
        z.writestr("SOURCE-CROSSWALK.csv", b.getvalue().encode("utf-8-sig"))
        z.writestr(
            "SHA256SUMS",
            f"{digest(DATA) if not wrong_checksum else '0' * 64}  {member}\n",
        )
        if symlink:
            info = ZipInfo(member)
            info.create_system = 3
            info.external_attr = 0o120777 << 16
            z.writestr(info, content)
        else:
            z.writestr(member, content)
    return digest(path.read_bytes())


def test_exact_full_ids_byte_hash_and_clear_limitations(tmp_path):
    p = tmp_path / "old.zip"
    pin = fixture(p)
    r = inspect_archive(p, expected_sha256=pin, allowed_roots={ROOT, OTHER})
    assert r["archive_sha256"] == pin and r["roots_missing"] == [OTHER]
    x = r["matches"][ROOT]
    assert (x["sha256"], x["byte_count"], x["member"]) == (
        digest(DATA),
        len(DATA),
        MEMBER,
    )
    assert x["original_ids"] == [ORIGINAL]
    assert x["embedded_source_id_unverified"] is True
    assert list(tmp_path.glob("*")) == [p]


def test_multiple_originals_can_point_to_one_asset(tmp_path):
    p = tmp_path / "old.zip"
    pin = fixture(p, duplicate_root=True)
    assert inspect_archive(p, expected_sha256=pin, allowed_roots={ROOT})["matches"][
        ROOT
    ]["original_ids"] == [ORIGINAL, OTHER]


@pytest.mark.parametrize(
    "opts",
    [
        {"member": "COLOR_PREVIEW/../traverse.blend"},
        {"member": "COLOR_PREVIEW/Objects/Pet Bowl.blend"},
        {"member": "COLOR_PREVIEW/Fake/Pet Bowl [eeeeeeeeeeee].blend"},
        {"wrong_checksum": True},
        {"symlink": True},
    ],
)
def test_malformed_or_unverified_selected_member_is_rejected(tmp_path, opts):
    p = tmp_path / "old.zip"
    pin = fixture(p, **opts)
    with pytest.raises(ValueError):
        inspect_archive(p, expected_sha256=pin, allowed_roots={ROOT})


def test_pin_and_exact_allowlist_required(tmp_path):
    p = tmp_path / "old.zip"
    pin = fixture(p)
    for sha, roots in [("0" * 64, {ROOT}), (pin, {ROOT[:12]}), (pin, set())]:
        with pytest.raises(ValueError):
            inspect_archive(p, expected_sha256=sha, allowed_roots=roots)


def test_scope_never_reads_unrelated_members(tmp_path):
    p = tmp_path / "old.zip"
    pin = fixture(p, wrong_checksum=True)
    assert (
        inspect_archive(p, expected_sha256=pin, allowed_roots={OTHER})["matches"] == {}
    )
