"""Real installed command/daemon/socket tests with isolated local transports.

BITCHAT_E2E_BIN may point to a fresh wheel installation's `bitchat` executable.
The default uses the current environment's installed console entry point.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import pytest
from bitchat_cli.protocol import FilePacket

pytestmark = pytest.mark.skipif(os.name != 'posix', reason='daemon uses UNIX sockets')
SUPPORT = Path(__file__).parent / 'support' / 'installed_transport'

@pytest.fixture
def installed():
    with tempfile.TemporaryDirectory(prefix='bc-e2e-', dir='/tmp') as directory:
        root = Path(directory)
        env = dict(os.environ, XDG_CONFIG_HOME=directory, PYTHONPATH=str(SUPPORT), BITCHAT_E2E_CONTROLLED='1')
        binary = os.environ.get('BITCHAT_E2E_BIN', str(Path(sys.executable).parent / 'bitchat'))
        def invoke(*args, input=None):
            return subprocess.run([binary, *args], env=env, cwd=directory, input=input, text=True, capture_output=True, timeout=12)
        yield invoke, root / 'bitchat', env, binary
        # Stop only this test's independently created daemon.
        invoke('daemon', 'stop')


def socket_command(path, command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(3)
        client.connect(str(path))
        client.sendall(json.dumps(command).encode() + b'\n')
        response = b''
        while not response.endswith(b'\n'):
            chunk = client.recv(4096)
            if not chunk: break
            response += chunk
        return json.loads(response)


def wait_ready(invoke, root):
    deadline = time.monotonic() + 5
    last = None
    while time.monotonic() < deadline:
        if (root / 'daemon.sock').exists():
            last = invoke('daemon', 'status')
            if last.returncode == 0 and 'known_peers:     1' in last.stdout:
                return
        time.sleep(.05)
    pytest.fail(f'daemon never became ready: {last}; {(root / "daemon.log").read_text()}')


def test_installed_daemon_lifecycle_socket_and_signed_local_messages(installed):
    invoke, root, _env, _binary = installed
    initial = json.loads(invoke('doctor', '--json').stdout)
    identity = json.loads((root / 'state.json').read_text())
    assert (root / 'state.json').stat().st_mode & 0o777 == 0o600
    started = invoke('daemon', 'start', '--nickname', 'installed-e2e')
    assert started.returncode == 0, started.stderr
    wait_ready(invoke, root)
    status = socket_command(root / 'daemon.sock', {'command': 'runtime_status'})
    assert status['ok'] is True
    assert status['runtime']['known_peers'] == 1
    assert status['runtime']['nostr_relays'] == []
    repeated = invoke('daemon', 'start')
    assert repeated.returncode == 0, repeated.stderr
    assert 'already running' in repeated.stdout
    sent = invoke('mesh', 'send', '-', input='controlled local message\n')
    assert sent.returncode == 0, sent.stderr
    assert sent.stderr == ''
    file = root / 'sample.txt'
    file.write_text('controlled local file')
    assert invoke('mesh', 'send-file', str(file)).returncode == 0
    rows = [json.loads(line) for line in (root / 'messages.jsonl').read_text().splitlines()]
    assert any(row['content'] == 'controlled local message' and row['direction'] == 'outbound' for row in rows)
    inbox = invoke('inbox', '--json')
    assert inbox.returncode == 0
    assert any(row['content'] == 'local fixture reply' for row in json.loads(inbox.stdout))
    wires = [json.loads(line) for line in (root / 'controlled-wire.jsonl').read_text().splitlines()]
    assert len(wires) == 2 and all(row['signature_valid'] for row in wires)
    assert bytes.fromhex(wires[0]['payload_hex']) == b'controlled local message'
    attachment = FilePacket.decode(bytes.fromhex(wires[1]['payload_hex']))
    assert attachment.file_name == 'sample.txt'
    assert attachment.content == b'controlled local file'
    unknown = socket_command(root / 'daemon.sock', {'command': 'no-such-command'})
    assert unknown == {'ok': False, 'error': 'unknown daemon command'}
    stopped = invoke('daemon', 'stop')
    assert stopped.returncode == 0, stopped.stderr
    assert invoke('daemon', 'status').stdout.strip() == 'daemon not running'
    assert not any((root / name).exists() for name in ('daemon.pid', 'daemon.sock', 'radio.pid'))
    assert json.loads(invoke('doctor', '--json').stdout)['peer_id'] == initial['peer_id']
    assert json.loads((root / 'state.json').read_text())['signing_private_key'] == identity['signing_private_key']


def test_installed_secret_stdin_errors_and_closed_pipe(installed):
    invoke, root, env, binary = installed
    assert invoke('--help').returncode == 0
    assert not root.exists()
    secret = 'only-for-local-e2e'
    result = invoke('topic', 'password', '#local', '--password-stdin', input=secret + '\n')
    assert result.returncode == 0
    assert secret not in result.stdout + result.stderr
    rows = json.loads(invoke('topic', 'list', '--json').stdout)
    assert rows[0]['password_set'] is True and 'password' not in rows[0]
    assert json.loads((root / 'state.json').read_text())['topic_channels']['#local']['password'] == secret
    invalid = invoke('mesh', 'send', '-', input=' \n')
    assert invalid.returncode == 1 and invalid.stdout == '' and 'must not be empty' in invalid.stderr
    syntax = invoke('daemon', 'start', '--scan-interval', 'nan')
    assert syntax.returncode == 2 and syntax.stdout == ''
    reader, writer = os.pipe()
    os.close(reader)
    try:
        closed = subprocess.run([binary, '--help'], env=env, stdout=writer, stderr=subprocess.PIPE, text=True, timeout=5)
    finally:
        os.close(writer)
    assert closed.returncode == 0 and closed.stderr == ''


def test_installed_daemon_reports_startup_failure(installed):
    invoke, root, env, _binary = installed
    env['BITCHAT_E2E_FAIL_START'] = '1'
    failed = invoke('daemon', 'start')
    assert failed.returncode == 1
    assert failed.stdout == ''
    assert 'failed to start' in failed.stderr
    assert not any((root / name).exists() for name in ('daemon.pid', 'daemon.sock', 'radio.pid'))


def test_installed_start_does_not_trust_an_unrelated_cached_pid(installed):
    invoke, root, _env, _binary = installed
    root.mkdir()
    pid_file = root / 'daemon.pid'
    pid_file.write_text(str(os.getpid()))
    try:
        result = invoke('daemon', 'start')
        assert result.returncode == 1
        assert result.stdout == ''
        assert 'not ready' in result.stderr
        os.kill(os.getpid(), 0)
        assert not (root / 'daemon.sock').exists()
        assert pid_file.read_text() == str(os.getpid())
    finally:
        # This belongs to the test runner, never ask daemon stop to signal it.
        pid_file.unlink(missing_ok=True)


def test_installed_repeat_start_waits_for_actual_daemon_readiness(installed):
    invoke, root, env, binary = installed
    env['BITCHAT_E2E_DELAY_START'] = '2'
    first = subprocess.Popen([binary, 'daemon', 'start'], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if (root / 'daemon.sock').exists():
                runtime = socket_command(root / 'daemon.sock', {'command': 'runtime_status'})
                assert runtime['runtime']['ready'] is False
                break
            time.sleep(.02)
        else:
            pytest.fail('delayed startup never exposed its real command socket')
        repeated = invoke('daemon', 'start')
        assert repeated.returncode == 1
        assert repeated.stdout == ''
        assert 'not ready' in repeated.stderr
        out, err = first.communicate(timeout=5)
        assert first.returncode == 0, (out, err)
        wait_ready(invoke, root)
    finally:
        if first.poll() is None:
            first.kill()
        first.communicate(timeout=5)


def test_known_offline_peer_uses_authorized_fallback(installed):
    from bitchat_cli.nostr import NostrIdentity

    invoke, root, _, _ = installed
    assert invoke("daemon", "start", "--nickname", "test-local").returncode == 0
    wait_ready(invoke, root)
    peer = "@controlled-local-peer"
    npub = NostrIdentity.from_private_key_hex("16" * 32).npub
    assert invoke("social", "link", peer, npub).returncode == 0
    assert "ble_outbox" in invoke("dm", "send", peer, "no favorite").stdout
    assert invoke("social", "favorite", peer).returncode == 0
    failed = invoke("dm", "send", peer, "controlled failure")
    assert failed.returncode == 1 and "controlled relay rejection" in failed.stderr
    sent = invoke("dm", "send", peer, "fallback message")
    assert sent.returncode == 0, sent.stderr
    assert "nostr_fallback" in sent.stdout and "delivery unconfirmed" in sent.stdout
    history = invoke("dm", "history", peer, "--json")
    rows = json.loads(history.stdout)
    assert any(row["direction"] == "inbound" and row["content"] == "controlled fallback reply" for row in rows)
    assert any(row["direction"] == "outbound" and row["content"] == "fallback message" for row in rows)
    assert all(row["content"] != "controlled failure" for row in rows)
    assert invoke("social", "unfavorite", peer).returncode == 0
    assert "ble_outbox" in invoke("dm", "send", peer, "revoked").stdout
