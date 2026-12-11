import json
import pytest

def make(root):
    (root/'gametoblend').mkdir()
    (root/'tests').mkdir()
    (root/'gametoblend'/'core.py').write_text('x=1\n',encoding='utf-8')
    (root/'tests'/'test_core.py').write_text('assert True\n',encoding='utf-8')

def test_manifest_reports_missing_changed_unexpected_paths(tmp_path):
    from gametoblend.checkpoint_audit import inventory, differences
    make(tmp_path)
    before=inventory(tmp_path)
    (tmp_path/'gametoblend'/'core.py').write_text('x=2\n',encoding='utf-8')
    (tmp_path/'tests'/'test_core.py').unlink()
    (tmp_path/'tests'/'new.py').write_text('pass\n',encoding='utf-8')
    assert differences(before,inventory(tmp_path))==dict(missing=['tests/test_core.py'],changed=['gametoblend/core.py'],unexpected=['tests/new.py'])

def test_inventory_ignores_only_build_caches_and_rejects_symlink(tmp_path):
    from gametoblend.checkpoint_audit import inventory
    make(tmp_path)
    old=inventory(tmp_path)
    junk=tmp_path/'tests'/'__pycache__'
    junk.mkdir()
    (junk/'ignored.pyc').write_bytes(b'x')
    assert inventory(tmp_path)==old
    (tmp_path/'gametoblend'/'alias.py').symlink_to(tmp_path/'tests'/'test_core.py')
    with pytest.raises(ValueError, match='symlink'):
        inventory(tmp_path)

def test_verify_fails_on_forged_manifest_and_never_writes(tmp_path):
    from gametoblend.checkpoint_audit import inventory, main
    make(tmp_path)
    manifest=tmp_path/'manifest.json'
    truth=inventory(tmp_path)
    manifest.write_text(json.dumps(truth),encoding='utf-8')
    assert main(['verify',str(tmp_path),str(manifest)])==0
    forged={**truth,'tree_sha256':'0'*64}
    manifest.write_text(json.dumps(forged),encoding='utf-8')
    expect=manifest.read_bytes()
    assert main(['verify',str(tmp_path),str(manifest)])==2
    assert manifest.read_bytes()==expect


def test_verify_rejects_symlink_manifest(tmp_path):
    from gametoblend.checkpoint_audit import inventory, main

    make(tmp_path)
    trusted = tmp_path / "trusted.json"
    trusted.write_text(json.dumps(inventory(tmp_path)), encoding="utf-8")
    alias = tmp_path / "alias.json"
    alias.symlink_to(trusted)
    assert main(["verify", str(tmp_path), str(alias)]) == 2


def test_trusted_pin_rejects_self_consistent_replacement(tmp_path):
    from gametoblend.checkpoint_audit import inventory, main

    make(tmp_path)
    pin = inventory(tmp_path)["tree_sha256"]
    (tmp_path / "gametoblend" / "core.py").write_bytes(b"x=2\n")
    replaced = tmp_path / "replacement.json"
    replaced.write_text(json.dumps(inventory(tmp_path)), encoding="utf-8")
    assert main(["verify", str(tmp_path), str(replaced),
                 "--expected-tree-sha256", pin]) == 2


def test_record_does_not_write_manifest_with_unsupported_path(tmp_path):
    from gametoblend.checkpoint_audit import main

    root = tmp_path / "repo"
    root.mkdir()
    make(root)
    (root / "gametoblend" / "invalid\\name.py").write_bytes(b"")
    manifest = tmp_path / "candidate.json"
    assert main(["record", str(root), str(manifest)]) == 2
    assert not manifest.exists()
