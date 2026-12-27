"""
HMAC-SHA256 Audit Chain - shared chain state for all trust layers.

Implements the AIR Blackbox Audit Chain Specification v1.0.
See: docs/spec/audit-chain-v1.md

Each record's chain_hash depends on the previous record's hash,
creating a tamper-evident sequence. Modifying any record invalidates
all subsequent hashes.

Usage:
    from air_blackbox.trust.chain import AuditChain

    chain = AuditChain(runs_dir="./runs", signing_key="my-secret")
    chain.write(record)  # Adds chain_hash and writes .air.json
"""

import contextlib
import hashlib
import hmac
import json
import logging
import os
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional, Set

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

#: Public, so it makes a chain checkable but not tamper-evident.
DEFAULT_SIGNING_KEY = "air-blackbox-default"
SIGNING_KEY_FILE = ".air-signing-key"
_LOCK_FILE = ".air-chain.lock"
_RECORD_SUFFIX = ".air.json"


def resolve_signing_key(runs_dir: Optional[str] = None,
                        explicit: Optional[str] = None) -> str:
    """The HMAC key for a runs directory, for writers and verifiers alike.

    In order: an explicit key, $TRUST_SIGNING_KEY, the ``.air-signing-key``
    file beside the records, the development default. A writer that skipped
    the key file would sign with a key no verifier tries.
    """
    if explicit:
        return explicit
    env = os.environ.get("TRUST_SIGNING_KEY")
    if env:
        return env
    if runs_dir:
        try:
            with open(os.path.join(runs_dir, SIGNING_KEY_FILE), encoding="utf-8") as f:
                key = f.read().strip()
            if key:
                return key
        except FileNotFoundError:
            pass  # no colocated key: use the default
        except OSError as exc:
            logger.warning("Cannot read the signing key in %s (%s). Using the public development "
                           "key, which will not match records signed with that file.", runs_dir, exc)
    return DEFAULT_SIGNING_KEY


