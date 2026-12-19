# QN90B 1722 source-only kernel root proof

Source-only research payload for the verified kernel root chain on Samsung
`QN55QN90BAFXZA` (QN90B), firmware build
`T-PTMAKUC-REL-202611061542` (1722 firmware), Tizen 6.5.0, Linux 5.4.77,
.NET Core 3.1.3. Verified 2026-12-16.

This is not a shipped CLI payload, an `archive-root`/SDB route, or an
installer. It preserves the verified `RootExploitRopCmd` chain in standalone
console source so the research result can be built and inspected. See the
[QN90B 1722 `/dev/lwipc` root note](../../../docs/research-notes/QN90B_1722_LWIPC_ROOT.md)
for the full method, persistence details, boot guards, limits and rollback.

## Build and run

Build with the same .NET Core 3.1 target style as `FdetProbe.csproj`:

```console
dotnet build payloads/qn90b/qn90b-1722/Qn90b1722Rop.csproj --configuration Release
```

The build outputs `Qn90b1722Rop.dll` under `bin/Release/netcoreapp3.1/`.
Generated `bin/` and `obj/` output is not tracked. On the target, the
verified path runs this chain from the development-signed Tizen probe app
(`ProbeApp-068-signed.tpk`, manifest 0.2.66; cold-boot build
`ProbeApp-072-signed.tpk`, manifest 0.2.70), where the probe app's root
service/thread owns access to `/dev/lwipc`. The standalone source accepts:

```console
QN90B_DATA_DIR=/tmp/qn90b-1722 QN90B_TELEMETRY_HOST=<controller-address> QN90B_TELEMETRY_PORT=45735 /usr/share/dotnet.tizen/netcoreapp/dotnet Qn90b1722Rop.dll [dry]
```

- `QN90B_DATA_DIR` (or `--data-dir`) selects where marker, dry-run timing
  and root-proof files are written; the default is `/tmp/qn90b-1722`.
- `QN90B_TELEMETRY_HOST` (or `--telemetry-host`) is optional. When unset,
  watcher telemetry is not sent over the network.
- `QN90B_TELEMETRY_PORT` (or `--telemetry-port`) defaults to `45735`.
- `dry` runs the calibration/grooming path without the trigger ioctl.

## Verified result

The development-signed probe app reported `uid=0`, `euid=0`,
`CapPrm`/`CapEff` `0000003fffffffff`, opened `/etc/shadow` (`OPEN_OK`),
recorded all seven ROP markers `0xcafe0001`..`0xcafe0007`, and returned
`ioctl rc=0 err=0`.

## Safety and exact-build boundary

Every kernel address, the `/dev/lwipc` stack/ROP pivot and the heap-grooming
timing assumptions are tied to this exact build on
`T-PTMAKUC-REL-202611061542`. Do not run this source on another model,
firmware build or kernel version; it can crash or hang the TV. This is a
research/source-only artifact: it adds no public CLI support, does not use the
archive-root/SDB package-name route, and makes no claim for other builds. The
standalone source also does not install persistence; the verified vconf
persistence path and its rollback are documented in the research note.

## Cold-boot wrapper source

The sanitized app wrapper source for the verified cold-boot build
(`ProbeApp-072-signed.tpk`, manifest 0.2.70) is in
[`wrapper/`](wrapper/README.md). It starts the bootstrap after UI setup,
waits for `/proc/uptime >= 25 s`, retries up to three in-boot attempts,
enforces the Linux 5.4.77 and boot-loop guard, and runs the token-gated root
service with `sync` and restricted `delpath`. It links the `RootExploitRop`
chain above; the scratch controller address and unpublished diagnostic
commands were removed.

## Persistence summary and rollback

The working persistence path is separate from the exploit source. A
development-signed ui-app did not honor `on-boot="true"`, so the verified
route saves a vconf baseline in app data and sets
`db/appfw/is_root_cold_boot=1` (int32) and
`db/appfw/home_appid=org.tvroot1722.probe3` (string) through the root
service. After clean reboots the app auto-started as the cold-boot root app
and re-established the token-gated root service on port `45736` without a
host launch. Builds 0.2.68-0.2.70 fixed an early cold-boot startup race
(start bootstrap after UI setup, wait for uptime >= 25 s, up to three
same-boot attempts) and added root-service `sync` / restricted `delpath`;
eight consecutive clean software reboots auto-rooted.

Tradeoff: this replaces the TV's home/root app with ProbeApp (the original
`home_appid` was `com.samsung.tv.csfs`). Rollback is the root service's
`vconfrestore` from the saved baseline, or restoring the original vconf keys
and uninstalling the app. No rootfs, systemd or bootloader edits were made.
The exact trial/result baseline, boot guards, recovery ports and limits are in
the research note.
