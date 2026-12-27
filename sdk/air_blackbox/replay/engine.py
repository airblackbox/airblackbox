"""
Replay engine - incident reconstruction and HMAC audit chain verification.

Reads .air.json records and provides:
- Full episode timeline reconstruction
- HMAC-SHA256 chain verification (detect tampering)
- Filtering by time range, model, status
- Detail view for individual runs
"""

import json
import hashlib
import hmac
import os
import glob
from dataclasses import dataclass, field
from typing import Optional

from air_blackbox.trust.chain import resolve_signing_key


@dataclass
class AuditRecord:
    run_id: str
    timestamp: str
    model: str
    provider: str
    tokens: dict
    duration_ms: int
    status: str
    record_type: str = "llm_call"
    tool_calls: list = field(default_factory=list)
    pii_alerts: list = field(default_factory=list)
    injection_alerts: list = field(default_factory=list)
    error: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class ChainVerification:
    intact: bool
    total_records: int
    verified_records: int
    first_break_at: Optional[int] = None
    first_break_run_id: Optional[str] = None
    records_with_hash: int = 0
    # Where the HMAC key came from: "argument" | "env" | "colocated-keyfile"
    # | "default". "colocated-keyfile" is not a trust anchor against a
    # runs-dir writer - see verify_chain() and pair with verify_anchor.
    key_source: Optional[str] = None
    # Records that verify as the first of a chain. More than one means several
    # chains share the directory, as when writers did not resume.
    chain_starts: int = 0


def _links(raw: dict, prev_hash: bytes, key: bytes) -> bool:
    """Whether a record's chain_hash follows from prev_hash under key."""
    clean = {k: v for k, v in raw.items() if k != "chain_hash"}
    expected = hmac.new(key, prev_hash + json.dumps(clean, sort_keys=True).encode(), hashlib.sha256)
    return raw.get("chain_hash") == expected.hexdigest()


def verify_records(records: list, key: bytes) -> ChainVerification:
    """Verify a HMAC-SHA256 chain over ordered record dicts.

    This is the single verification implementation shared by the replay
    engine (records from .air.json files) and the lake verifier (records
    from Parquet tables). Records must already be ordered by
    (chain_seq, timestamp); records without a chain_hash are outside the
    chain and never advance the digest.
    """
    genesis = prev_hash = b"genesis"
    verified = 0
    with_hash = 0

    for i, raw in enumerate(records):
        stored_hash = raw.get("chain_hash")
        if not stored_hash:
            # Unchained records (written before chaining was enabled)
            # are outside the chain entirely.
            continue

        # The chain hash is computed over the record as it existed before
        # the hash was embedded, so it must be excluded here (this matches
        # trust.chain.AuditChain.write and the evidence bundle verifier).
        record_clean = {k: v for k, v in raw.items() if k != "chain_hash"}
        record_bytes = json.dumps(record_clean, sort_keys=True).encode()
        expected = hmac.new(key, prev_hash + record_bytes, hashlib.sha256)

        with_hash += 1
        if stored_hash != expected.hexdigest():
            return ChainVerification(
                intact=False, total_records=len(records),
                verified_records=verified, first_break_at=i,
                first_break_run_id=raw.get("run_id"),
                records_with_hash=with_hash,
                chain_starts=sum(_links(r, genesis, key) for r in records),
            )
        verified += 1
        prev_hash = expected.digest()

    return ChainVerification(
        intact=True, total_records=len(records),
        verified_records=verified, records_with_hash=with_hash,
    )


