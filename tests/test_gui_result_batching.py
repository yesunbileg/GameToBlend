import queue
from types import SimpleNamespace

from gametoblend.gui import Window


def test_large_result_is_rendered_in_bounded_ui_ticks(tmp_path):
    count = 201
    rows, status, scheduled, buttons = [], [], [], []
    events = queue.Queue()
    events.put(("complete", (tmp_path, {
        "entries": [
            {"id": str(i), "name": f"Asset {i:03}", "status": "READY", "file": f"{i}.blend"}
            for i in range(count)
        ],
        "summary": {"READY": count},
        "input_diagnostics": [{"source": "scene.bundle", "code": "scene", "reason": "Scene diagnostic"}],
    })))

    def insert(parent, position, values):
        rows.append(values)
        return len(rows)

    fake = SimpleNamespace(
        root=SimpleNamespace(after=lambda delay, callback: scheduled.append(callback)),
        events=events, status=SimpleNamespace(set=status.append), entries={}, running=True, pending_results=None,
        start_button=SimpleNamespace(configure=lambda **kwargs: buttons.append(kwargs["state"])),
        open_button=SimpleNamespace(configure=lambda **kwargs: None),
        tree=SimpleNamespace(insert=insert),
    )
    fake.poll = lambda: Window.poll(fake)
    fake.poll()
    assert 0 < len(rows) <= 100
    assert fake.running and "normal" not in buttons
    for _ in range(6):
        if not fake.running:
            break
        before = len(rows)
        scheduled.pop(0)()
        assert 0 <= len(rows) - before <= 100
    assert not fake.running and buttons[-1] == "normal"
    assert [row[0] for row in rows] == [f"Asset {i:03}" for i in range(count)] + ["scene.bundle"]
    assert fake.entries[count + 1]["report"] == "asset_index.json"
    assert "READY 201" in status[-1] and "INPUT 1" in status[-1]
