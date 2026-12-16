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
  `org.tvroot1722.probe3`)

This route does **not** use the SDB package-name injection
(`SVE-2025-50109`) or the `/dev/sdp_pqe_fdet` physical-memory handler. On
this build the probe app is installed with Developer Mode + SDB
(`sdb install <signed.tpk>`), then launched as `sdb shell 0 execute
org.tvroot1722.probe3`. The manifest needed Tizen profile `common` and
`<ui-application type="dotnet">`; a `tv` / `dotnet-inhouse` profile
installed but did not launch. The app runs as uid 5001, gid 100, with SMACK
label `User::Pkg::org.tvroot1722.probe3`.

## Payload source

The sanitized standalone payload and build recipe live in the owner's fork,
pinned at [`38f33c6`][payload]:

- [`RootExploitRop.cs`][rop] — the standalone C# extraction of the verified
  `RootExploitRopCmd` chain
- [`Qn90b1722Rop.csproj`][csproj]
- [`payload README`][payload-readme]

Build from the fork:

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

After one clean reboot the app auto-started as the cold-boot root app and
re-established a token-gated root service on TCP 45736 without any host
launch. A persisted guard requires Linux 5.4.77 and records boot_id /
pending / success / halted state so a failed attempt cannot boot-loop; the
non-root control port 45734 exposes `bootstatus`, `bootreset` and
`boottrigger`. The root service token is stored out of band in app data and
is not published.

**Tradeoff:** this replaces the TV home/root app with the probe app. Rollback
is the root service's `vconfrestore` from the saved baseline, or restoring
the original vconf keys and uninstalling the app. No rootfs, systemd or
bootloader edits were made. Only one clean reboot was verified; repeated
power cycles, standby behavior, and TV UI/remote/HDMI behavior with the home
app replaced remain unverified.

## Safety boundary

Everything here is exact-build specific: kernel addresses, the
`/dev/lwipc` frame layout, heap-groom timing and `cred` offsets are tied to
`T-PTMAKUC-REL-202611061542` / Linux 5.4.77. Do not run the payload on
another model or firmware build; a wrong address or write can crash or hang
the TV. Keep the stock app and vconf baseline available before trying it.

## Provenance

Reported and tested by **kninetimmy** on their QN55QN90BAFXZA, 2026-12-16.
The payload source and fuller reproduction notes are in the
[samsung-tv-root-untethered fork][fork]:

- [`payloads/qn90b/qn90b-1722/`][payload]
- [`docs/research-notes/QN90B_REPRODUCTION.md`][fork-note]
- PR history in the fork: [fork PR #50][fork-pr50] (payload source),
  [fork PR #51][fork-pr51] (prior-art and Buxton review)

[payload]: https://github.com/kninetimmy/samsung-tv-root-untethered/tree/38f33c6839e1512c1702c01703195ab5c7dd30fd/payloads/qn90b/qn90b-1722
[rop]: https://github.com/kninetimmy/samsung-tv-root-untethered/blob/38f33c6839e1512c1702c01703195ab5c7dd30fd/payloads/qn90b/qn90b-1722/RootExploitRop.cs
[csproj]: https://github.com/kninetimmy/samsung-tv-root-untethered/blob/38f33c6839e1512c1702c01703195ab5c7dd30fd/payloads/qn90b/qn90b-1722/Qn90b1722Rop.csproj
[payload-readme]: https://github.com/kninetimmy/samsung-tv-root-untethered/blob/38f33c6839e1512c1702c01703195ab5c7dd30fd/payloads/qn90b/qn90b-1722/README.md
[fork]: https://github.com/kninetimmy/samsung-tv-root-untethered
[fork-note]: https://github.com/kninetimmy/samsung-tv-root-untethered/blob/38f33c6839e1512c1702c01703195ab5c7dd30fd/docs/research-notes/QN90B_REPRODUCTION.md
[fork-pr50]: https://github.com/kninetimmy/samsung-tv-root-untethered/pull/50
[fork-pr51]: https://github.com/kninetimmy/samsung-tv-root-untethered/pull/51
