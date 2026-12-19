# QN90B 1722 build — `/dev/lwipc` kernel root

> **Research note:** This preserves a source-only root result reported by a TV
> owner (kninetimmy) on firmware build `T-PTMAKUC-REL-202611061542`. It is not
> a supported CLI/archive-root route or an end-user setup guide, and every
> kernel address below is tied to this exact build. Start with the
> [quick start](../../QUICKSTART.md) for supported tooling.

## Target

- Samsung `QN55QN90BAFXZA` (QN90B), 55-inch 2022 Neo QLED
- Firmware `T-PTMAKUC-REL-202611061542` (1722), Tizen 6.5.0
- Linux 5.4.77 armv7l, .NET Core 3.1.3
- Verified 2026-12-16 from a development-signed Tizen probe app
  (`ProbeApp-068-signed.tpk`, manifest 0.2.66, package
  `org.tvroot1722.probe3`); cold-boot follow-up verified 2026-12-17 on
  `ProbeApp-072-signed.tpk` (manifest 0.2.70)

This route does **not** use the SDB package-name injection
(`SVE-2025-50109`) or the `/dev/sdp_pqe_fdet` physical-memory handler. On
this build the probe app is installed with Developer Mode + SDB
(`sdb install <signed.tpk>`), then launched as `sdb shell 0 execute
org.tvroot1722.probe3`. The manifest needed Tizen profile `common` and
`<ui-application type="dotnet">`; a `tv` / `dotnet-inhouse` profile
installed but did not launch. The app runs as uid 5001, gid 100, with SMACK
label `User::Pkg::org.tvroot1722.probe3`.

## Payload source

The verified chain's sanitized standalone source is included in this
repository under [`payloads/qn90b/qn90b-1722/`](../../payloads/qn90b/qn90b-1722/):

- [`RootExploitRop.cs`](../../payloads/qn90b/qn90b-1722/RootExploitRop.cs) —
  the standalone C# extraction of the verified `RootExploitRopCmd` chain
- [`Qn90b1722Rop.csproj`](../../payloads/qn90b/qn90b-1722/Qn90b1722Rop.csproj)
- [`payload README`](../../payloads/qn90b/qn90b-1722/README.md)
- [`wrapper/`](../../payloads/qn90b/qn90b-1722/wrapper/README.md) - sanitized
  cold-boot wrapper source for ProbeApp-072 (manifest 0.2.70), linking the
  standalone chain

Build from the repository root:

```console
dotnet build payloads/qn90b/qn90b-1722/Qn90b1722Rop.csproj --configuration Release
```

This produces `Qn90b1722Rop.dll`. The verified chain ran inside the probe
app's root thread, which owns access to `/dev/lwipc` (0666 on this build);
the standalone source accepts:

```console
QN90B_DATA_DIR=/tmp/qn90b-1722 QN90B_TELEMETRY_HOST=<controller-address> QN90B_TELEMETRY_PORT=45735 /usr/share/dotnet.tizen/netcoreapp/dotnet Qn90b1722Rop.dll [dry]
```

`dry` runs calibration and grooming without the trigger ioctl. This is a
source-only research artifact, not an installer or public CLI route.

The sanitized app wrapper source for the verified cold-boot build
(`ProbeApp-072-signed.tpk`, manifest 0.2.70) is in
[`payloads/qn90b/qn90b-1722/wrapper/`](../../payloads/qn90b/qn90b-1722/wrapper/README.md).
It links the standalone chain and contains the cold-boot sequencing, boot
guard, root service and vconf commands. The scratch controller address and
unpublished diagnostic commands were removed; its project file takes the
Tizen TV framework directory from `TvFrameworkDir` or `TIZEN_FRAMEWORK_DIR`.

## Root chain

1. The `/dev/lwipc` ioctl (`0x40349601` or `0xc0349602`) takes an
   unbounded count and calls `strndup_user(ptr, 0x40)` for each entry,
   storing the returned kmalloc-64 pointer at `fp-0x60 + 4*i`. Unbounded
   slots 14..23 overwrite saved `r4..sl`, `fp`, `sp` and `pc`.
2. The probe grooms the kmalloc-64 heap with System V `msg_msg`:
   a 1000-message flush queue, a 320-message mod-32 timing calibration, then
   `msg2` plus 10 dummy messages in the FIFO receive. The overflow pivots
   through the freed message chunks into the ROP stack.
3. The ROP payload uses seven checkpoints/markers (`0xcafe0001`..`0xcafe0007`)
   and restores the real `pt_regs` before returning to the trigger ioctl
   (`rc=0 err=0`).
