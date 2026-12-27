# AIR Blackbox: Cryptographic Agility and Post-Quantum Posture

Status: living document. Last updated 2026-12-03.

AIR Blackbox is a trust product: its guarantees rest entirely on cryptography.
This document states, honestly, which primitives we use, what each one is
exposed to (including AI-assisted cryptanalysis and quantum computers), how the
system is designed to replace a primitive without a rewrite, and what is not yet
production-ready. It is both engineering reference and the answer we give a
buyer who forwards us a scary crypto headline.

The short version: no primitive is assumed unbreakable. The design assumption is
that any one of them may need to be replaced, so the architecture is
crypto-agile (the algorithm is data, not a hard-coded assumption) and relies on
more than one independent root of trust.

## Primitives in use

| Primitive | Where | Purpose |
|---|---|---|
| HMAC-SHA256 | audit chain (`trust/chain.py`) | Tamper-evident links between records. Symmetric; key from `TRUST_SIGNING_KEY` or a per-tenant key file. |
| SHA-256 | chain head (`anchor/head.py`), payload hashes, manifest digest | Key-free commitments over ordered records and over bundle contents. |
| Ed25519 | Gate receipts (classical default), evidence-bundle manifest signature | Non-repudiable signatures verifiable with the public key alone. |
| ML-DSA-65 (Dilithium3, FIPS 204) | Gate receipts + manifest signature — **the default when the `pqc` extra is installed** | Post-quantum signature via `pqcrypto` (PQClean; prebuilt wheels), with liboqs honored as a fallback provider. Keypairs persist per tenant, so identities survive restarts. CI runs the full suite under this path. |
| HMAC-SHA256 (fallback) | receipts, when no asymmetric library is present | Last-resort signing. Requires a shared secret; not third-party verifiable. |
| RFC 3161 timestamp (external) | anchor (`anchor/tsa.py`) | A timestamp authority countersigns the chain head with the authority's own key. Key we do not hold. |

## Threat exposure

### AI-assisted cryptanalysis
The recent "AI broke AES" style results target **reduced-round variants** of
ciphers, an established academic activity that does not threaten the full-round
primitives in production. Full AES-256, SHA-256, and HMAC-SHA256 are not
affected by that class of result.

Update, 2026-12-03: on 2026-12-02 NSA, CISA and ONCD, backed by major
technology companies, called for moving to post-quantum algorithms, citing
AI-assisted cryptanalysis. They described no immediate, widespread threat and
did not name the affected algorithms publicly. Elliptic-curve signatures are
our exposure, so the hosted server now ships with ML-DSA-65 and existing
Ed25519 tenants can be moved with `air-blackbox keys rotate` (below).

### Quantum computers
This is the real long-horizon exposure, and it is uneven across our primitives:

| Primitive | Quantum exposure | Consequence |
|---|---|---|
| HMAC-SHA256 / SHA-256 | Grover gives only a quadratic speedup | 256-bit width leaves ~128-bit effective security. Robust; no action needed. |
| Ed25519 | Shor's algorithm breaks elliptic-curve signatures on a large quantum computer | **This is the primitive to migrate.** Mitigation: the ML-DSA-65 path. |
| RFC 3161 TSA signature | Depends on the authority's key (often RSA/ECDSA) | Quantum-exposed, but it is the authority's key to migrate, and the anchor is a secondary time-binding root, not the sole guarantee. |

## Why a single break is not a collapse

AIR does not rest on one primitive or one key. It has independent roots of trust:

1. **Chain integrity** is symmetric (HMAC-SHA256), quantum-robust.
2. **Receipts** are asymmetric (Ed25519, migrating to ML-DSA-65).
3. **The external anchor** is a timestamp authority's signature over the head, a
   key the operator does not hold.
4. **A public transparency log** (M2, shipped, opt-in): the chain head is
   published to Rekor, a public append-only log no single party controls.
   Old anchors can never be removed, so even a rewritten-and-freshly-
   re-anchored history fails the log audit (`audit_public_log`).

