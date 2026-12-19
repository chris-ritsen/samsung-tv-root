# GU65CU7199UXZG archive-root evidence

Sanitized JSON outputs from an unmodified v0.0.13 `archive-root` test on
`GU65CU7199UXZG` (CU7199), firmware `T-KSU2ECDEUC-REL-202408210103`,
Tizen 7.0.0, Linux 5.4.77 `armv7l`.

- `probe.json` — `archive-root probe <tv-ip>` result
- `root-proof.json` — `archive-root root <tv-ip> --command '...'` result

Sanitization: the `host` field (the TV's LAN address) was removed. No serial,
DUID, account identifier or key material is present. The tool's JSON `model`
field is `null`; the model name was read from the TV.

See [the report](../GU65CU7199_REPORT.md) and the compatibility row in
[`docs/user/COMPATIBILITY.md`](../../../user/COMPATIBILITY.md).
