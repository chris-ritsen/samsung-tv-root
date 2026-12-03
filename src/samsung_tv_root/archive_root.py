"""SDK archive launcher root route for owner-authorized TVs."""

from __future__ import annotations

import asyncio
import contextlib
import io
import ipaddress
import json
import logging
import os
import re
import secrets
import shlex
import socket
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .resources import payload_directory
from .root_agent import (
    RootAgentConnection,
    RootAgentServer,
    generate_secret,
    write_secret,
)
from .sdb import CaptureResult, SdbClient, SdbError, find_sdb, route_callback_host
from .terminal import relay_socket


STAGING_ROOT = PurePosixPath("/home/owner/share/tmp/sdk_tools")
ON_DEMAND = STAGING_ROOT / "on-demand"
PAYLOAD_FILES = (
    "SamsungTvArchiveRoot.dll",
    "SamsungTvRootAgent.dll",
)
RUNTIME_CONFIG_FILES = (
    "SamsungTvArchiveRoot.runtimeconfig.json",
    "SamsungTvRootAgent.runtimeconfig.json",
)
SYSTEM_HASH_COMMAND = "sha256sum /etc/passwd /usr/share/sdbd/public.pem"
STOCK_SOCAT = PurePosixPath(
    "/opt/usr/apps/com.samsung.tizen.smartthings-hub/bin/socat"
)
ROOT_SHELL_EXEC = "EXEC:/bin/bash,pty,stderr,setsid,sigint,sane"
SHELL_CONNECT_TIMEOUT = 15.0
SessionHook = Callable[[RootAgentConnection], Awaitable[None]]


class ArchiveRootError(RuntimeError):
    pass


LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class TargetAssessment:
    capabilities: str
    original_hashes: str
    runtime: str
    runtime_source: str


def _capture(client: SdbClient, command: str, timeout: float = 15.0) -> str:
    result = client.capture(command, timeout=timeout)
    if "[exit:0]" not in result.output:
        raise ArchiveRootError(
            f"SDK command failed: {command}: {result.output.strip()}"
        )
    return result.output.split("\n[exit:0]", 1)[0].strip()


