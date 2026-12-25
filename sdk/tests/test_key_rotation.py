"""Moving a runs directory from Ed25519 to ML-DSA-65 without breaking its evidence.

`air-blackbox keys rotate` replaces the key and logs a handover signed by both
the old and the new key. What must hold afterwards: new receipts are ML-DSA-65,
evidence bundles that mix old and new receipts still verify, a fingerprint
pinned before the rotation is carried forward by the handover, and nothing
else can borrow that path. Tenants and records here are fictional.
"""

import glob
import io
import json
import os
import stat

import pytest
from click.testing import CliRunner

from air_blackbox.export.air_evidence import RECEIPT_KEY_FILE, signer_for
from air_blackbox.gate.receipt import HAS_MLDSA65
from air_blackbox.keys import (
    KeyRotationError,
    key_dirs,
    key_status,
    read_rotations,
    rotate_to_mldsa,
    verify_rotation,
)

pqc = pytest.mark.skipif(
    not HAS_MLDSA65, reason="no ML-DSA-65 provider installed (pqc extra)")


def _legacy_ed25519_dir(path):
    """A runs directory as an install from before ML-DSA wrote it: a bare-hex
    Ed25519 seed."""
    pytest.importorskip("cryptography")
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, RECEIPT_KEY_FILE), "w") as f:
        f.write(os.urandom(32).hex())
    return str(path)


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


# ---- the rotation itself ----------------------------------------------------

def test_without_mldsa_nothing_changes(tmp_path, monkeypatch):
    from air_blackbox.gate import receipt
    d = _legacy_ed25519_dir(tmp_path)
    before = open(os.path.join(d, RECEIPT_KEY_FILE)).read()
    monkeypatch.setattr(receipt, "HAS_MLDSA65", False)
    with pytest.raises(KeyRotationError, match=r"air-blackbox\[pqc\]"):
        rotate_to_mldsa(d)
    assert open(os.path.join(d, RECEIPT_KEY_FILE)).read() == before
    assert sorted(os.listdir(d)) == [RECEIPT_KEY_FILE]


@pqc
def test_the_handover_is_signed_by_both_keys_and_the_old_key_is_kept(tmp_path):
    d = _legacy_ed25519_dir(tmp_path)
    old_seed = open(os.path.join(d, RECEIPT_KEY_FILE)).read()
    old = key_status(d)
    assert old.algorithm == "ed25519"

    record = rotate_to_mldsa(d, reason="post-quantum migration")

    ok, problems = verify_rotation(record)
    assert ok, problems
    st = record["statement"]
    assert st["from"]["fingerprint"] == old.fingerprint
    assert st["to"]["algorithm"] == "ML-DSA-65"
    assert st["reason"] == "post-quantum migration"
    # The new key signs from now on, and is the one the handover names.
    new = key_status(d)
    assert new.algorithm == "ML-DSA-65" and new.fingerprint == st["to"]["fingerprint"]
    signer = signer_for(d)
    assert signer.method == "ML-DSA-65"
    assert signer.public_key_hex == st["to"]["public_key"]
    # The old key is archived, private, and unchanged.
    retired, = glob.glob(os.path.join(d, RECEIPT_KEY_FILE + ".retired-*"))
    assert open(retired).read() == old_seed
    assert _mode(retired) == 0o600 and _mode(os.path.join(d, RECEIPT_KEY_FILE)) == 0o600
    assert read_rotations(d) == [json.loads(json.dumps(record))]


@pqc
def test_a_second_rotation_or_a_missing_key_changes_nothing(tmp_path):
    d = _legacy_ed25519_dir(tmp_path / "t")
    rotate_to_mldsa(d)
    files = sorted(os.listdir(d))
    with pytest.raises(KeyRotationError, match="already signs with ML-DSA-65"):
        rotate_to_mldsa(d)
    assert sorted(os.listdir(d)) == files
    with pytest.raises(KeyRotationError, match="no signing key"):
        rotate_to_mldsa(str(tmp_path / "empty"))


@pqc
def test_a_rotation_interrupted_before_the_key_was_replaced_can_be_redone(tmp_path):
    d = _legacy_ed25519_dir(tmp_path)
    key_file = os.path.join(d, RECEIPT_KEY_FILE)
    old_seed = open(key_file).read()
    rotate_to_mldsa(d)
    with open(key_file, "w") as f:  # as if it stopped right before the last step
        f.write(old_seed)

    record = rotate_to_mldsa(d)

    assert read_rotations(d) == [record]
    assert record["statement"]["to"]["fingerprint"] == key_status(d).fingerprint