class AuditChain:
    """HMAC-SHA256 audit chain writer.

    Maintains chain state across writes so each record's hash
    links to the previous one per the Audit Chain Spec v1.0.

    With ``resume=True`` the chain continues the history already in
    ``runs_dir``, and any number of writers (objects, threads or processes on
    one machine) can share it: each write takes a file lock and first follows
    whatever the others appended. The lock needs a local POSIX filesystem; on
    Windows, keep to one writing process per directory.
    """

    # Genesis hash - the initial previous_hash for the first record
    GENESIS = b"genesis"

    def __init__(
        self,
        runs_dir: str = "./runs",
        signing_key: Optional[str] = None,
        resume: bool = False,
    ):
        self.runs_dir = runs_dir
        self._key = resolve_signing_key(runs_dir, signing_key).encode("utf-8")
        self._prev_hash = self.GENESIS
        self._lock = threading.Lock()
        self._record_count = 0
        self._seq = 0
        self._shared = resume
        self._known: Set[str] = set()
        self._dir_mtime: Optional[int] = None
        os.makedirs(self.runs_dir, exist_ok=True)
        if resume:
            with self._directory_lock():
                self._resume()

    def _digest(self, prev: bytes, record: dict) -> bytes:
        clean = {k: v for k, v in record.items() if k != "chain_hash"}
        return hmac.new(self._key, prev + json.dumps(clean, sort_keys=True).encode("utf-8"),
                        hashlib.sha256).digest()

    def _record_names(self) -> Set[str]:
        return {n for n in os.listdir(self.runs_dir) if n.endswith(_RECORD_SUFFIX)}

    def _load(self, names: Set[str]) -> List[dict]:
        """Chained records among ``names``, in verification order. A file that
        cannot be read yet is not marked known, so it is tried again."""
        records = []
        for name in names:
            try:
                with open(os.path.join(self.runs_dir, name), encoding="utf-8") as f:
                    rec = json.load(f)
            except (OSError, ValueError):
                continue
            self._known.add(name)
            if isinstance(rec, dict) and rec.get("chain_hash"):
                records.append(rec)
        records.sort(key=lambda r: (r.get("chain_seq") or 0, r.get("timestamp") or ""))
        return records

    def _resume(self) -> None:
        """Continue an existing chain instead of restarting at genesis.

        Without this, every new process writing into the same runs directory
        starts a second genesis-rooted chain, and the combined records can
        never verify as one. Mirrors the verifier: walk chained records in
        (chain_seq, timestamp) order, advancing the expected digest.
        """
        intact = True
        for rec in self._load(self._record_names()):
            self._prev_hash = self._digest(self._prev_hash, rec)
            intact = intact and rec["chain_hash"] == self._prev_hash.hex()
            self._record_count += 1
            self._seq = max(self._seq, int(rec.get("chain_seq") or 0))
        if not intact:
            logger.warning(
                "The existing records in %s do not verify with this signing key. New records "
                "will be added, but the directory as a whole will not verify. Check the key, or "
                "use a new runs directory.", self.runs_dir)
        self._dir_mtime = self._mtime()

    def _mtime(self) -> Optional[int]:
        try:
            return os.stat(self.runs_dir).st_mtime_ns
        except OSError:
            return None

    @contextlib.contextmanager
    def _directory_lock(self) -> Iterator[Any]:
        """Exclude other shared writers. Yields the lock file, or None when
        this platform or filesystem cannot lock: recording goes on without."""
        if not self._shared or fcntl is None:
            yield None
            return
        try:
            fd = os.open(os.path.join(self.runs_dir, _LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as exc:
            logger.warning("Cannot lock %s: %s", self.runs_dir, exc)
            yield None
            return
        with os.fdopen(fd, "r+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
            except OSError as exc:
                logger.warning("Cannot lock %s: %s", self.runs_dir, exc)
            yield lock

    def _follow_others(self, lock: Any) -> None:
        """Advance over records other writers appended since our last look.

        Only a record that links onto our own head moves it. Deleted or
        rewritten history therefore never becomes the new starting point: the
        next record still points at the head that was removed, and
        verification reports the break.
        """
        head_seen = lock.read().strip() if lock else ""
        ours = self._prev_hash.hex()
        if head_seen in ("", ours) and self._mtime() == self._dir_mtime:
            return
        names = self._record_names()
        if self._known - names:
            logger.warning("Audit records were removed from %s; its chain will not verify.",
                           self.runs_dir)
            self._known &= names
        for rec in self._load(names - self._known):
            digest = self._digest(self._prev_hash, rec)
            if rec["chain_hash"] != digest.hex():
                logger.warning("A record in %s does not continue its chain (run %s).",
                               self.runs_dir, rec.get("run_id"))
                continue
            self._prev_hash = digest
            self._record_count += 1
            self._seq = max(self._seq, int(rec.get("chain_seq") or 0))

    def write(self, record: dict) -> Optional[str]:
        """Write a record with chain_hash to the runs directory.

        Computes HMAC-SHA256(key, prev_hash || JSON(record)) and stores
        the result in record["chain_hash"]. Then writes to disk.

        Args:
            record: The audit record dict (must have "run_id").

        Returns:
            The chain_hash hex string, or None if write failed. A failure is
            logged and never raised, so recording cannot break the agent.
        """
        with self._lock:
            try:
                os.makedirs(self.runs_dir, exist_ok=True)
                with self._directory_lock() as lock:
                    if self._shared:
                        self._follow_others(lock)
                    chain_hash = self._append(record)
                    if lock:
                        lock.seek(0)
                        lock.write(chain_hash)
                        lock.truncate()
                    self._dir_mtime = self._mtime()
                return chain_hash
            except Exception as exc:
                # Non-blocking: chain failure never breaks the agent
                logger.warning("Audit record was NOT written to %s: %s: %s",
                               self.runs_dir, type(exc).__name__, exc)
                return None

    def _append(self, record: dict) -> str:
        # Ensure required fields
        if "run_id" not in record:
            record["run_id"] = str(uuid.uuid4())
        if "version" not in record:
            record["version"] = "1.0.0"
        if "timestamp" not in record:
            record["timestamp"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

        # The writer owns the chain fields: never trust caller values,
        # and stamp append order so verifiers replay it exactly even
        # when timestamps collide or the process restarts.
        record.pop("chain_hash", None)
        record["chain_seq"] = self._seq + 1

        # Compute chain hash per spec: HMAC(key, prev_hash || JSON(record))
        digest = self._digest(self._prev_hash, record)
        chain_hash = digest.hex()
        record["chain_hash"] = chain_hash

        # A second record under one run_id gets its own file: replacing the
        # first would delete a link of the chain.
        name = f"{record['run_id']}{_RECORD_SUFFIX}"
        if os.path.exists(os.path.join(self.runs_dir, name)):
            name = f"{record['run_id']}.{record['chain_seq']}{_RECORD_SUFFIX}"
        path = os.path.join(self.runs_dir, name)

        # Write under a temporary name and rename, so a crash never leaves
        # half a record behind.
        tmp = f"{path}.{os.getpid()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(record, f, indent=2)
            os.replace(tmp, path)
        except BaseException:
            record.pop("chain_hash", None)  # nothing was recorded
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

        # Advance chain state
        self._known.add(name)
        self._prev_hash = digest
        self._record_count += 1
        self._seq += 1
        return chain_hash

    @property
    def record_count(self) -> int:
        """Number of records written through this chain instance."""
        return self._record_count

    @property
    def current_hash(self) -> str:
        """Current chain head hash (hex-encoded)."""
        if self._prev_hash == self.GENESIS:
            return "genesis"
        return self._prev_hash.hex()


# Compliance helpers: audit logging, risk classification, event tracking

def audit_log(action: str, details: Optional[Dict[str, Any]] = None) -> None:
    """Log an audit trail entry for compliance record-keeping (Art 12)."""
    logger.info("audit_trail action=%s details=%s", action, details or {})


def log_action(action_type: str, authorized_by: str = "system") -> None:
    """Record an action with delegation tracking (Art 14)."""
    logger.info("action_log type=%s authorized_by=%s", action_type, authorized_by)


@dataclass
class RiskClassification:
    """Risk classification for AI operations (Art 9).

    Attributes:
        level: Risk level (critical, high, medium, low)
        category: Risk category
        requires_human_approval: Whether human oversight is needed
    """
    level: str
    category: str
    requires_human_approval: bool = False

    def validate_input(self, context: Dict[str, Any]) -> bool:
        """Validate that the risk context contains required fields."""
        required = {"operation", "scope"}
        return required.issubset(context.keys())
