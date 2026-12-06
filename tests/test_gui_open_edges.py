from types import SimpleNamespace
from unittest.mock import Mock

from gametoblend import gui


def _window(monkeypatch, tmp_path):
    first, second = tmp_path / "first.blend", tmp_path / "second.blend"
    first.touch()
    second.touch()
    (tmp_path / "alias.blend").symlink_to(first)
    processes = []

    def popen(args, *, start_new_session):
        assert start_new_session
        process = Mock()
        process.poll.return_value = None
        processes.append((args, process))
        return process

    monkeypatch.setattr(gui.subprocess, "Popen", popen)
    monkeypatch.setattr(gui, "blender_executable", lambda: "/fake/blender")
    window = object.__new__(gui.Window)
    window.library = tmp_path
    window.root = SimpleNamespace(after=Mock())
    window.blender_processes = {}
    window.entries = {str(i): {"file": f"{name}.blend"} for i, name in enumerate(("first", "second", "alias"))}
    window.tree = SimpleNamespace(selection=Mock(return_value=("0",)))
    return window, processes


def test_repeated_row_launch_shares_live_blender_but_distinct_asset_opens(monkeypatch, tmp_path):
    window, processes = _window(monkeypatch, tmp_path)

    window.open_selection(None)
    window.open_selection(None)
    window.tree.selection.return_value = ("2",)
    window.open_selection(None)
    window.tree.selection.return_value = ("1",)
    window.open_selection(None)

    assert [args for args, _ in processes] == [
        ["/fake/blender", "--disable-autoexec", tmp_path / "first.blend"],
        ["/fake/blender", "--disable-autoexec", tmp_path / "second.blend"],
    ]
    processes[0][1].poll.return_value = 0
    window.tree.selection.return_value = ("0",)
    window.open_selection(None)
    assert len(processes) == 3
    assert processes[-1][0][-1] == tmp_path / "first.blend"


def test_failed_launch_can_be_retried(monkeypatch, tmp_path):
    window, processes = _window(monkeypatch, tmp_path)
    launch = gui.subprocess.Popen
    error = Mock()
    monkeypatch.setattr(gui.messagebox, "showerror", error)
    monkeypatch.setattr(gui.subprocess, "Popen", Mock(side_effect=OSError("cannot start")))
    window.open_selection(None)

    error.assert_called_once_with("Unity → Blender", "cannot start", parent=window.root)
    monkeypatch.setattr(gui.subprocess, "Popen", launch)
    window.open_selection(None)
    assert len(processes) == 1


def test_background_poll_reaps_exited_blender_windows_and_stops_when_empty(monkeypatch, tmp_path):
    window, processes = _window(monkeypatch, tmp_path)
    window.open_selection(None)
    window.tree.selection.return_value = ("1",)
    window.open_selection(None)
    window.root.after.assert_called_once_with(1000, window.poll_blender)

    processes[0][1].poll.return_value = 0
    window.poll_blender()
    assert set(window.blender_processes) == {tmp_path / "second.blend"}
    assert window.root.after.call_count == 2

    processes[1][1].poll.return_value = 0
    window.poll_blender()
    assert not window.blender_processes
    assert window.root.after.call_count == 2


def test_missing_asset_does_not_launch_blender_or_block_future_open(monkeypatch, tmp_path):
    window, processes = _window(monkeypatch, tmp_path)
    missing = tmp_path / "first.blend"
    missing.unlink()
    error = Mock()
    monkeypatch.setattr(gui.messagebox, "showerror", error)

    window.open_selection(None)

    assert processes == []
    assert not window.blender_processes
    error.assert_called_once()
    assert "first.blend" in error.call_args.args[1]

    missing.write_bytes(b"synthetic restored fixture")
    window.open_selection(None)
    assert len(processes) == 1