If Ed25519 fell tomorrow, the HMAC chain and the external anchor would still
detect tampering. That layering is the actual defense.

## Crypto-agility: the algorithm is data

- Every receipt carries a `signing_method` field (`ed25519`, `ML-DSA-65`, or
  `hmac-sha256`) and its public key, so a verifier adapts to whatever signed it.
- The chain's construction is recorded in each evidence bundle
  (`verification/chain.json`), so the hashing scheme is documented, not implied.
- Because the method travels with the data, migrating a signature algorithm does
  not require rewriting historical records or the verifier.

## Not yet production-ready (stated plainly)

- **ML-DSA-65 is production-ready and the default when installed** (issue #63,
  resolved): keypairs persist per tenant and survive restarts; a provided key is
  always honored, never silently replaced; and CI runs the entire suite under
  the post-quantum path (`python-test-pqc`), made cheap by switching the
  provider to `pqcrypto` (PQClean, prebuilt wheels — no native build).
  Existing Ed25519 tenants keep their Ed25519 identity forever; rotating them
  to ML-DSA would change their published public key, so migration is a
  deliberate operator action, not an upgrade side effect. Installations
  without the `pqc` extra still default to Ed25519.
- **`air-blackbox keys rotate` is that action.** It makes an ML-DSA-65 key,
  archives the Ed25519 one, and logs a handover statement signed by both keys
  (`key-rotations.jsonl`). Evidence bundles carry the handovers, so records
  signed before the rotation keep verifying, and a fingerprint pinned with
  `--expect-key` before the rotation is carried to the new key. The limit: a
  handover is only as strong as the retired key when it is checked. Once
  Ed25519 can be broken, a forged handover from it becomes possible, so after
  a rotation verifiers should pin the new ML-DSA-65 fingerprint, which
  `air-evidence verify` prints.
- **The HMAC fallback uses a well-known default key** (`air-blackbox-default`)
  when no signing key is configured. Any real deployment must set
  `TRUST_SIGNING_KEY`. This fallback is not third-party verifiable and should be
  treated as development-only.
- **Public transparency-log anchoring (M2) is shipped but opt-in and
  network-dependent.** Enable it with `AIR_REKOR=1` (public Sigstore Rekor) or
  `AIR_REKOR_SERVER`; exports then publish the chain head to the log, and
  `audit_public_log` re-derives the bounded head against *every* anchor ever
  published under the tenant's key - the check that closes M1's re-anchored-
  rewrite limit (an attacker cannot remove old log entries). Remaining
  honest limits: it is off by default (publishing even a hash to a public log
  is a deliberate choice); an unreachable log is recorded as a gap, not
  hidden; and full Merkle inclusion-proof verification against the log's
  signed tree head is future work (v1 verifies entry presence, payload
  commitment, and the cross-anchor sweep). Entry format: ADR 0002.

## Migration plan

1. ~~Fix ML-DSA-65 key persistence (#63) and put the path under CI, then make
   ML-DSA-65 the default signature for hosted and high-assurance deployments.~~
   **Done.** ML-DSA-65 is the default wherever the `pqc` extra is installed.
   Correction: the hosted server image (`deploy/mcp/Dockerfile`) did not
   install the extra until 2026-12-03, so hosted tenants stayed on Ed25519
   until then. It does now, and `air-blackbox keys rotate --tree` moves the
   existing tenants.
2. ~~Ship M2 public transparency-log anchoring, removing sole dependence on
   operator-held keys.~~ **Done** (opt-in; see above). Next: Merkle
   inclusion-proof verification, and anchoring on by default for hosted
   deployments.
3. Keep this document current as the cryptographic bill of materials for AIR
   itself. If a primitive's exposure changes, it is recorded here first.

## What we do not claim

We do not claim any primitive is unbreakable, that AIR is quantum-proof today,
or that using it makes an organization compliant. We claim that AIR is built to
replace its cryptography, that it does not depend on any single algorithm or key,
and that its current gaps are written down rather than hidden.