class ReplayEngine:
    """Loads, filters, and replays .air.json audit records."""

    def __init__(self, runs_dir: str = "./runs"):
        self.runs_dir = runs_dir
        self.records: list[AuditRecord] = []
        self._raw_records: list[dict] = []
        # Record files that could not be read. A damaged newest record breaks
        # no later link, so without this it would go unnoticed.
        self.unreadable: list[str] = []

    def load(self) -> int:
        """Load all .air.json records from runs directory."""
        if not os.path.isdir(self.runs_dir):
            return 0
        air_files = glob.glob(os.path.join(self.runs_dir, "**/*.air.json"), recursive=True)
        if not air_files:
            air_files = glob.glob(os.path.join(self.runs_dir, "*.air.json"))
        self._raw_records = []
        self.unreadable = []
        for fpath in air_files:
            try:
                with open(fpath, "r") as f:
                    rec = json.load(f)
            except (ValueError, OSError):
                rec = None
            if isinstance(rec, dict):
                self._raw_records.append(rec)
            else:
                self.unreadable.append(os.path.relpath(fpath, self.runs_dir))
        self.unreadable.sort()
        # Chained records (chain_seq set, e.g. from the Go gateway) verify in
        # append order; everything else falls back to timestamp order.
        self._raw_records.sort(
            key=lambda r: (r.get("chain_seq", 0), r.get("timestamp", ""))
        )
        self.records = [self._parse(r) for r in self._raw_records]
        return len(self.records)

    def _parse(self, raw: dict) -> AuditRecord:
        return AuditRecord(
            run_id=raw.get("run_id", "unknown"),
            timestamp=raw.get("timestamp", ""),
            model=raw.get("model", "unknown"),
            provider=raw.get("provider", "unknown"),
            tokens=raw.get("tokens", {}),
            duration_ms=raw.get("duration_ms", 0),
            status=raw.get("status", "unknown"),
            record_type=raw.get("type", "llm_call"),
            tool_calls=raw.get("tool_calls", []),
            pii_alerts=raw.get("pii_alerts", []),
            injection_alerts=raw.get("injection_alerts", []),
            error=raw.get("error", ""),
            raw=raw,
        )

    def filter(self, since=None, until=None, model=None, status=None) -> list[AuditRecord]:
        """Filter records by criteria."""
        results = self.records
        if since:
            results = [r for r in results if r.timestamp >= since]
        if until:
            results = [r for r in results if r.timestamp <= until]
        if model:
            results = [r for r in results if model.lower() in r.model.lower()]
        if status:
            results = [r for r in results if r.status == status]
        return results

    def get_run(self, run_id: str) -> Optional[AuditRecord]:
        """Get a specific run by ID (supports partial match)."""
        for r in self.records:
            if r.run_id.startswith(run_id):
                return r
        return None

    def verify_chain(self, signing_key: Optional[str] = None) -> ChainVerification:
        """Verify HMAC-SHA256 audit chain integrity.

        Each record's hash should chain to the next. If any record is
        modified, the chain breaks from that point forward.

        Trust basis: the HMAC key is resolved in order from an explicit
        `signing_key`, then $TRUST_SIGNING_KEY, then the `.air-signing-key`
        file colocated with the records. The colocated file is a convenience
        for zero-config LOCAL verification - it is NOT a trust anchor against
        an attacker who can write the runs directory (they could rewrite the
        history and overwrite the key). For operator-rewrite detection, supply
        the key out-of-band (arg or env) OR pair this with verify_anchor (the
        external RFC 3161 timestamp, whose key the operator does not hold).
        `result.key_source` reports which source was used.
        """
        key_source = ("argument" if signing_key
                      else "env" if os.environ.get("TRUST_SIGNING_KEY")
                      else "colocated-keyfile" if self._runs_dir_key()
                      else "default")
        key = resolve_signing_key(self.runs_dir, signing_key).encode()
        result = verify_records(self._raw_records, key)
        result.key_source = key_source
        return result

    def _runs_dir_key(self) -> Optional[str]:
        """Read the signing key the gateway auto-generates alongside the
        records (.air-signing-key), so verification works with zero config."""
        try:
            with open(os.path.join(self.runs_dir, ".air-signing-key")) as f:
                key = f.read().strip()
                return key or None
        except OSError:
            return None

    def get_stats(self) -> dict:
        """Get summary statistics for all records."""
        if not self.records:
            return {}
        models = {}
        providers = {}
        statuses = {"success": 0, "error": 0, "timeout": 0}
        total_tokens = 0
        total_duration = 0
        pii_count = 0
        injection_count = 0

        for r in self.records:
            models[r.model] = models.get(r.model, 0) + 1
            providers[r.provider] = providers.get(r.provider, 0) + 1
            statuses[r.status] = statuses.get(r.status, 0) + 1
            total_tokens += r.tokens.get("total", 0)
            total_duration += r.duration_ms
            pii_count += len(r.pii_alerts)
            injection_count += len(r.injection_alerts)

        return {
            "total_records": len(self.records),
            "models": models,
            "providers": providers,
            "statuses": statuses,
            "total_tokens": total_tokens,
            "total_duration_ms": total_duration,
            "avg_duration_ms": total_duration // len(self.records) if self.records else 0,
            "pii_alerts": pii_count,
            "injection_alerts": injection_count,
            "date_range": (self.records[0].timestamp, self.records[-1].timestamp) if self.records else None,
        }
