"""Signing-key rotation: move a runs directory from Ed25519 to ML-DSA-65.

An install keeps its Ed25519 identity forever by design (export/air_evidence.py
signer_for): switching silently would change the fingerprint an auditor pinned.
This module is the deliberate switch. It writes a handover statement naming
the old and the new public key, signed by BOTH keys, so anyone holding the old
fingerprint can confirm the new one came from the same owner. The old key is
archived, never deleted, and the new ML-DSA-65 key takes its place: every
receipt and bundle signed afterwards is post-quantum.

Records signed before the rotation keep their Ed25519 receipts. They stay
protected by the HMAC chain and the external timestamp anchors.
"""

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from air_blackbox.evidence_verify import _fingerprint
from air_blackbox.export.air_evidence import RECEIPT_KEY_FILE, load_signing_key

ROTATIONS_FILE = "key-rotations.jsonl"
STATEMENT_TYPE = "air-key-rotation"


class KeyRotationError(Exception):
    """The rotation could not be done; nothing was changed."""


@dataclass
class KeyStatus:
    runs_dir: str
    algorithm: Optional[str]      # "ed25519", "ML-DSA-65", or None (no key yet)
    fingerprint: Optional[str]


def _public_key_hex(loaded) -> str:
    alg, material = loaded
    if alg == "ML-DSA-65":
        return material[0].hex()
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(material).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def key_status(runs_dir: str) -> KeyStatus:
    """Which algorithm signs for this runs directory, and its fingerprint."""
    loaded = load_signing_key(os.path.join(runs_dir, RECEIPT_KEY_FILE))
    if loaded is None:
        return KeyStatus(runs_dir, None, None)
    return KeyStatus(runs_dir, loaded[0], _fingerprint(loaded[0], _public_key_hex(loaded)))


def key_dirs(root: str) -> list:
    """`root` and each direct subdirectory that holds a receipt key: the
    layout of the hosted server, one folder per tenant under AIR_RUNS_DIR."""
    dirs = [root] if os.path.isfile(os.path.join(root, RECEIPT_KEY_FILE)) else []
    try:
        names = sorted(os.listdir(root))
    except OSError as e:
        raise KeyRotationError(f"cannot list {root}: {e}") from e
    for name in names:
        sub = os.path.join(root, name)
        if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, RECEIPT_KEY_FILE)):
            dirs.append(sub)
    return dirs


