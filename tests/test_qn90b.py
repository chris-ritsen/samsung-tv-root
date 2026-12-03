import pytest

from samsung_tv_root.qn90b import Qn90bError, Qn90bRootEvidence


def test_qn90b_root_evidence_accepts_complete_root_identity() -> None:
    Qn90bRootEvidence(
        "uid_after=0\n"
        "euid_after=0\n"
        "gid_after=0\n"
        "egid_after=0\n"
        "exec_begin\n"
    ).validate()


def test_qn90b_root_evidence_rejects_incomplete_identity() -> None:
    with pytest.raises(Qn90bError, match="complete root identity"):
        Qn90bRootEvidence("uid_after=0\neuid_after=0\nexec_begin\n").validate()


def test_qn90b_root_evidence_requires_exact_identity_markers() -> None:
    output = (
        "uid_after=00\n"
        "euid_after=0\n"
        "gid_after=0\n"
        "egid_after=0\n"
        "exec_begin\n"
    )
    with pytest.raises(Qn90bError, match="uid_after=0"):
        Qn90bRootEvidence(output).validate()


def test_payload_profile_follows_the_tv_runtime() -> None:
    from samsung_tv_root.resources import qn90b_payload_profile

    assert qn90b_payload_profile("3.1") == "qn90b31"
    assert qn90b_payload_profile("6.0") == "qn90b"
    assert qn90b_payload_profile(None) == "qn90b"


def test_qn90b_payload_profiles_share_the_same_file_list() -> None:
    from samsung_tv_root.resources import PAYLOAD_FILES

    assert PAYLOAD_FILES["qn90b31"] == PAYLOAD_FILES["qn90b"]


def test_qn90b_root_uses_runtime_detection_by_default() -> None:
    from samsung_tv_root.cli import build_parser

    arguments = build_parser().parse_args(["qn90b", "root", "192.0.2.9"])

    assert arguments.payload_directory is None


def test_payload_profile_honours_an_explicit_choice() -> None:
    from samsung_tv_root.resources import qn90b_payload_profile

    assert qn90b_payload_profile("6.0", "3.1") == "qn90b31"
    assert qn90b_payload_profile("3.1", "6.0") == "qn90b"
    assert qn90b_payload_profile(None, "6.0") == "qn90b"
    assert qn90b_payload_profile("3.1", "auto") == "qn90b31"


def test_payload_runtime_rejects_unknown_choices() -> None:
    from samsung_tv_root.resources import qn90b_payload_profile

    with pytest.raises(ValueError, match="payload runtime"):
        qn90b_payload_profile("3.1", "2.0")


def test_payload_directory_falls_back_to_net6_when_detection_fails(monkeypatch) -> None:
    from samsung_tv_root import archive_root, qn90b

    class Client:
        def __init__(self, *arguments, **keywords) -> None:
            pass

        def connect(self) -> None:
            pass

    def fail(client):
        raise archive_root.ArchiveRootError("cannot read runtime")

    monkeypatch.setattr(qn90b, "SdbClient", Client)
    monkeypatch.setattr(archive_root, "dotnet_runtime", fail)

    directory = qn90b.payload_directory_for("192.0.2.9")

    assert directory.as_posix().endswith("payloads/qn90b/out")


def test_explicit_payload_runtime_skips_detection(monkeypatch) -> None:
    from samsung_tv_root import qn90b

    class Client:
        def __init__(self, *arguments, **keywords) -> None:
            raise AssertionError("detection must not run for an explicit choice")

    monkeypatch.setattr(qn90b, "SdbClient", Client)

    directory = qn90b.payload_directory_for("192.0.2.9", "3.1")

    assert directory.as_posix().endswith("payloads/qn90b31/out")


def test_cli_payload_runtime_flag() -> None:
    from samsung_tv_root.cli import build_parser

    arguments = build_parser().parse_args(
        ["qn90b", "root", "192.0.2.9", "--payload-runtime", "3.1"]
    )
    assert arguments.payload_runtime == "3.1"

    default = build_parser().parse_args(["qn90b", "root", "192.0.2.9"])
    assert default.payload_runtime == "auto"
