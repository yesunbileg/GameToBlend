"""Never place generated output or mutable history inside companion source input."""
import pytest

from gametoblend import pipeline
from tests.fixture import bundle, serialize


@pytest.mark.parametrize("inside", ["output", "db", "ancestor"])
def test_companion_sourcefiles_remain_read_only(tmp_path, monkeypatch, inside):
    package = tmp_path / "example.unitypackage"
    package.write_bytes(b"\x1f\x8b synthetic package signature")
    source = tmp_path / "SourceFiles"
    source.mkdir()
    original = source / "original.txt"
    original.write_bytes(b"unchanged")
    output = source / "generated" if inside == "output" else tmp_path / "output"
    database = source / "learning" / "history.db" if inside == "db" else tmp_path / "history.db"
    if inside == "ancestor":
        # The base output folder is outside the input, but its per-project child
        # would resolve into that input through an existing project folder link.
        output.mkdir()
        (output / "Example").symlink_to(source, target_is_directory=True)

    def started_toolchain():
        pytest.fail("conversion started before companion source path validation")

    monkeypatch.setattr(pipeline, "toolchain", started_toolchain)
    with pytest.raises(ValueError, match="outside.*SourceFiles|destination resolves outside"):
        pipeline.run(package, output, database, "Synthetic fixtures", name="Example", source_files=source)
    assert list(source.iterdir()) == [original]
    assert original.read_bytes() == b"unchanged"


@pytest.mark.parametrize("kind", ["selected", "hardlink", "sibling_resource"])
def test_file_input_cannot_be_initialized_as_experience_db(tmp_path, kind):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    source = inputs / "selected.bundle"
    if kind == "sibling_resource":
        source.write_bytes(b"UnityFS\0")
        protected = inputs / "selected.resS"
        protected.touch()
        database = protected
    else:
        source.touch()
        protected = source
        database = source
        if kind == "hardlink":
            database = tmp_path / "history.sqlite"
            database.hardlink_to(source)
    output = tmp_path / "output"
    before = protected.read_bytes()

    with pytest.raises(ValueError, match="experience database.*input file"):
        pipeline.run(source, output, database, "Synthetic fixtures")

    assert protected.read_bytes() == before
    assert not output.exists()


@pytest.mark.parametrize("aliases_resource", [True, False])
def test_directory_input_rejects_database_alias_of_classified_resource(tmp_path, monkeypatch, aliases_resource):
    source = tmp_path / "Unity_Data"
    source.mkdir()
    (source / "selected.bundle").write_bytes(bundle({"synthetic.assets": (serialize({}), 4)}))
    resource = source / "selected.resS"
    resource.write_bytes(b"owned synthetic stream")
    original = resource if aliases_resource else tmp_path / "separate-history"
    original.touch()
    database = tmp_path / "experience.sqlite"
    database.hardlink_to(original)
    output = tmp_path / "output"

    class ToolchainReached(Exception):
        pass

    def started_toolchain():
        if aliases_resource:
            pytest.fail("conversion started before checking that the database aliases an input file")
        raise ToolchainReached

    monkeypatch.setattr(pipeline, "toolchain", started_toolchain)
    monkeypatch.setattr(pipeline, "Experience", lambda _: pytest.fail("experience database initialization started"))
    if aliases_resource:
        with pytest.raises(ValueError, match="experience database.*input file"):
            pipeline.run(source, output, database, "Synthetic fixtures")
        assert not output.exists()
    else:
        with pytest.raises(ToolchainReached):
            pipeline.run(source, output, database, "Synthetic fixtures")

    assert resource.read_bytes() == b"owned synthetic stream"
