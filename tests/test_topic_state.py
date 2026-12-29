import json

import pytest

from bitchat_cli import cli
from bitchat_cli.state import RuntimePaths


@pytest.mark.parametrize("args", [["leave", "New"], ["retain", "New", "on"], ["password", "New", "test-secret"]])
def test_missing_topic_preserves_state(args, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert cli.main(["topic", "join", "existing"]) == 0
    capsys.readouterr()
    path = RuntimePaths().state_path
    before = path.read_bytes()
    assert cli.main(["topic", *args]) == 1
    output = capsys.readouterr()
    assert not output.out and "topic join" in output.err and "test-secret" not in output.err
    assert path.read_bytes() == before


def test_leave_retains_local_preferences(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert cli.main(["topic", "join", "Friends", "--retain"]) == 0
    assert cli.main(["topic", "leave", "#friends"]) == 0
    assert "locally" in capsys.readouterr().out
    assert cli.main(["topic", "list", "--json"]) == 0
    row, = json.loads(capsys.readouterr().out)
    assert row["channel"] == "#friends" and row["retention"] and not row["joined"]
