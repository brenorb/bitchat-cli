import argparse
from datetime import datetime, timezone

import pytest

from bitchat_cli import app
from bitchat_cli.state import MessageStore, RuntimePaths


def test_geo_channel_wins_over_social_alias(tmp_path, monkeypatch, capsys):
    runtime = RuntimePaths(tmp_path)
    app._social_store(runtime).upsert(peer_id="11" * 8, nickname="test#1234", nostr_pubkey_hex="22" * 32)
    store = MessageStore(runtime.inbox_path)
    for i, channel in enumerate(["u4pruy", "u4prux", "u4pruy"]):
        store.append(direction="inbound", sender="test#1234", content="test", timestamp=datetime.now(timezone.utc),
                     peer_id=str(30 + i) * 32, message_id=f"msg-{i}", scope="public", conversation_id=channel,
                     message_kind="geohash_presence")
        if i == 1:
            class Client:
                def send_geo_dm(self, **kwargs):
                    assert kwargs["peer_pubkey"] == "30" * 32
                    return {"message_id": "test", "relay_acknowledged": True}

            monkeypatch.setattr(app, "RuntimePaths", lambda: runtime)
            monkeypatch.setattr(app, "DaemonClient", lambda _: Client())
            args = argparse.Namespace(geohash="u4pruy", target="@test#1234", message="private")
            assert app.run_geo_dm_send(args) == 0
            assert "relay acknowledged, recipient delivery unconfirmed" in capsys.readouterr().out
    assert app._geo_dm_target(runtime, "u4pruy", "31" * 32)["nostr_pubkey_hex"] == "31" * 32
    with pytest.raises(ValueError, match="Ambiguous"):
        app._geo_dm_target(runtime, "u4pruy", "@test#1234")


def test_reject_ble_only_and_blocked_peers(tmp_path):
    runtime = RuntimePaths(tmp_path)
    social = app._social_store(runtime)
    social.upsert(peer_id="12" * 8, nickname="test")
    with pytest.raises(ValueError, match="BLE"):
        app._geo_dm_target(runtime, "u4pruy", "@test")
    social.upsert(peer_id="33" * 32, nickname="blocked", blocked=True)
    with pytest.raises(ValueError, match="blocked"):
        app._geo_dm_target(runtime, "u4pruy", "33" * 32)
