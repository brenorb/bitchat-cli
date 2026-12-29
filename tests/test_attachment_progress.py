import os

import pytest

from bitchat_cli import fragments
from bitchat_cli.crypto import Identity
from bitchat_cli.files import MAX_TRANSFER_SIZE_BYTES, load_outgoing_file
from bitchat_cli.protocol import FilePacket, make_file_transfer_packet


def packets(tmp_path, size):
    source = tmp_path / "example.png"
    source.write_bytes(os.urandom(size))
    file = load_outgoing_file(source)
    packet = make_file_transfer_packet(Identity.generate(), file)
    return file, fragments.fragment_packet_sequence(packet)


def test_progress_keeps_large_file_alive(tmp_path, monkeypatch):
    file, parts = packets(tmp_path, 450 * 1024)
    buffer = fragments.FragmentAssemblyBuffer()
    clock = [1.]
    monkeypatch.setattr(fragments.time, "monotonic", lambda: clock[0])
    for part in parts:
        clock[0] += 0.04
        received = buffer.append(part)
    assert clock[0] > 31
    assert FilePacket.decode(received.payload).content == file.content


def test_duplicate_does_not_extend_deadline(tmp_path, monkeypatch):
    _, parts = packets(tmp_path, 800)
    clock = [0.]
    monkeypatch.setattr(fragments.time, "monotonic", lambda: clock[0])
    buffer = fragments.FragmentAssemblyBuffer()
    assert buffer.append(parts[0]) is None
    clock[0] = 29
    assert buffer.append(parts[0]) is None
    clock[0] = 31
    for part in parts[1:]:
        assert buffer.append(part) is None


def test_conflicting_fragments_and_invalid_sizes(tmp_path, monkeypatch):
    _, parts = packets(tmp_path, 800)
    buffer = fragments.FragmentAssemblyBuffer()
    buffer.append(parts[0])
    parts[0].payload += b"!"
    with pytest.raises(ValueError, match="conflicting"):
        buffer.append(parts[0])
    monkeypatch.setattr(fragments, "MAX_FRAGMENTS", 1)
    with pytest.raises(ValueError, match="fragment receive limit"):
        packets(tmp_path, 800)
    with pytest.raises(ValueError, match="transfer limit"):
        packets(tmp_path, MAX_TRANSFER_SIZE_BYTES + 1)


def test_svg_fails_before_transfer(tmp_path):
    source = tmp_path / "image.SVG"
    source.write_text("<svg/>")
    with pytest.raises(ValueError, match="PNG or JPEG"):
        load_outgoing_file(source)
