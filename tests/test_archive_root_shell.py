"""Archive-route interactive shell checks.

The shell is a TV-side socat pty that dials a host listener while the archive
session stays open. These tests cover command construction, the CLI surface,
and the accept/relay handshake without a TV; the live route is exercised by
tests/test_archive_root_e2e.py.
"""

from __future__ import annotations

import asyncio
import re
import socket
import threading
import time

import pytest


def test_shell_command_uses_stock_socat_pty_in_the_foreground() -> None:
    from samsung_tv_root.archive_root import STOCK_SOCAT, build_shell_command

    command = build_shell_command("192.0.2.10", 45678)

    assert str(STOCK_SOCAT) in command
    assert "TCP:192.0.2.10:45678" in command
    assert "EXEC:/bin/bash,pty,stderr,setsid,sigint,sane" in command
    # The pty must stay in the foreground: sdb is blocked while the session's
    # app process is alive, so verification has to run after the shell exits.
    assert not command.endswith("&")
    assert "/usr/bin/setsid" not in command


@pytest.mark.parametrize("port", (0, -1, 65536))
def test_shell_command_rejects_invalid_port(port: int) -> None:
    from samsung_tv_root.archive_root import build_shell_command

    with pytest.raises(ValueError, match="port"):
        build_shell_command("192.0.2.10", port)


def test_shell_command_rejects_invalid_callback_host() -> None:
    from samsung_tv_root.archive_root import build_shell_command

    with pytest.raises(ValueError):
        build_shell_command("controller.local", 40000)


def test_cli_parses_archive_shell() -> None:
    from samsung_tv_root.cli import build_parser

    arguments = build_parser().parse_args(["archive-root", "shell", "192.0.2.77"])

    assert arguments.host == "192.0.2.77"
    assert arguments.model is None
    assert arguments.command_timeout == 300.0


@pytest.mark.parametrize("timeout", ("0", "300.5", "-1"))
def test_cli_rejects_out_of_range_shell_timeout(timeout: str) -> None:
    from samsung_tv_root.cli import build_parser

    with pytest.raises(SystemExit):
        build_parser().parse_args(
            ["archive-root", "shell", "192.0.2.77", "--command-timeout", timeout]
        )


@pytest.mark.parametrize("timeout", (0.0, 300.1))
def test_shell_rejects_out_of_range_command_timeout(timeout: float) -> None:
    from samsung_tv_root import archive_root

    with pytest.raises(ValueError, match="timeout"):
        asyncio.run(archive_root.shell("192.0.2.9", command_timeout=timeout))


def test_shell_relays_the_connected_session(monkeypatch) -> None:
    from samsung_tv_root import archive_root

    received: list[bytes] = []

    def fake_relay(connection: socket.socket, resize_callback=None) -> None:
        received.append(connection.recv(64))
        connection.close()

    class FakeConnection:
        def __init__(self) -> None:
            self.commands: list[str] = []

        async def execute(self, command: str, timeout: float):
            self.commands.append(command)
            match = re.search(r"TCP:(\d+\.\d+\.\d+\.\d+):(\d+)", command)

            def connect() -> None:
                for _ in range(200):
                    try:
                        client = socket.create_connection(
                            (match.group(1), int(match.group(2))), timeout=1
                        )
                    except OSError:
                        time.sleep(0.01)
                        continue
                    client.sendall(b"id\n")
                    time.sleep(0.2)
                    client.close()
                    return

            threading.Thread(target=connect, daemon=True).start()
            await asyncio.sleep(0.5)

    connection = FakeConnection()

    async def fake_probe(tv_host, **kwargs):
        assert kwargs["session"] is not None
        await kwargs["session"](connection)
        return {"authenticated": True, "uid": 0}

    monkeypatch.setattr(archive_root, "probe", fake_probe)
    monkeypatch.setattr(archive_root, "relay_socket", fake_relay)

    evidence = asyncio.run(
        archive_root.shell(
            "192.0.2.9",
            callback_host="127.0.0.1",
            bind_host="127.0.0.1",
        )
    )

    assert evidence == {"authenticated": True, "uid": 0}
    assert len(connection.commands) == 1
    assert "TCP:127.0.0.1:" in connection.commands[0]
    assert received == [b"id\n"]


def test_shell_reports_a_missing_connection(monkeypatch) -> None:
    from samsung_tv_root import archive_root

    class FakeConnection:
        async def execute(self, command: str, timeout: float):
            await asyncio.sleep(5)

    async def fake_probe(tv_host, **kwargs):
        await kwargs["session"](FakeConnection())
        return {"authenticated": True, "uid": 0}

    monkeypatch.setattr(archive_root, "probe", fake_probe)
    monkeypatch.setattr(archive_root, "SHELL_CONNECT_TIMEOUT", 0.2)

    with pytest.raises(archive_root.ArchiveRootError, match="did not connect"):
        asyncio.run(
            archive_root.shell(
                "192.0.2.9",
                callback_host="127.0.0.1",
                bind_host="127.0.0.1",
            )
        )


def test_shell_closes_the_listener_when_probe_fails(monkeypatch) -> None:
    from samsung_tv_root import archive_root

    async def fake_probe(tv_host, **kwargs):
        raise archive_root.ArchiveRootError("no authenticated root callback")

    monkeypatch.setattr(archive_root, "probe", fake_probe)

    with pytest.raises(archive_root.ArchiveRootError, match="no authenticated"):
        asyncio.run(
            archive_root.shell(
                "192.0.2.9",
                callback_host="127.0.0.1",
                bind_host="127.0.0.1",
            )
        )
