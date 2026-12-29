"""Wire fixtures following permissionlesstech/bitchat@0b5cae8, no relay."""

import asyncio
from unittest.mock import AsyncMock, patch

from bitchat_cli.network import NetworkConfig
from bitchat_cli.nostr import (
    NostrDMClient, NostrIdentity, base64url_decode, base64url_encode,
    decode_bitchat_payload, decrypt_private_message, encode_bitchat_receipt,
)


def test_fresh_per_envelope_with_message_id_preserved():
    async def exercise():
        sender = NostrIdentity.from_private_key_hex("12" * 32)
        recipient = NostrIdentity.from_private_key_hex("13" * 32)
        client = NostrDMClient(
            identity=sender, relay_urls=[],
            network_config=NetworkConfig(proxy_mode="disabled", proxy_url=None, proxy_policy="prefer"),
            on_message=lambda _: None,
        )
        publish = AsyncMock()
        common = dict(sender_identity=sender, recipient_pubkey_hex=recipient.public_key_hex, message_id="abc")
        with patch.object(client, "_publish_event", publish):
            for _ in range(2):
                await client.send_geohash_private_message(content="hi", **common)
                await client.send_geohash_receipt(receipt_type="delivered", **common)
                await client.send_geohash_receipt(receipt_type="read_receipt", **common)
        ids = set()
        expected = [b"\x01\x00\x03abc\x01\x02hi", b"\x03abc", b"\x02abc"] * 2
        for call, payload in zip(publish.await_args_list, expected, strict=True):
            text, author, _ = decrypt_private_message(gift_wrap=call.args[0], recipient_identity=recipient)
            assert author == sender.public_key_hex
            wire = base64url_decode(text.removeprefix("bitchat1:"))
            assert wire[:3] == bytes.fromhex("011107")
            assert wire[11:14] == bytes([0, 0, len(payload)])
            assert wire[22:22 + len(payload)] == payload
            decoded = decode_bitchat_payload(text)
            assert decoded.message_id == "abc" and not decoded.peer_id
            assert bytes.fromhex(decoded.sender_peer_id) == wire[14:22]
            ids.add(decoded.sender_peer_id)
        assert len(ids) == 6

    asyncio.run(exercise())


def test_decode_independent_recipientless_ack_fixture():
    raw = bytes.fromhex("011107 0000000000000001 00 0004 1020304050607080 03") + b"abc"
    ack = decode_bitchat_payload("bitchat1:" + base64url_encode(raw))
    assert (ack.message_id, ack.content, ack.peer_id) == ("abc", "delivered", "")


def test_addressed_ack_keeps_mesh_ids():
    text = encode_bitchat_receipt(sender_peer_id="11" * 8, recipient_peer_id="22" * 8,
                                  receipt_type="delivered", message_id="abc")
    ack = decode_bitchat_payload(text)
    assert (ack.sender_peer_id, ack.peer_id) == ("11" * 8, "22" * 8)
