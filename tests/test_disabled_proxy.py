import json

import pytest

from bitchat_cli import cli
from bitchat_cli.network import NetworkConfig
from bitchat_cli.state import StateStore


def test_disable_preserves_required_policy(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cmd = ["network", "proxy"]
    assert cli.main([*cmd, "set", "system", "--policy", "require"]) == 0
    assert cli.main([*cmd, "disable"]) == 0
    assert "still required" in capsys.readouterr().err
    for subcommand in ["status", "test"]:
        assert cli.main([*cmd, subcommand, "--json"]) == 0
        status = json.loads(capsys.readouterr().out)
        assert status["blocked"] and status["policy"] == "require"
    config = NetworkConfig.from_state(StateStore().load())
    with pytest.raises(RuntimeError, match="required proxy is disabled"):
        config.make_http_client(user_agent="local-test")
    with pytest.raises(RuntimeError, match="required proxy is disabled"):
        config.websocket_proxy_argument()
    assert cli.main([*cmd, "set", "disabled", "--policy", "prefer"]) == 0
    assert cli.main([*cmd, "disable"]) == 0
    assert not capsys.readouterr().err
    assert cli.main([*cmd, "status", "--json"]) == 0
    assert not json.loads(capsys.readouterr().out)["blocked"]
    assert NetworkConfig.from_state(StateStore().load()).websocket_proxy_argument() == {"proxy": None}
