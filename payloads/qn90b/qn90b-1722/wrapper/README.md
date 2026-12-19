# QN90B 1722 cold-boot wrapper source

Sanitized app wrapper around the QN90B 1722 `/dev/lwipc` kernel root chain.
It is the source reference for the verified development-signed probe app
`ProbeApp-072-signed.tpk` (manifest 0.2.70, package
`org.tvroot1722.probe3`) on `QN55QN90BAFXZA`, firmware
`T-PTMAKUC-REL-202611061542`, Tizen 6.5.0, Linux 5.4.77.

This is source-only research material, not an installer, a public CLI route,
or a supported product. Every kernel address and the heap-groom timing in the
linked chain are tied to that exact build; do not run it on another model or
firmware.

## What this wrapper does

- Starts a diagnostic control port on TCP 45734 with `ping`, `bootstatus`,
  `bootreset`, `boottrigger`, and the other read-only/diagnostic commands
  in `ProbeApp.cs`.
- Starts the cold-boot bootstrap after `OnCreate()` UI setup completes.
- Checks `/proc/version` for Linux 5.4.77 and uses a persisted boot guard
  (`pending`, `success`, `halted`, `unsupported`) so a failed or hung
  attempt cannot boot-loop. Automatic attempts wait for `/proc/uptime >= 25 s`
  (+1 s) and retry a non-root return up to three times in the same boot.
- Calls the verified `RootExploitRop` chain from
  [`../RootExploitRop.cs`](../RootExploitRop.cs), stores its markers and
  proof under the app data directory, and records `root_boot_proof.txt`.
- On success starts the token-gated root service on TCP 45736. The token is
  generated on the device and stored in app data; it is not in this source.
  Commands include `ping`, `status`, `rootproof`, `sysread`,
  `writefile`, `chmod`, `delpath`, `sync`, `vconflist`,
  `vconfbaseline`, `vconfset`, `vconfrestore`, and `reboot`.
- `delpath` is restricted to `/home/owner/share/tmp/sdk_tools/`; issue
  `sync` before `reboot` when filesystem changes must persist.
- Persistence uses the vconf keys `db/appfw/is_root_cold_boot=1` and
  `db/appfw/home_appid=org.tvroot1722.probe3` (original
  `com.samsung.tv.csfs`). Rollback is `vconfrestore` from the saved
  baseline, or restoring the original keys and uninstalling the app.

## Sanitization and build

Compared with the verified scratch build:

- The hardcoded controller address was removed from the startup report
  forwarder; set `QN90B_REPORT_HOST` on the device to opt in to sending the
  startup report to port 45731.
- Experimental diagnostic commands that lived in the unpublished development
  `Exploit.cs` were removed. The remaining `exploitrop` command and the
  bootstrap call the sanitized standalone `RootExploitRop` source in
  [`../RootExploitRop.cs`](../RootExploitRop.cs).
- The local Windows framework and source paths in the project file were
  replaced by a relative `FdetProbe.cs` reference and a `TvFrameworkDir`
  property (or `TIZEN_FRAMEWORK_DIR` environment variable).

Build with the Tizen TV .NET framework assemblies (`Tizen.NUI.dll`,
`Tizen.dll`, `Tizen.Applications.Common.dll`, `Tizen.System.dll`) in a
directory of your choice:

```console
dotnet build payloads/qn90b/qn90b-1722/wrapper/ProbeApp.csproj --configuration Release -p:TvFrameworkDir=<framework-dir>
```

The project targets `netcoreapp3.1` (EOL warning expected). The manifest is
included as `tizen-manifest.xml`; the verified signing certificate, app icon,
and deployment tooling are not included. Build output is not tracked.

## Safety boundary

This wrapper is exact-build research code. It does not add a supported CLI or
archive-root/SDB route. The verified result and full method are in
[`docs/research-notes/QN90B_1722_LWIPC_ROOT.md`](../../../../docs/research-notes/QN90B_1722_LWIPC_ROOT.md).
