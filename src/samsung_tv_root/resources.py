from __future__ import annotations

import os
import sys
from pathlib import Path


PAYLOAD_FILES = {
    "common": (
        "SamsungTvArchiveRoot.dll",
        "SamsungTvArchiveRoot.runtimeconfig.json",
        "SamsungTvRootAgent.dll",
        "SamsungTvRootAgent.runtimeconfig.json",
    ),
    "common31": (
        "SamsungTvArchiveRoot.dll",
        "SamsungTvRootAgent.dll",
    ),
    "qn90b": (
        "FdetProbe.dll",
        "FdetProbe.runtimeconfig.json",
        "SamsungTvRootAgent.dll",
        "SamsungTvRootAgent.runtimeconfig.json",
        "SamsungTvRemoteInputAgent.dll",
        "SamsungTvRemoteInputAgent.runtimeconfig.json",
        "SamsungTvEventAgent.dll",
        "SamsungTvEventAgent.runtimeconfig.json",
        "Qn90bSourceControl.dll",
        "Qn90bSourceControl.runtimeconfig.json",
        "Qn90bDisplayControl.dll",
        "Qn90bDisplayControl.runtimeconfig.json",
    ),
    "qn90f": (
        "MaliPhysicalProbe.dll",
        "MaliPhysicalProbe.runtimeconfig.json",
        "SamsungTvRootAgent.dll",
        "SamsungTvRootAgent.runtimeconfig.json",
        "SamsungTvRemoteInputAgent.dll",
        "SamsungTvRemoteInputAgent.runtimeconfig.json",
        "SamsungTvEventAgent.dll",
        "SamsungTvEventAgent.runtimeconfig.json",
        "Qn90fSourceControl.dll",
        "Qn90fSourceControl.runtimeconfig.json",
        "Qn90fDisplayControl.dll",
        "Qn90fDisplayControl.runtimeconfig.json",
        "Qn90fScreenAnalysisDump.dll",
        "Qn90fScreenAnalysisDump.runtimeconfig.json",
        "Qn90fEflTextOverlayProbe.dll",
        "Qn90fEflTextOverlayProbe.runtimeconfig.json",
    ),
}

# The QN90B payloads are built twice: .NET 6 for TVs that ship it, and
# netcoreapp3.1 for firmware whose only runtime is 3.1.
PAYLOAD_FILES["qn90b31"] = PAYLOAD_FILES["qn90b"]


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def payload_directory(model: str) -> Path:
    if model not in PAYLOAD_FILES:
        raise ValueError(f"unknown TV payload profile: {model}")

    configured = os.environ.get(f"SAMSUNG_TV_ROOT_{model.upper()}_PAYLOAD_DIRECTORY")
    if configured:
        return Path(configured).expanduser().resolve()

    if is_frozen():
        return Path(vars(sys)["_MEIPASS"]) / "payloads" / model

    package_payloads = Path(__file__).resolve().parent / "payloads" / model
    if package_payloads.is_dir():
        return package_payloads

    repository_root = Path(__file__).resolve().parents[2]
    return repository_root / "payloads" / model / "out"


def missing_payloads(model: str, directory: Path | None = None) -> tuple[str, ...]:
    payloads = directory or payload_directory(model)
    return tuple(
        name for name in PAYLOAD_FILES[model] if not (payloads / name).is_file()
    )


PAYLOAD_RUNTIMES = ("auto", "6.0", "3.1")


def qn90b_payload_profile(runtime: str | None, requested: str = "auto") -> str:
    """Pick the QN90B payload build for the TV's runtime or an explicit choice."""
    if requested not in PAYLOAD_RUNTIMES:
        raise ValueError(f"unsupported payload runtime: {requested}")
    if requested == "3.1":
        return "qn90b31"
    if requested == "6.0":
        return "qn90b"
    return "qn90b31" if runtime == "3.1" else "qn90b"