4. The credential patch is allocation-free and in place: it calls
   `get_task_cred` (`0xc004e8c0`) and `mmiocpy` (`0xc06a9440`), writing
   zero to the eight identity fields uid/gid/euid/egid/suid/sgid/fsuid/fsgid
   and `0xffffffff`/`0x3f` capability words into `cred+0x04..0x4f`. It
   does not use `prepare_kernel_cred` or `commit_creds`.
5. Earlier `prepare_kernel_cred`/`commit_creds` attempts stalled or hung.
   Those attempts were correlated with the watcher's `msync`/`fsync`
   path; removing sync from the watcher and sending telemetry first let the
   chain return cleanly. The exact cause of that stall beyond the observed
   watcher-sync correlation was not established.

## Verified result

`ProbeApp-068-signed.tpk` (manifest 0.2.66) returned:

- `uid=0`, `euid=0`
- `CapPrm`/`CapEff` = `0000003fffffffff`
- `/etc/shadow` open `OPEN_OK` (no shadow contents recorded)
- all seven ROP markers `0xcafe0001`..`0xcafe0007`
- trigger ioctl `rc=0`, `err=0`

## Persistence and rollback

The development-signed app's manifest `on-boot="true"` was ignored: the
package database stored `app_onboot=false` and `component_type=uiapp`. A
ghservice-style `tv/dotnet-inhouse` manifest experiment also failed to
launch. The working route uses the vconf fallback through the root service:

- before changing anything, save a vconf baseline in app data;
- set `db/appfw/is_root_cold_boot=1` (int32);
- set `db/appfw/home_appid=org.tvroot1722.probe3` (string; original was
  `com.samsung.tv.csfs`).

After clean reboots the app auto-started as the cold-boot root app and
re-established a token-gated root service on TCP 45736 without any host
launch. A persisted guard requires Linux 5.4.77 and records boot_id /
pending / success / halted state so a failed attempt cannot boot-loop; the
non-root control port 45734 exposes `bootstatus`, `bootreset` and
`boottrigger`. The root service token is stored out of band in app data and
is not published.

The first cold boots after the old `com.samsung.tv.ghservice` boot manager was
disabled exposed a startup race: the bootstrap ran 2 s into `OnCreate()`
while UI setup and early boot activity were still active, and the heap-groom
timing calibration could fail or hang. Builds 0.2.68-0.2.70 start the
bootstrap only after UI setup completes, wait until `/proc/uptime` is at
least 25 s, and retry a non-root return up to three times within the boot.
0.2.70 also adds root-service `sync` and a restricted `delpath` command;
call `sync` before `reboot` when filesystem changes must persist. Eight
consecutive clean software reboots auto-rooted without a host launch (four on
0.2.68, three on 0.2.69, one on 0.2.70), each with a new boot_id,
`state=success`, `uid=0` with full capabilities, and `shadow=OPEN_OK`
about 29-30 s after the reboot command.

**Tradeoff:** this replaces the TV home/root app with the probe app. Rollback
is the root service's `vconfrestore` from the saved baseline, or restoring
the original vconf keys and uninstalling the app. No rootfs, systemd or
bootloader edits were made. Eight clean software reboots are verified. The
owner reported on 2026-12-19 that standby/wake, repeated reboots, remote/HDMI
switching and daily TV UI with ProbeApp as home all work. Hardware power
cycles (full unplug) and unattended recovery from a halted guard remain
unverified; the halted guard is deliberately recovered through port 45734.

## Safety boundary

Everything here is exact-build specific: kernel addresses, the
`/dev/lwipc` frame layout, heap-groom timing and `cred` offsets are tied to
`T-PTMAKUC-REL-202611061542` / Linux 5.4.77. Do not run the payload on
another model or firmware build; a wrong address or write can crash or hang
the TV. Keep the stock app and vconf baseline available before trying it.

## Provenance

Reported and tested by **kninetimmy** on their QN55QN90BAFXZA, 2026-12-16;
cold-boot follow-up 2026-12-17. The payload source is included in this
repository; the fuller fork notes and history are in the
[samsung-tv-root-untethered fork][fork]:

- [`docs/research-notes/QN90B_REPRODUCTION.md`][fork-note]
- PR history in the fork: [fork PR #50][fork-pr50] (payload source),
  [fork PR #51][fork-pr51] (prior-art and Buxton review),
  [fork PR #52][fork-pr52] (README and cold-boot notes)

[fork]: https://github.com/kninetimmy/samsung-tv-root-untethered
[fork-note]: https://github.com/kninetimmy/samsung-tv-root-untethered/blob/master/docs/research-notes/QN90B_REPRODUCTION.md
[fork-pr50]: https://github.com/kninetimmy/samsung-tv-root-untethered/pull/50
[fork-pr51]: https://github.com/kninetimmy/samsung-tv-root-untethered/pull/51
[fork-pr52]: https://github.com/kninetimmy/samsung-tv-root-untethered/pull/52
