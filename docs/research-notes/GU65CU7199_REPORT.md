# GU65CU7199UXZG (CU7199) archive-root report

Owner report of an unmodified v0.0.13 `archive-root` test on a retail TV. This
records root acquisition only; persistence, SSH/daemon installation, UEP
disable and package changes were separate downstream work and are not part of
this result.

| Field | Value |
| --- | --- |
| Model | `GU65CU7199UXZG` (Samsung CU7199 65", 2023 Crystal UHD) |
| Platform | `kantsu2e` (`23_KANTSU2E_UB`) |
| Firmware | `T-KSU2ECDEUC-REL-202408210103` |
| Tizen | 7.0.0 (`Tizen7/TV`) |
| Kernel | Linux `5.4.77` `armv7l` (4x Cortex-A53) |
| Runtime | .NET `6.0.9` under `/usr/bin/dotnet` |
| Host | macOS arm64, SDB 4.2.36 |
| Tool | `samsung-tv-root` v0.0.13 (`macos-arm64` release) |

The model name was read from the TV; the tool's JSON `model` field was `null`.
The firmware build and Tizen version came from the TV's `/etc/os-release`, and
the kernel/architecture from `uname -a`.

## Procedure

The public v0.0.13 macOS arm64 release was used without a host wrapper or
`--runtime` override. SDB was in Developer Mode on the local network.

```sh
sdb connect <tv-ip>:26101
samsung-tv-root --sdb <sdb> --output json archive-root probe <tv-ip>
samsung-tv-root --sdb <sdb> --output json archive-root root <tv-ip> \
  --command 'id; uname -a; cat /etc/os-release'
```

## Result

`archive-root probe` returned an authenticated root callback (`uid`,
`euid`, `gid` and `egid` all `0`). Sanitized raw output is in
[`evidence/gu65cu7199/probe.json`](evidence/gu65cu7199/probe.json) and
[`evidence/gu65cu7199/root-proof.json`](evidence/gu65cu7199/root-proof.json).
Key fields from the probe response (the TV's LAN address was removed):

```json
{
  "authenticated": true,
  "uid": 0,
  "euid": 0,
  "gid": 0,
  "egid": 0,
  "cap_eff": "0000003fffffffff",
  "runtime": "6.0",
  "runtime_source": "detected",
  "smack": "User",
  "system_files_unchanged": true,
  "staging_cleaned": true,
  "preflight_capabilities": "/usr/bin/dotnet = cap_setgid,cap_sys_admin+ei\n/usr/sbin/sdbd-tarlauncher = cap_setgid,cap_setuid+eip"
}
```

`archive-root root` returned `exit_code: 0`. Excerpt of its stdout:

```text
uid=0(owner) gid=0(root) ... context="User"
Linux Samsung 5.4.77 #1 SMP PREEMPT Wed Feb 14 11:24:26 UTC 2024 armv7l GNU/Linux
NAME=Tizen
VERSION="7.0.0 (Tizen7/TV)"
VERSION_ID=7.0.0
PRETTY_NAME="Tizen 7.0.0 (Tizen7/TV)"
BUILD_ID=T-KSU2ECDEUC-REL-202408210103
```

The `/usr/share/dotnet/shared/Microsoft.NETCore.App/` tree exposed symlinks for
2.0.0 through 3.1.3 pointing at `6.0.9`; the stock tool detected runtime 6.0
automatically.

## Scope and limitations

- No runtime-path fallback, direct-SDB wrapper, modified payloads or model
  profile were required.
- `system_files_unchanged: true` and `staging_cleaned: true` were reported by
  the probe.
- Root from the stock tool is volatile: each `archive-root` invocation re-runs
  the chain. Reboot persistence, UEP behavior and other modifications were
  tested separately by the owner and are not claimed here.
- Device identifiers, serial/DUID, keys and the TV's LAN address are omitted
  from the report and the files under [`evidence/gu65cu7199/`](evidence/gu65cu7199/README.md).