def _statement_bytes(statement: dict) -> bytes:
    return json.dumps(statement, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _write_private(path: str, text: str) -> None:
    """Write a 0600 file atomically: a crash leaves the old file or the new
    one, never half of either."""
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def rotate_to_mldsa(runs_dir: str, reason: str = "",
                    now: Optional[datetime] = None) -> dict:
    """Replace the directory's Ed25519 key with a new ML-DSA-65 key.

    Returns the handover record that was appended to key-rotations.jsonl.
    Raises KeyRotationError, with nothing changed, if there is no key, the key
    is already ML-DSA-65, or ML-DSA-65 is not installed.
    """
    from air_blackbox.gate.receipt import HAS_MLDSA65, ReceiptSigner, mldsa_generate_keypair

    if not HAS_MLDSA65:
        raise KeyRotationError(
            "ML-DSA-65 is not installed here. Install it first: "
            "pip install 'air-blackbox[pqc]'")
    key_path = os.path.join(runs_dir, RECEIPT_KEY_FILE)
    loaded = load_signing_key(key_path)
    if loaded is None:
        raise KeyRotationError(
            f"no signing key in {runs_dir}. Nothing to rotate: with the pqc "
            "extra installed, a new directory starts on ML-DSA-65.")
    if loaded[0] == "ML-DSA-65":
        raise KeyRotationError(f"{runs_dir} already signs with ML-DSA-65.")

    old = ReceiptSigner(private_key=loaded[1])
    new_pub, new_secret = mldsa_generate_keypair()
    new = ReceiptSigner(mldsa_keypair=(new_pub, new_secret))
    when = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    statement = {
        "type": STATEMENT_TYPE,
        "version": 1,
        "from": {"algorithm": old.method, "public_key": old.public_key_hex,
                 "fingerprint": _fingerprint(old.method, old.public_key_hex)},
        "to": {"algorithm": new.method, "public_key": new.public_key_hex,
               "fingerprint": _fingerprint(new.method, new.public_key_hex)},
        "rotated_at": when,
        "reason": reason,
    }
    payload = _statement_bytes(statement)
    record = {"statement": statement,
              "signatures": {"from": old.sign(payload), "to": new.sign(payload)}}
    ok, problems = verify_rotation(record)
    if not ok:  # never write a handover that would not verify
        raise KeyRotationError("the handover did not verify: " + "; ".join(problems))

    # Order matters for a crash part-way: the old key is archived first and the
    # handover logged second, so the key file is only replaced once both are
    # on disk. A crash before the last step leaves the old key in charge.
    with open(key_path) as f:
        old_text = f.read()
    stamp = when.replace(":", "").replace("-", "")
    _write_private(os.path.join(runs_dir, f"{RECEIPT_KEY_FILE}.retired-{stamp}"), old_text)
    # A handover left by such a crash named a new key that was never installed,
    # so it is dropped here: keeping it would break the trail for good.
    log = [r for r in read_rotations(runs_dir)
           if r["statement"]["from"]["public_key"] != old.public_key_hex] + [record]
    _write_private(os.path.join(runs_dir, ROTATIONS_FILE),
                   "".join(json.dumps(r, sort_keys=True) + "\n" for r in log))
    _write_private(key_path, json.dumps({"algorithm": "ML-DSA-65",
                                         "public_key": new_pub.hex(),
                                         "secret_key": new_secret.hex()}))
    return record


def verify_rotation(record: dict) -> tuple:
    """Check a handover: both signatures, and that each fingerprint matches
    its public key. Returns (ok, problems)."""
    problems = []
    try:
        statement = record["statement"]
        sigs = record["signatures"]
        old, new = statement["from"], statement["to"]
        if statement.get("type") != STATEMENT_TYPE:
            problems.append(f"not a key rotation statement (type {statement.get('type')!r})")
        for side, key in (("from", old), ("to", new)):
            want = _fingerprint(key["algorithm"], key["public_key"])
            if key.get("fingerprint") != want:
                problems.append(f"the {side} fingerprint does not match its public key")
        payload = _statement_bytes(statement)
        for side, key in (("from", old), ("to", new)):
            problem = _check_signature(key["algorithm"], key["public_key"], payload, sigs[side])
            if problem:
                problems.append(f"the {side} key's signature {problem}")
    except (KeyError, TypeError, ValueError) as e:
        problems.append(f"malformed rotation record: {e!r}")
    return (not problems, problems)


def _check_signature(alg: str, pub_hex: str, payload: bytes, sig_hex: str) -> Optional[str]:
    """None if the signature verifies, else what is wrong with it."""
    sig = bytes.fromhex(sig_hex)
    pub = bytes.fromhex(pub_hex)
    if alg == "ed25519":
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        try:
            Ed25519PublicKey.from_public_bytes(pub).verify(sig, payload)
            return None
        except InvalidSignature:
            return "is invalid"
    if alg == "ML-DSA-65":
        from air_blackbox.gate.receipt import HAS_MLDSA65, mldsa_verify
        if not HAS_MLDSA65:
            return "cannot be checked here: install 'air-blackbox[pqc]'"
        return None if mldsa_verify(pub, payload, sig) else "is invalid"
    return f"uses an unknown algorithm {alg!r}"


def read_rotations(runs_dir: str) -> list:
    """Every handover recorded for this directory, oldest first."""
    path = os.path.join(runs_dir, ROTATIONS_FILE)
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def retired_keys(runs_dir: str) -> set:
    """Public keys this directory verifiably signed with before its current
    one: each handover is signed by both keys, starts where the last ended,
    and the trail ends at the key in use. Empty if any of that fails."""
    keys, previous = set(), None
    for record in read_rotations(runs_dir):
        statement = record.get("statement", {})
        if not verify_rotation(record)[0]:
            return set()
        if previous is not None and statement["from"]["public_key"] != previous:
            return set()
        keys.add(statement["from"]["public_key"])
        previous = statement["to"]["public_key"]
    loaded = load_signing_key(os.path.join(runs_dir, RECEIPT_KEY_FILE))
    return keys if loaded and previous == _public_key_hex(loaded) else set()