@pqc
def test_an_altered_handover_fails(tmp_path):
    from air_blackbox.gate.receipt import ReceiptSigner

    record = rotate_to_mldsa(_legacy_ed25519_dir(tmp_path))

    changed = json.loads(json.dumps(record))
    changed["statement"]["reason"] = "something else"
    ok, problems = verify_rotation(changed)
    assert not ok and len(problems) == 2          # both signatures break

    # Pointing the handover at another key: its fingerprint and both
    # signatures no longer match.
    other = ReceiptSigner()
    changed = json.loads(json.dumps(record))
    changed["statement"]["to"]["public_key"] = other.public_key_hex
    ok, problems = verify_rotation(changed)
    assert not ok and any("fingerprint" in p for p in problems)

    ok, problems = verify_rotation({"statement": {}})
    assert not ok and "malformed" in problems[0]


@pqc
def test_tree_finds_the_root_and_each_tenant(tmp_path):
    _legacy_ed25519_dir(tmp_path)
    _legacy_ed25519_dir(tmp_path / "acme")
    (tmp_path / "attachments").mkdir()
    assert key_dirs(str(tmp_path)) == [str(tmp_path), str(tmp_path / "acme")]


# ---- end to end on the hosted server ------------------------------------------

def _fresh_srv(tmp_path, monkeypatch):
    srv = pytest.importorskip("air_blackbox.mcp_server")
    monkeypatch.setattr(srv, "_covenant", None)
    monkeypatch.setattr(srv, "RUNS_DIR", str(tmp_path))
    srv._chains.clear()
    srv._signers.clear()
    return srv


def _export(srv, tmp_path):
    before = set(glob.glob(str(tmp_path / "**" / "*.air-evidence"), recursive=True))
    out = srv.export_evidence()
    new = set(glob.glob(str(tmp_path / "**" / "*.air-evidence"), recursive=True)) - before
    assert len(new) == 1, out
    return new.pop()


def _verify(path, **kw):
    from air_blackbox.evidence_verify import verify_bundle
    return verify_bundle(path, hmac_key=os.environ.get("TRUST_SIGNING_KEY"),
                         out=io.StringIO(), **kw)


@pqc
def test_a_rotated_tenant_still_exports_evidence_that_verifies(tmp_path, monkeypatch):
    from air_blackbox.cli import main

    srv = _fresh_srv(tmp_path, monkeypatch)
    _legacy_ed25519_dir(tmp_path)               # the hosted root tenant, _local
    _legacy_ed25519_dir(tmp_path / "acme")      # and another tenant beside it
    srv.record_action("read_profile", detail="candidate A")
    srv.record_action("draft_message", detail="hello")
    before = _verify(_export(srv, tmp_path))
    old_fp = before["fingerprint"]
    assert old_fp.startswith("ed25519:")

    runner = CliRunner()
    result = runner.invoke(main, ["keys", "rotate", str(tmp_path), "--tree", "--yes",
                                  "--reason", "post-quantum migration"])
    assert result.exit_code == 0, result.output
    assert sum(ln.strip().startswith("rotated ") for ln in result.output.splitlines()) == 2
    assert key_status(str(tmp_path / "acme")).algorithm == "ML-DSA-65"

    srv._signers.clear()                      # the server restarts
    srv.record_action("send_message", detail="hello")

    summary = _verify(_export(srv, tmp_path))
    assert summary["records"] == 3 and summary["receipts_checked"] == 3
    assert summary["fingerprint"].startswith("ML-DSA-65:")
    assert summary["key_rotations"] == 1
    # A verifier who pinned the old key is carried to the new one.
    pinned = _verify(_export(srv, tmp_path), expect_key=old_fp)
    assert pinned["signer_pinned"]

    result = runner.invoke(main, ["keys", "verify-rotation", str(tmp_path),
                                  "--from-key", old_fp])
    assert result.exit_code == 0, result.output
    assert summary["fingerprint"] in result.output.replace("\n", "")

    result = runner.invoke(main, ["keys", "status", str(tmp_path), "--tree"])
    assert result.exit_code == 0, result.output
    assert "ML-DSA-65" in result.output and "ed25519" not in result.output


