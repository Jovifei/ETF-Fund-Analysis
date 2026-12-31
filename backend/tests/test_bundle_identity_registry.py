"""Approved producer identities: the ECS consumer expectation must be registered."""
import importlib.util
import json
from pathlib import Path

import pytest

from app.workspace import bundle_identity

ROOT = Path(__file__).resolve().parents[2]
CURRENT_CODE_SHA = "29fe6e3520d83cbd9a2b33e71cd86e21c16ef550"
PREVIOUS_CODE_SHA = "df340e3fbbc64dac7b5d9429dadeb1108ebf3604"
QUALIFIED_CODE_SHA = "8caa13af530a1d9b5e58593b2710fef073d6cf8b"
CURRENT_CONFIG_HASH = "9efe8845e2e26406de22b30b08d0697f3c52b979f6d3e06b7a1398bcca21285b"


def load_cli(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_registry_approves_the_validated_next_consumer_expectation():
    identities = bundle_identity.load_identities()
    assert bundle_identity.approved_identity(CURRENT_CODE_SHA, CURRENT_CONFIG_HASH) is not None
    assert identities[-1]["code_sha"] == QUALIFIED_CODE_SHA
    assert identities[-1]["config_hash"] == CURRENT_CONFIG_HASH


def test_unknown_identity_is_not_silently_approved():
    assert bundle_identity.approved_identity("f" * 40, CURRENT_CONFIG_HASH) is None
    assert bundle_identity.approved_identity(CURRENT_CODE_SHA, "0" * 64) is None


@pytest.mark.parametrize("mutate", [
    lambda data: data.update(registry_version="other-version"),
    lambda data: data.update(identities=[]),
    lambda data: data["identities"][0].update(code_sha="abc"),
    lambda data: data["identities"][0].update(config_hash="short"),
    lambda data: data["identities"].append(dict(data["identities"][0])),
])
def test_malformed_registry_is_rejected(mutate):
    data = json.loads((ROOT / "config" / "bundle_identity_registry.json").read_text(encoding="utf-8"))
    mutate(data)
    with pytest.raises(ValueError):
        bundle_identity.validate_registry(data)


def test_check_script_reports_unregistered_identity(tmp_path, capsys):
    cli = load_cli("check_bundle_identity")
    assert cli.main(["--code-sha", CURRENT_CODE_SHA, "--config-hash", CURRENT_CONFIG_HASH]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "approved"
    assert cli.main(["--code-sha", QUALIFIED_CODE_SHA, "--config-hash", CURRENT_CONFIG_HASH]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "approved"
    assert cli.main(["--code-sha", "f" * 40, "--config-hash", CURRENT_CONFIG_HASH]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "unregistered"


def test_previous_producer_remains_approved_for_controlled_rollback():
    assert bundle_identity.approved_identity(PREVIOUS_CODE_SHA, CURRENT_CONFIG_HASH) is not None
    assert bundle_identity.approved_identity("dcffa8ebac1027d174b213915ff78a7e51b99097",
        "041a12867ac3588be1c45588bfcff5de8b28d6667c3ab3a42b90d20f28deac61") is not None


def test_new_producer_candidate_has_isolated_evidence_and_current_is_retained():
    entry = bundle_identity.approved_identity(QUALIFIED_CODE_SHA, CURRENT_CONFIG_HASH)
    assert entry is not None
    assert entry["approved_at"] == "2026-12-03"
    assert entry["evidence_generation"] == 1796308102041
    assert entry["evidence_sha256"] == "a3df3b2d2ac0c7955f4e6dcc92652c9d407a8f502eec750c7f228fae9fff40f3"
    assert entry["evidence_ref"] == "docs/变更记录/ETF-20261203-09.md"
    assert bundle_identity.approved_identity(CURRENT_CODE_SHA, CURRENT_CONFIG_HASH) is not None
    assert bundle_identity.current_identity()["code_sha"] == QUALIFIED_CODE_SHA


def test_plan_checks_both_identities_and_hashes_exact_release_file(tmp_path, capsys):
    import hashlib

    cli = load_cli("check_bundle_identity")
    path = tmp_path / "reviewed.json"
    raw = bundle_identity.DEFAULT_REGISTRY.read_bytes()
    path.write_bytes(raw)
    args = ["--registry", str(path), "--code-sha", QUALIFIED_CODE_SHA, "--config-hash", CURRENT_CONFIG_HASH,
            "--rollback-code-sha", CURRENT_CODE_SHA, "--rollback-config-hash", CURRENT_CONFIG_HASH]
    assert cli.main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == {"status": "registry_matched", "registry_sha256": hashlib.sha256(raw).hexdigest(),
                      "target": [QUALIFIED_CODE_SHA, CURRENT_CONFIG_HASH],
                      "rollback": [CURRENT_CODE_SHA, CURRENT_CONFIG_HASH]}
    for index, value in [(3, "a" * 40), (9, "b" * 64), (7, "a" * 40)]:
        wrong = args.copy()
        wrong[index] = value
        assert cli.main(wrong) == 1
        assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    assert cli.main(args[:-2]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    for broken in [b"{", b'{"identities": [],' + raw.lstrip()[1:], b'{"registry_version":"invalid"}']:
        path.write_bytes(broken)
        assert cli.main(args) == 1
        assert json.loads(capsys.readouterr().out) == {"status": "blocked"}


@pytest.mark.parametrize("fault", ["duplicate", "nested", "oversized", "symlink"])
def test_single_identity_uses_the_same_strict_file_as_a_plan(tmp_path, capsys, fault):
    cli = load_cli("check_bundle_identity")
    path = tmp_path / "reviewed.json"
    raw = bundle_identity.DEFAULT_REGISTRY.read_bytes()
    if fault == "duplicate":
        raw = b'{"identities":[],' + raw.lstrip()[1:]
    if fault == "nested":
        raw = raw.replace(b'"code_sha":', b'"code_sha":"other","code_sha":', 1)
    if fault == "oversized":
        raw += b' ' * 262144
    if fault == "symlink":
        try:
            path.symlink_to(bundle_identity.DEFAULT_REGISTRY)
        except OSError:
            pytest.skip("symlinks unavailable")
    else:
        path.write_bytes(raw)
    with pytest.raises(ValueError):
        bundle_identity.load_identities(path)
    assert cli.main(["--registry", str(path), "--code-sha", QUALIFIED_CODE_SHA,
                     "--config-hash", CURRENT_CONFIG_HASH]) == 1
    assert json.loads(capsys.readouterr().out) == {"status": "blocked"}


def test_pinned_plan_rejects_reformatted_or_unreviewed_registry(tmp_path, capsys):
    import hashlib

    cli = load_cli("check_bundle_identity")
    path = tmp_path / "reviewed.json"
    raw = bundle_identity.DEFAULT_REGISTRY.read_bytes()
    path.write_bytes(raw)
    approved = hashlib.sha256(raw).hexdigest()
    args = ["--registry", str(path), "--code-sha", QUALIFIED_CODE_SHA, "--config-hash", CURRENT_CONFIG_HASH,
            "--rollback-code-sha", CURRENT_CODE_SHA, "--rollback-config-hash", CURRENT_CONFIG_HASH,
            "--registry-sha256", approved]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["registry_sha256"] == approved
    for wrong in ("", "0" * 64, approved.upper()):
        assert cli.main(args[:-1] + [wrong]) == 1
        assert json.loads(capsys.readouterr().out) == {"status": "blocked"}
    assert cli.main(args[:6] + args[-2:]) == 1
    assert json.loads(capsys.readouterr().out) == {"status": "blocked"}
    path.write_bytes(raw + b" ")
    assert cli.main(args) == 1
    assert json.loads(capsys.readouterr().out) == {"status": "blocked"}
