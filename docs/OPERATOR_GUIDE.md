# Operator guide

For the person who runs AIR Blackbox and answers for its results. It describes the code in this repository, which is newer than the 1.17.0 on PyPI. Exit codes and `--fail-on` differ there. `air-blackbox COMMAND --help` has the full options.

## What it can and cannot tell you

- **The scanner** finds code practices linked to EU AI Act articles, GDPR and some US state laws. It is a set of heuristics. A pass means the pattern was found, not that the law is met. Whether a law applies to you is a legal question.
- **The audit chain** shows whether records changed after they were written. It cannot show that every action was recorded.
- **An evidence bundle** proves its contents are unchanged since it was signed, and by which key. It does not prove who holds that key: compare the fingerprint through another channel.

Known weaknesses: [red-team review](security/red-team-2026-08.md), [scanner evaluation](../SCANNER_EVAL.md).

## Before you record anything: the signing key

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
export TRUST_SIGNING_KEY=...        # keep it in your secret store
```

Without it, and without a `.air-signing-key` file in the records folder (the gateway makes one), records are signed with a development key that is printed in this repository. Anyone can re-sign those. `replay --verify` warns when that key is in use.

Keep the key. Records can only be checked with the key they were written with.

## Routine checks

| Task | Command | Exit code |
|---|---|---|
| Check the records | `air-blackbox replay --runs-dir ./runs --verify` | 0 intact, 1 broken or unreadable, 2 nothing to verify |
| Scan a project | `air-blackbox comply --scan . --no-llm -v` | 0, or 1 with `--fail-on fail` when a check fails |
| Check one agent action | `air-blackbox validate --tool NAME --allowlist A,B` | 0 may run, 1 blocked |
| Check a bundle | `air-evidence verify FILE --expect-key KEY` | 0 verified |
| Check agent config for drift | `air-blackbox attest check -m config-manifest.json` | 0 unchanged, 1 drifted |

In CI:

```yaml
- run: pip install "air-blackbox @ git+https://github.com/airblackbox/airblackbox"
- run: air-blackbox comply --scan . --no-llm --no-save --fail-on fail
```

`--fail-on` counts every failing check, including missing documents and runtime checks that need a gateway. Expect failures on a first scan. `--format json` prints only JSON on stdout.

## When a chain is reported broken

1. Stop writing to that folder, and copy it somewhere safe as it is.
2. Check the key. The wrong `TRUST_SIGNING_KEY` breaks every chain at record 0.
3. Read the message. "Separate chains start in this directory" means several writers did not share one history. Trust layers up to 1.18.0 did this on every run of the agent. It explains the break but does not rule out tampering.
4. Otherwise, a record was changed, removed or reordered, or a file is damaged. The report names the first record that does not fit. Records before it still verify.
5. Compare with your last exported bundle or external timestamp.
6. Start a new folder for new records. Never edit or delete records to make verification pass.

## One folder, one history

On one machine, any number of processes can write to the same folder; a lock keeps their records in order. Do not share a folder between machines or over a network drive. For that, use the [ingest server](guides/ingest-integration.md).

## Handing evidence to someone else

```bash
air-blackbox export --runs-dir ./runs --format air-evidence -o evidence.air-evidence
```

Send the file. Send the printed fingerprint by a different route. By default the export asks an outside timestamp service to witness the history, which sends it a hash and nothing else. `--no-anchor` skips that, and the bundle will say it has no witness.

## Stopping an agent

The scanner stops nothing. To block actions, use one of:

- **Gate:** checks each action against your covenant before it runs, and can wait for a person. Your code has to call it. See the [gate guide](guides/gate.md).
- **Gateway guardrails:** set `GUARDRAILS_CONFIG` to a copy of [`guardrails.yaml`](../guardrails.yaml) for token, cost, loop and error limits, and send an `X-Session-ID` header: only named sessions are blocked ([how](guides/gateway.md#limits-for-runaway-agents)). Test that a limit really blocks in your setup before relying on it.

## Data

Records hold model names, timings, token counts, decisions and whatever your code passes in. The trust layers and gateway differ in what they capture, so look at a few `.air.json` files before you go live. Treat the records folder as sensitive: it can also hold private keys.

Usage telemetry is on by default outside CI. It sends counts, versions, operating system details and a random ID, not code or file names. Turn it off with `AIR_BLACKBOX_TELEMETRY=off`.
