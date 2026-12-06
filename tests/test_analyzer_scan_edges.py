from pathlib import Path

from gametoblend import analyzer


def test_directory_scan_prunes_git_metadata_before_traversal(tmp_path, monkeypatch):
    fixtures = (
        ("z-live/forest.bundle", b"UnityFS\0"),
        ("a-live/city.bundle", b"UnityFS\0"),
        ("a-live/readme.txt", b"ordinary notes"),
        (".git/lfs/objects/ignored.bundle", b"UnityFS\0"),
        ("a-live/.git/objects/ignored.bundle", b"UnityFS\0"),
    )
    for relative, header in fixtures:
        file = tmp_path / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(header)

    original_scandir = analyzer.os.scandir
    visited = []

    def record_scandir(path):
        visited.append(Path(path).relative_to(tmp_path))
        return original_scandir(path)

    monkeypatch.setattr(analyzer.os, "scandir", record_scandir)

    _, _, result = analyzer.analyze(tmp_path)

    assert result["engine"] == "unity"
    assert result["files"] == {"unity-native": ["a-live/city.bundle", "z-live/forest.bundle"]}
    assert not any(".git" in path.parts for path in visited), visited
    assert [path.as_posix() for path in visited] == [".", "a-live", "z-live"]
