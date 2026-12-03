"""Archive-route lease checks for the host controller.

A lease is an ordinary probe run whose session hook keeps the root connection
open, so the route's staging cleanup and system-file verification still happen
when the controller releases it.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest


class FakeConnection:
    def __init__(self) -> None:
        self.identity = SimpleNamespace(pid=7)
        self.closed_event = asyncio.Event()

    async def wait_closed(self) -> None:
        await self.closed_event.wait()


def test_lease_holds_the_session_until_released(monkeypatch) -> None:
    from samsung_tv_root import archive_root

    connection = FakeConnection()
    cleaned: list[bool] = []

    async def fake_probe(tv_host, **kwargs):
        await kwargs["session"](connection)
        cleaned.append(True)
        return {"authenticated": True}

    monkeypatch.setattr(archive_root, "probe", fake_probe)

    async def exercise() -> None:
        lease = await archive_root.open_lease("192.0.2.9")
        assert lease.connection is connection
        assert cleaned == []

        await lease.close()
        assert cleaned == [True]

        await lease.close()  # idempotent
        assert cleaned == [True]

    asyncio.run(exercise())


def test_lease_releases_when_the_connection_drops(monkeypatch) -> None:
    from samsung_tv_root import archive_root

    connection = FakeConnection()
    cleaned: list[bool] = []

    async def fake_probe(tv_host, **kwargs):
        await kwargs["session"](connection)
        cleaned.append(True)
        return {"authenticated": True}

    monkeypatch.setattr(archive_root, "probe", fake_probe)

    async def exercise() -> None:
        lease = await archive_root.open_lease("192.0.2.9")
        connection.closed_event.set()
        await asyncio.sleep(0)
        await lease.close()
        assert cleaned == [True]

    asyncio.run(exercise())


def test_lease_reports_a_failed_probe(monkeypatch) -> None:
    from samsung_tv_root import archive_root

    async def fake_probe(tv_host, **kwargs):
        raise archive_root.ArchiveRootError("no authenticated root callback")

    monkeypatch.setattr(archive_root, "probe", fake_probe)

    with pytest.raises(archive_root.ArchiveRootError, match="no authenticated"):
        asyncio.run(archive_root.open_lease("192.0.2.9"))


def test_lease_swallows_cleanup_failures(monkeypatch) -> None:
    from samsung_tv_root import archive_root

    connection = FakeConnection()

    async def fake_probe(tv_host, **kwargs):
        await kwargs["session"](connection)
        raise archive_root.ArchiveRootError("cleanup checks failed")

    monkeypatch.setattr(archive_root, "probe", fake_probe)

    async def exercise() -> None:
        lease = await archive_root.open_lease("192.0.2.9")
        await lease.close()

    asyncio.run(exercise())
