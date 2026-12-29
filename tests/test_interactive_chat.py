import argparse
import asyncio
from types import SimpleNamespace

from bitchat_cli import app


def session(monkeypatch, tmp_path, lines):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    sent = []
    peer = SimpleNamespace(peer_id="11" * 8, nickname="test", addresses=set())

    class Mesh:
        def seed_known_peers(self, rows): pass
        def list_peers(self): return [peer]
        async def start(self): pass
        async def stop(self): pass
        async def set_nickname(self, value): pass
        async def send_public_message(self, text): sent.append(("mesh", text))
        async def send_private_message(self, target, text):
            sent.append((target, text))
            return "test"

    async def stdin():
        reader = asyncio.StreamReader()
        reader.feed_data(("\n".join(lines) + "\n").encode())
        reader.feed_eof()
        return reader, SimpleNamespace(close=lambda: None)

    monkeypatch.setattr(app, "_build_transport", lambda **kwargs: Mesh())
    monkeypatch.setattr(app, "_open_stdin_reader", stdin)
    assert asyncio.run(app.run_chat(argparse.Namespace(nickname="local", scan_interval=5))) == 0
    return sent


def test_destinations(monkeypatch, tmp_path, capsys):
    sent = session(monkeypatch, tmp_path, [
        "/help", "/w", "/hug @test", "/m test one  two", "/m @test", "private",
        "/slap test", "/leave", "/j room", "/channels", "not public", "/leave",
        "/block test", "/block", "/msg @test blocked", "/unblock test", "hello", "/quit", "after",
    ])
    assert [target for target, _ in sent] == ["mesh", "11" * 8, "11" * 8, "11" * 8, "mesh"]
    assert "warm hug" in sent[0][1] and "trout" in sent[3][1]
    assert sent[1][1] == "one  two" and sent[-1][1] == "hello"
    output = capsys.readouterr()
    assert "#room [joined]" in output.out and "/channels" in output.out and "11" * 8 in output.out
    assert "peer is blocked" in output.err and "Message not sent" in output.err


def test_invalid_commands_are_never_broadcast(monkeypatch, tmp_path, capsys):
    commands = ["/m", "/hug", "/slap test extra", "/j", "/j room SAMPLE_PASSWORD", "/block a b", "/unblock",
                "/channels now", "/w extra", "/leave now", "/quit now", "/who now", "/clear now", "/name"]
    assert session(monkeypatch, tmp_path, commands + ["/unknown", "/msg unknown private"]) == []
    errors = capsys.readouterr().err
    assert errors.count("usage:") == len(commands)
    assert "unknown command" in errors and "unknown peer" in errors and "SAMPLE_PASSWORD" not in errors