def _file_capabilities(line: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for names, flags in re.findall(
        r"(cap_[a-z0-9_]+(?:,cap_[a-z0-9_]+)*)[=+]([eip]+)", line
    ):
        for name in names.split(","):
            result[name] = flags
    return result


def dotnet_runtime(client: SdbClient) -> str:
    result = client.capture("/usr/bin/dotnet --list-runtimes")
    if "[exit:0]" in result.output:
        runtimes = result.output.split("\n[exit:0]", 1)[0]
        versions = [
            (int(match.group(1)), int(match.group(2)))
            for line in runtimes.splitlines()
            if (match := re.match(
                r"Microsoft\.NETCore\.App (\d+)\.(\d+)\.\d+\s+\[", line
            ))
        ]
    elif (
        "Unknown option --list-runtimes" in result.output
        and "[exit:255]" in result.output
    ):
        active = _capture(client, "readlink -f /usr/share/dotnet.tizen/netcoreapp")
        match = re.fullmatch(
            r"(\d+)\.(\d+)\.(\d+)", PurePosixPath(active).name
        )
        if match is None:
            raise ArchiveRootError(f"unexpected active .NET runtime path: {active}")
        _capture(
            client,
            "test -r /usr/share/dotnet.tizen/netcoreapp/libcoreclr.so && "
            "test -r /usr/share/dotnet.tizen/netcoreapp/System.Private.CoreLib.dll",
        )
        versions = [(int(match.group(1)), int(match.group(2)))]
    else:
        raise ArchiveRootError(
            f"SDK command failed: /usr/bin/dotnet --list-runtimes: "
            f"{result.output.strip()}"
        )
    if any(major >= 6 for major, _ in versions):
        return "6.0"
    if (3, 1) in versions:
        return "3.1"
    raise ArchiveRootError("no supported Microsoft.NETCore.App runtime (3.1 or 6+)")


def _check_target(client: SdbClient, runtime: str | None = None) -> TargetAssessment:
    if runtime is not None and runtime not in ("3.1", "6.0"):
        raise ArchiveRootError(f"unsupported explicit runtime: {runtime}")
    client.connect()
    client.require_device()
    client.require_shell_injection()
    capabilities = _capture(client, "getcap /usr/bin/dotnet /usr/sbin/sdbd-tarlauncher")
    lines = capabilities.splitlines()
    dotnet = next((line for line in lines if "/usr/bin/dotnet" in line), "")
    launcher = next(
        (line for line in lines if "/usr/sbin/sdbd-tarlauncher" in line), ""
    )
    dotnet_caps = _file_capabilities(dotnet)
    launcher_caps = _file_capabilities(launcher)
    if not all(
        "e" in dotnet_caps.get(name, "") for name in ("cap_setgid", "cap_sys_admin")
    ):
        presence = _capture(
            client,
            "if test -e /usr/bin/dotnet; then echo present; else echo missing; fi",
        )
        if presence == "missing":
            raise ArchiveRootError(
                "TV is missing /usr/bin/dotnet; archive-root requires Samsung's "
                "capability-bearing dotnet host. dotnet-launcher is not a "
                "supported substitute, and --runtime cannot replace the host"
            )
        raise ArchiveRootError("dotnet lacks effective SETGID/SYS_ADMIN capabilities")
    if not all(
        "e" in launcher_caps.get(name, "") for name in ("cap_setgid", "cap_setuid")
    ):
        raise ArchiveRootError(
            "sdbd-tarlauncher lacks effective SETUID/SETGID capabilities"
        )
    runtime_source = "explicit" if runtime is not None else "detected"
    runtime = runtime or dotnet_runtime(client)
    tar_options = _capture(client, "/usr/bin/tar --help | grep -- --to-command")
    if "--to-command" not in tar_options:
        raise ArchiveRootError("TV tar does not support --to-command")
    return TargetAssessment(
        capabilities, _capture(client, SYSTEM_HASH_COMMAND), runtime, runtime_source
    )


def _openssl(*arguments: str) -> None:
    environment = os.environ.copy()
    # PyInstaller's bundled libraries must not override the system OpenSSL binary.
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        original_path = environment.get("LD_LIBRARY_PATH_ORIG")
        if original_path is None:
            environment.pop("LD_LIBRARY_PATH", None)
        else:
            environment["LD_LIBRARY_PATH"] = original_path
    try:
        result = subprocess.run(
            ("openssl", *arguments),
            capture_output=True,
            text=True,
            check=False,
            env=environment,
        )
    except FileNotFoundError as error:
        raise ArchiveRootError(
            "OpenSSL was not found; install it on the host and put openssl on PATH"
        ) from error
    if result.returncode != 0:
        raise ArchiveRootError(
            f"openssl {arguments[0]} failed: {result.stderr.strip()}"
        )


def _prepare_artifacts(
    directory: Path,
    runtime: str,
    package: str,
    callback_host: str,
    callback_port: int,
    secret: bytes,
) -> None:
    staging = STAGING_ROOT / package
    private_key = directory / "private.pem"
    public_key = directory / "public.pem"
    archive = directory / f"{package}.tar.gz"
    signature = directory / f"{package}.tar.gz.signature"
    _openssl(
        "genpkey",
        "-algorithm",
        "RSA",
        "-pkeyopt",
        "rsa_keygen_bits:2048",
        "-out",
        str(private_key),
    )
    _openssl("pkey", "-in", str(private_key), "-pubout", "-out", str(public_key))
    (directory / "passwd").write_text(
        "owner:x:0:0:owner:/home/owner:/bin/sh\n", encoding="ascii", newline="\n"
    )
    runtime_version = "3.1.0" if runtime == "3.1" else "6.0.0"
    runtime_config = {
        "runtimeOptions": {
            "tfm": "netcoreapp3.1" if runtime == "3.1" else "net6.0",
            "rollForward": "Major" if runtime == "6.0" else "LatestPatch",
            "framework": {
                "name": "Microsoft.NETCore.App",
                "version": runtime_version,
            },
        }
    }
    for name in RUNTIME_CONFIG_FILES:
        (directory / name).write_text(
            json.dumps(runtime_config) + "\n", encoding="ascii"
        )
    write_secret(directory / "root-agent.token", secret)
    script = (
        "#!/bin/sh\n"
        f"exec /usr/bin/dotnet {staging}/SamsungTvRootAgent.dll "
        f"{callback_host} {callback_port} {staging}/root-agent.token {staging}\n"
    ).encode("ascii")
    with tarfile.open(archive, "w:gz") as output:
        member = tarfile.TarInfo("launch.sh")
        member.size = len(script)
        member.mode = 0o600
        member.mtime = 0
        output.addfile(member, io.BytesIO(script))
    _openssl(
        "dgst",
        "-sha256",
        "-sign",
        str(private_key),
        "-out",
        str(signature),
        str(archive),
    )
    _openssl(
        "dgst",
        "-sha256",
        "-verify",
        str(public_key),
        "-signature",
        str(signature),
        str(archive),
    )


def _stage(client: SdbClient, directory: Path, payloads: Path, package: str) -> None:
    staging = STAGING_ROOT / package
    _capture(client, f"/bin/mkdir -p {staging}")
    _capture(client, f"/bin/mkdir -p {ON_DEMAND}")
    for name in PAYLOAD_FILES:
        source = payloads / name
        if not source.is_file():
            raise ArchiveRootError(f"missing payload {source}")
        client.push(source, staging / name)
    for name in RUNTIME_CONFIG_FILES:
        client.push(directory / name, staging / name)
    for name in ("public.pem", "passwd", "root-agent.token"):
        client.push(directory / name, staging / name)
    archive_name = f"{package}.tar.gz"
    client.push(directory / archive_name, ON_DEMAND / archive_name)
    client.push(
        directory / f"{archive_name}.signature",
        ON_DEMAND / f"{archive_name}.signature",
    )


def _cleanup(client: SdbClient, package: str) -> bool:
    staging = STAGING_ROOT / package
    archive = ON_DEMAND / f"{package}.tar.gz"
    signature = ON_DEMAND / f"{package}.tar.gz.signature"
    _capture(client, f"/bin/rm -rf {staging}")
    _capture(client, f"/bin/rm -f {archive}")
    _capture(client, f"/bin/rm -f {signature}")
    for path in (staging, archive, signature):
        if _capture(client, f"test ! -e {path} && echo absent") != "absent":
            return False
    return True


def build_shell_command(callback_host: str, callback_port: int) -> str:
    """Build the TV-side command that starts the root-shell pty."""
    if not 0 < callback_port < 65536:
        raise ValueError("root-shell callback port must be between 1 and 65535")
    ipaddress.IPv4Address(callback_host)
    endpoint = shlex.join(
        (
            str(STOCK_SOCAT),
            f"TCP:{callback_host}:{callback_port}",
            ROOT_SHELL_EXEC,
        )
    )
    # Run the pty in the foreground so the launcher keeps the app alive for the
    # whole session; sdb is blocked while it runs, so cleanup and verification
    # happen after the shell exits.
    return f"cd / && {endpoint}"


async def probe(
    tv_host: str,
    *,
    model: str | None = None,
    runtime: str | None = None,
    callback_host: str | None = None,
    bind_host: str | None = None,
    sdb_timeout: float = 15.0,
    accept_timeout: float = 30.0,
    command_timeout: float = 45.0,
    commands: tuple[str, ...] = (),
    payloads: Path | None = None,
    session: SessionHook | None = None,
) -> dict[str, object]:
    ipaddress.IPv4Address(tv_host)
    callback = callback_host or route_callback_host(tv_host)
    ipaddress.IPv4Address(callback)
    bind = bind_host or callback
    ipaddress.IPv4Address(bind)
    client = SdbClient(find_sdb(), tv_host, timeout=sdb_timeout)
    assessment = await asyncio.to_thread(_check_target, client, runtime)
    payloads = payloads or payload_directory(
        "common31" if assessment.runtime == "3.1" else "common"
    )
    for name in PAYLOAD_FILES:
        if not (payloads / name).is_file():
            build_target = (
                "common31-payload" if assessment.runtime == "3.1" else "common-payload"
            )
            raise ArchiveRootError(
                f"missing payload {payloads / name}; re-extract the release or "
                f"run 'make {build_target}' in the source checkout"
            )
    package = "archive-root-" + secrets.token_hex(8)
    staging_started = False
    launch_task: asyncio.Task[CaptureResult] | None = None
    server = RootAgentServer(bind, 0, tv_host, generate_secret(), require_root=True)
    await server.start()
    try:
        with tempfile.TemporaryDirectory(prefix="samsung-tv-archive-root-") as temp:
            directory = Path(temp)
            _prepare_artifacts(
                directory,
                assessment.runtime,
                package,
                callback,
                server.listening_port,
                server.secret,
            )
            staging_started = True
            await asyncio.to_thread(_stage, client, directory, payloads, package)
            command = (
                f"/usr/bin/dotnet {STAGING_ROOT / package}/SamsungTvArchiveRoot.dll "
                f"{package}"
            )
            launch_task = asyncio.create_task(
                asyncio.to_thread(
                    client.capture,
                    command,
                    callback_host=callback,
                    bind_host=bind,
                    timeout=accept_timeout + 20,
                )
            )
            try:
                connection = await server.accept(accept_timeout)
            except Exception as error:
                try:
                    log_result = await asyncio.to_thread(
                        client.capture,
                        f"/bin/cat {STAGING_ROOT / package}/launcher.log",
                        timeout=10,
                    )
                    log = log_result.output.strip()
                except SdbError as log_error:
                    log = f"unavailable: {log_error}"
                launch_output = "pending"
                if launch_task.done():
                    try:
                        launch_output = launch_task.result().output.strip()
                    except Exception as launch_error:
                        launch_output = str(launch_error)
                raise ArchiveRootError(
                    f"no authenticated root callback: {error}; "
                    f"launch output: {launch_output}; "
                    f"launcher log: {log}"
                ) from error
            try:
                identity = await connection.ping()
                evidence = {
                    "model": model,
                    "host": tv_host,
                    "runtime": assessment.runtime,
                    "runtime_source": assessment.runtime_source,
                    "authenticated": True,
                    "uid": identity.uid,
                    "euid": identity.euid,
                    "gid": identity.gid,
                    "egid": identity.egid,
                    "cap_eff": identity.effective_capabilities,
                    "smack": identity.smack_label.strip(),
                    "preflight_capabilities": assessment.capabilities,
                }
                if session is not None:
                    await session(connection)
                elif commands:
                    evidence["commands"] = []
                    for command_text in commands:
                        result = await connection.execute(command_text, command_timeout)
                        evidence["commands"].append(
                            {
                                "command": command_text,
                                "exit_code": result.exit_code,
                                "timed_out": result.timed_out,
                                "stdout": result.stdout,
                                "stderr": result.stderr,
                            }
                        )
            finally:
                await connection.shutdown()
            if launch_task is not None:
                launch_result = await asyncio.wait_for(launch_task, timeout=15)
                if "[exit:0]" not in launch_result.output:
                    raise ArchiveRootError(
                        "launcher exited unsuccessfully: "
                        + launch_result.output.strip()
                    )
            return evidence
    finally:
        primary_error = sys.exception()
        await server.close()
        if launch_task is not None and not launch_task.done():
            try:
                await asyncio.wait_for(launch_task, timeout=5)
            except Exception:
                pass
        cleaned = False
        if staging_started:
            try:
                cleaned = await asyncio.to_thread(_cleanup, client, package)
            except (ArchiveRootError, SdbError):
                pass
        try:
            final_hashes = await asyncio.to_thread(_capture, client, SYSTEM_HASH_COMMAND)
        except (ArchiveRootError, SdbError) as verification_error:
            detail = (
                "final system-file verification could not be completed: "
                f"{verification_error}; staging={STAGING_ROOT / package}"
            )
            if primary_error is not None:
                if not isinstance(primary_error, Exception):
                    raise primary_error from None
                raise ArchiveRootError(
                    f"{primary_error}; additionally, {detail}"
                ) from primary_error
            result = (
                "root callback authenticated"
                if "evidence" in locals()
                else "root attempt ended"
            )
            raise ArchiveRootError(f"{result}, but {detail}") from verification_error
        if "evidence" in locals():
            evidence["system_files_unchanged"] = (
                final_hashes == assessment.original_hashes
            )
            evidence["staging_cleaned"] = cleaned
            if not evidence["system_files_unchanged"] or not cleaned:
                detail = (
                    "root callback succeeded, but system-file or cleanup checks failed; "
                    f"staging={STAGING_ROOT / package}"
                )
                if primary_error is not None:
                    if not isinstance(primary_error, Exception):
                        raise primary_error
                    raise ArchiveRootError(
                        f"{primary_error}; additionally, {detail}"
                    ) from primary_error
                raise ArchiveRootError(detail)


async def shell(
    tv_host: str,
    *,
    model: str | None = None,
    runtime: str | None = None,
    callback_host: str | None = None,
    bind_host: str | None = None,
    sdb_timeout: float = 15.0,
    accept_timeout: float = 30.0,
    command_timeout: float = 300.0,
    payloads: Path | None = None,
) -> dict[str, object]:
    """Open an interactive root shell through the archive route.

    A TV-side socat pty dials a throwaway host listener while the archive
    session stays up. The session, and therefore the shell, ends when the shell
    exits or when ``command_timeout`` (the root-agent protocol caps it at 300
    seconds) expires; staging is cleaned up afterwards.
    """
    if not 0.1 <= command_timeout <= 300:
        raise ValueError("root-shell command timeout must be 0.1 to 300 seconds")
    ipaddress.IPv4Address(tv_host)
    callback = callback_host or route_callback_host(tv_host)
    bind = bind_host or callback
    ipaddress.IPv4Address(callback)
    ipaddress.IPv4Address(bind)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((bind, 0))
        listener.listen(1)
        listener.setblocking(False)
        port = int(listener.getsockname()[1])
        loop = asyncio.get_running_loop()
        command = build_shell_command(callback, port)

        async def session(connection: RootAgentConnection) -> None:
            execution = asyncio.create_task(
                connection.execute(command, command_timeout)
            )
            try:
                try:
                    shell_socket, address = await asyncio.wait_for(
                        loop.sock_accept(listener), SHELL_CONNECT_TIMEOUT
                    )
                except TimeoutError as error:
                    raise ArchiveRootError(
                        "root shell did not connect within "
                        f"{SHELL_CONNECT_TIMEOUT:g}s; the archive launcher may not "
                        "have started socat on the TV"
                    ) from error
                print(f"root shell: {address[0]}:{address[1]}", flush=True)
                shell_socket.setblocking(True)
                try:
                    await asyncio.to_thread(relay_socket, shell_socket)
                finally:
                    shell_socket.close()
                with contextlib.suppress(TimeoutError, ConnectionError, OSError):
                    await asyncio.wait_for(execution, 10.0)
            finally:
                if not execution.done():
                    execution.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await execution

        return await probe(
            tv_host,
            model=model,
            runtime=runtime,
            callback_host=callback,
            bind_host=bind,
            sdb_timeout=sdb_timeout,
            accept_timeout=accept_timeout,
            command_timeout=command_timeout,
            payloads=payloads,
            session=session,
        )


class ArchiveRootLease:
    """One long-lived archive-root session for the host controller."""

    def __init__(
        self,
        task: asyncio.Task[dict[str, object]],
        connection: RootAgentConnection,
        release: asyncio.Event,
    ) -> None:
        self.connection = connection
        self._task = task
        self._release = release

    async def shutdown(self) -> None:
        await self._finish()

    async def close(self) -> None:
        await self._finish()

    async def _finish(self) -> None:
        self._release.set()
        try:
            await self._task
        except (ArchiveRootError, SdbError) as error:
            LOG.warning("archive root session cleanup failed: %s", error)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOG.exception("archive root session ended unexpectedly")


async def open_lease(
    tv_host: str,
    *,
    model: str | None = None,
    runtime: str | None = None,
    callback_host: str | None = None,
    bind_host: str | None = None,
    sdb_timeout: float = 15.0,
    accept_timeout: float = 30.0,
    payloads: Path | None = None,
) -> ArchiveRootLease:
    """Open an archive-root session and keep it alive until the lease closes.

    The session is an ordinary ``probe`` run whose session hook holds the
    connection open, so the route's staging cleanup and system-file
    verification still run when the lease is released.
    """
    loop = asyncio.get_running_loop()
    ready: asyncio.Future[RootAgentConnection] = loop.create_future()
    release = asyncio.Event()

    async def session(connection: RootAgentConnection) -> None:
        if not ready.done():
            ready.set_result(connection)
        closed = asyncio.create_task(connection.wait_closed())
        released = asyncio.create_task(release.wait())
        try:
            await asyncio.wait(
                {closed, released}, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            for pending in (closed, released):
                pending.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await pending

    task = asyncio.create_task(
        probe(
            tv_host,
            model=model,
            runtime=runtime,
            callback_host=callback_host,
            bind_host=bind_host,
            sdb_timeout=sdb_timeout,
            accept_timeout=accept_timeout,
            payloads=payloads,
            session=session,
        )
    )
    try:
        done, _ = await asyncio.wait(
            {task, ready}, return_when=asyncio.FIRST_COMPLETED
        )
        if ready in done:
            return ArchiveRootLease(task, ready.result(), release)
        await task
    except BaseException:
        task.cancel()
        with contextlib.suppress(BaseException):
            await task
        raise
    raise ArchiveRootError("archive root session ended without a callback")
