import asyncio
from unittest.mock import Mock, patch

import pytest

from bitchat_cli.network import NetworkConfig, proxy_status_payload
from bitchat_cli.nostr import NostrDMClient, NostrError, NostrIdentity
from bitchat_cli.state import StateStore


OLD = ["wss://relay.damus.io", "wss://nos.lol", "wss://relay.primal.net", "wss://offchain.pub"]
NEW = ["wss://relay.primal.net", "wss://relay.ditto.pub", "wss://nostr.bitcoiner.social", "wss://nostr.data.haus"]


@pytest.mark.parametrize("saved", [OLD, ["wss://pinned.invalid"], []])
def test_only_fresh_profiles_get_new_defaults(tmp_path, saved):
    store = StateStore(tmp_path / "state.json")
    state = store.load()
    assert state.nostr_relays == NEW
    assert set(NEW).intersection(OLD) == {"wss://relay.primal.net"}
    state.nostr_relays = saved
    store.save(state)
    assert store.load().nostr_relays == saved


@pytest.mark.parametrize("mode", ["disabled", "system", "custom"])
def test_required_proxy_never_uses_implicit_routes(mode):
    config = NetworkConfig(proxy_mode=mode, proxy_url=None, proxy_policy="require")
    assert proxy_status_payload(config)["blocked"]
    with pytest.raises(RuntimeError):
        config.websocket_proxy_argument()
    with pytest.raises(RuntimeError):
        config.make_http_client(user_agent="test")


@pytest.mark.parametrize("relays", [NEW, OLD, ["wss://pinned.invalid"], []])
def test_failed_proxy_does_not_switch_relays_or_retry_directly(relays):
    proxy = "socks5h://127.0.0.1:9050"
    client = NostrDMClient(
        identity=NostrIdentity.from_private_key_hex("12" * 32), relay_urls=relays,
        network_config=NetworkConfig(proxy_mode="custom", proxy_url=proxy, proxy_policy="require"),
        on_message=lambda _: None,
    )
    event = Mock()
    event.to_dict.return_value = {"kind": 1059}
    with patch("bitchat_cli.nostr.ws_connect", side_effect=OSError("offline")) as connect:
        with pytest.raises(NostrError):
            asyncio.run(client._publish_event(event))
    assert [c.args[0] for c in connect.call_args_list] == sorted(relays)
    assert all(c.kwargs["proxy"] == proxy for c in connect.call_args_list)
    assert client.relay_urls == sorted(relays)
