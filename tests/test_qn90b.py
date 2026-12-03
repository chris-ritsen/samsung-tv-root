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
