# Working on AIR Blackbox

AIR Blackbox is [no longer developed in public](README.md#project-status): issues and pull requests here won't be answered. The license lets you fork it and carry on. This page is what you need to do that.

## Set up

Python 3.10 or newer.

```bash
git clone https://github.com/airblackbox/airblackbox.git
cd airblackbox
pip install -e ".[mcp,lake]" pytest ruff
```

## Check your change

CI runs all of these:

```bash
ruff check .                      # unused code, undefined names, syntax errors
python -m pytest                  # Python SDK, scanner and CLI
go test -race ./...               # gateway (Go 1.25)
cd js && npm ci && npm test       # TypeScript package (Node 22)
```

Add the `pqc` extra to test the post-quantum signing path as well.

## Where things are

| Folder | What is in it |
|---|---|
| `sdk/air_blackbox/` | The Python package. `cli.py` is the command line |
| `sdk/air_blackbox/trust/` | Framework hooks, and `chain.py`, which writes the audit chain |
| `sdk/air_blackbox/compliance/` | The scanners |
| `sdk/air_blackbox/gate/` | Policies, approvals and signed receipts |
| `sdk/tests/`, `tests/` | Python tests |
| `js/` | The TypeScript package |
| `cmd/`, `pkg/`, `collector/` | The Go gateway and its tools |
| `eval/` | The labelled programs the scanner is measured on |

[ARCHITECTURE.md](ARCHITECTURE.md) explains how they fit together.

## Rules worth keeping

- **The chain format is a contract.** Python, TypeScript and the bundled verifier must agree byte for byte. Read [the format](docs/spec/audit-chain-v1.md) before touching it.
- **Never repair a broken chain.** A writer that quietly heals a gap hides tampering.
- **Docs describe what exists.** Tests check that every documented command is real, and that the README claims no AI Act article without a check behind it.
- **A scanner change needs its numbers.** Run `python eval/scanner/run_eval.py` and commit the updated `SCANNER_EVAL.md`.