@pqc
def test_the_handover_does_not_vouch_for_other_keys(tmp_path, monkeypatch):
    from air_blackbox.evidence_verify import VerificationFailure
    from air_blackbox.gate.receipt import ActionReceipt, ReceiptSigner, hash_payload

    srv = _fresh_srv(tmp_path, monkeypatch)
    _legacy_ed25519_dir(tmp_path)
    srv.record_action("read_profile", detail="candidate A")
    rotate_to_mldsa(str(tmp_path))
    srv._signers.clear()
    srv.record_action("draft_message", detail="hello")

    # A pin no handover starts from is still refused.
    stranger = ReceiptSigner(private_key=os.urandom(32))
    with pytest.raises(VerificationFailure, match="signer mismatch"):
        _verify(_export(srv, tmp_path),
                expect_key=f"ed25519:{stranger.public_key_hex}")

    # A receipt signed by a key the handover never named still fails. The
    # bundle is built directly so the chain is otherwise sound and the
    # receipt check is what catches it.
    from air_blackbox.export.evidence_bundle import generate_evidence_bundle_v1
    from air_blackbox.replay.engine import ReplayEngine

    engine = ReplayEngine(runs_dir=str(tmp_path))
    engine.load()
    records = [dict(r) for r in engine._raw_records]
    forged = ActionReceipt(agent_id="screener", action_name="read_profile",
                           payload_hash=hash_payload({"candidate": "fictional"}),
                           decision="permit", authorized=True)
    stranger.sign_authorization(forged)
    records[0]["receipt"] = forged.to_dict()
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    path, _ = generate_evidence_bundle_v1(
        chain_entries=records, tenant="_local", signer=signer_for(str(tmp_path)),
        chain_verification={"intact": True, "fully_intact": True},
        key_rotations=read_rotations(str(tmp_path)), output_dir=str(out_dir))
    with pytest.raises(VerificationFailure, match="other than the bundle's signing key"):
        _verify(path)


@pqc
def test_a_handover_lends_nothing_to_an_hmac_signed_manifest(tmp_path, monkeypatch):
    """Someone holding the chain's HMAC key (which is what --key is) but not
    the tenant's signing key re-signs a genuine rotated bundle's manifest with
    HMAC. The bundled public key and handover are still genuine, but neither
    signed this manifest, so the old pin must not carry forward."""
    import hashlib
    import hmac
    import zipfile

    from air_blackbox.evidence_verify import VerificationFailure
    from air_blackbox.export.evidence_bundle import canonical_manifest_bytes

    chain_key = "fictional-chain-key"
    monkeypatch.setenv("TRUST_SIGNING_KEY", chain_key)
    srv = _fresh_srv(tmp_path, monkeypatch)
    _legacy_ed25519_dir(tmp_path)
    old_fp = key_status(str(tmp_path)).fingerprint
    srv.record_action("read_profile", detail="candidate A")
    rotate_to_mldsa(str(tmp_path))
    srv._signers.clear()
    srv.record_action("draft_message", detail="hello")
    genuine = _export(srv, tmp_path)

    with zipfile.ZipFile(genuine) as zf:
        members = {n: zf.read(n) for n in zf.namelist()}
    manifest = json.loads(members["manifest.json"])
    digest = hashlib.sha256(canonical_manifest_bytes(manifest)).hexdigest()
    manifest["signature"] = {"alg": "hmac-sha256", "signed_digest": digest,
                             "value": hmac.new(chain_key.encode(), bytes.fromhex(digest),
                                               hashlib.sha256).hexdigest()}
    members["manifest.json"] = json.dumps(manifest).encode()
    forged = tmp_path / "forged.air-evidence"
    with zipfile.ZipFile(forged, "w") as zf:
        for name, blob in members.items():
            zf.writestr(name, blob)

    from air_blackbox.evidence_verify import verify_bundle
    with pytest.raises(VerificationFailure, match="hmac-sha256-signed"):
        verify_bundle(str(forged), hmac_key=chain_key, expect_key=old_fp, out=io.StringIO())


@pqc
def test_verify_rotation_refuses_a_broken_trail(tmp_path):
    from air_blackbox.cli import main

    d = _legacy_ed25519_dir(tmp_path)
    old_fp = key_status(d).fingerprint
    rotate_to_mldsa(d)
    runner = CliRunner()

    result = runner.invoke(main, ["keys", "verify-rotation", d, "--from-key", "ed25519:0000"])
    assert result.exit_code == 1 and "not the pinned" in result.output

    # The key signing now is not the one the handover handed to.
    _legacy_ed25519_dir(tmp_path)
    result = runner.invoke(main, ["keys", "verify-rotation", d, "--from-key", old_fp])
    assert result.exit_code == 1 and "signing here now" in result.output

    result = runner.invoke(main, ["keys", "verify-rotation", str(tmp_path / "nowhere")])
    assert result.exit_code == 1


@pqc
def test_the_connector_accepts_receipts_from_before_a_rotation(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from air_blackbox import mcp_server
    d = _legacy_ed25519_dir(tmp_path)
    monkeypatch.setattr(mcp_server, "RUNS_DIR", d)
    monkeypatch.setattr(mcp_server, "_signers", {})
    monkeypatch.setattr(mcp_server, "_chains", {})
    mcp_server.record_action("before")
    rotate_to_mldsa(d)
    mcp_server._signers.clear()  # the restart the rotation asks for
    mcp_server.record_action("after")
    assert mcp_server.verify_receipts().startswith("ALL RECEIPTS VALID: 2/2")

    os.remove(os.path.join(d, "key-rotations.jsonl"))
    assert mcp_server.verify_receipts().startswith("RECEIPT FAILURE")
