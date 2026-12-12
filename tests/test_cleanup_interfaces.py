import queue
from pathlib import Path

import pytest

from gametoblend import cli, gui


@pytest.mark.parametrize(("command", "required", "default_timeout"), [
    ("index", [], 900),
    ("run", ["--permission-note", "synthetic"], 900),
])
def test_shared_cli_source_options_keep_types_and_defaults(command, required, default_timeout):
    parser = cli.parser()
    base = [command, "synthetic.bundle", *required]
    defaults = parser.parse_args(base)
    assert defaults.timeout == default_timeout
    assert defaults.only is None and defaults.source_files is None

    options = parser.parse_args([*base, "--only", "synthetic mesh", "--source-files", "assets", "--timeout", "17"])
    assert options.only == "synthetic mesh"
    assert options.source_files == Path("assets")
    assert options.timeout == 17


@pytest.mark.parametrize("fails", [False, True])
def test_gui_worker_publishes_progress_before_terminal_event(fails):
    events = queue.Queue()
    result = Path("synthetic"), {"entries": [], "summary": {"HOLD": 0}}

    def convert(*, progress):
        progress("Synthetic progress")
        if fails:
            raise RuntimeError("synthetic failure")
        return result

    gui._run_conversion(events, convert)

    assert events.get_nowait() == ("progress", "Synthetic progress")
    expected = ("error", "synthetic failure") if fails else ("complete", result)
    assert events.get_nowait() == expected
    assert events.empty()
