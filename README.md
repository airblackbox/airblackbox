# AIR Blackbox

[![CI](https://github.com/airblackbox/airblackbox/actions/workflows/ci.yml/badge.svg)](https://github.com/airblackbox/airblackbox/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/air-blackbox)](https://pypi.org/project/air-blackbox/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**Don't trust our logs. Check them yourself.**

Every plane carries a black box. AIR Blackbox is the flight recorder for AI: it keeps a sealed record of what your agent did, and anyone can check that nobody changed it.

It also scans your code for EU AI Act gaps, and can stop an action before it runs. Everything runs on your machine. No account, no server.

## Try it in two minutes

```bash
pip install air-blackbox
```

Save this as `demo.py` and run `python demo.py`:

```python
import air_blackbox as air

with air.record("support-agent") as rec:
    rec.action("read_ticket", "ticket #4821: customer charged twice")
    rec.action("issue_refund", "order 991, $40",
               human_reviewer="dana@acme.com", decision_type="refund",
               review_reason="bank statement shows two charges")

print(rec.bundle_path)   # a signed .air-evidence file
```

Drop the file it prints on **[airblackbox.ai/verify](https://airblackbox.ai/verify)**. Your browser checks the signatures itself and uploads nothing. Then change one byte of the file and drop it again.

Or check it in the terminal:

```bash
air-evidence verify path/to/file.air-evidence
```

## What it does

| | What you get | Start with |
|---|---|---|
| **Record** | Every agent action in a tamper-evident chain, exported as a signed file | `air.record(...)`, a [framework hook](#record-a-framework) or the [gateway](docs/guides/gateway.md) |
| **Scan** | Gaps against the EU AI Act, GDPR and US state AI laws, with fix hints | `air-blackbox comply --scan . -v` |
| **Enforce** | A policy file that permits, forbids or asks a person, before the action runs | [Gate guide](docs/guides/gate.md) |
| **Inventory** | The models, tools and AI packages a project uses, as CycloneDX or SPDX | `air-blackbox discover --scan-path .` |

**EU AI Act gap analysis**: 50+ checks on a typical project (the count depends on what it contains), about 40 of them across Articles 9, 10, 11, 12, 14, 15. The rest cover GDPR and US state AI laws.

This is not a certified compliance test. It is a starting point to find potential gaps.

## Everyday commands

```bash
air-blackbox demo                          # sample records to explore, in the current folder
air-blackbox comply --scan . --no-llm -v   # scan a project, rules only
air-blackbox replay                        # timeline of recorded actions
air-blackbox replay --verify               # has any record changed?
air-blackbox export --format air-evidence  # signed file anyone can verify
```

In scripts and CI, trust the exit code:

| Command | 0 | 1 | 2 |
|---|---|---|---|
| `replay --verify` | intact | broken, or a record is unreadable | nothing to verify |
| `comply --fail-on fail` | no failing check | at least one failed | could not scan |
| `validate` | action may run | blocked | nothing was given to check |

`comply --format json` prints only JSON on stdout.

> **Set your own key.** Set `TRUST_SIGNING_KEY` to a secret of yours before recording anything real. Without one, trust layers sign with a public development key, and anyone can forge records made with it. The [operator guide](docs/OPERATOR_GUIDE.md) shows how.

## Record a framework

```bash
pip install "air-blackbox[langchain]"
```

```python
from air_blackbox.trust.langchain import AirLangChainHandler

chain.invoke(inputs, config={"callbacks": [AirLangChainHandler(runs_dir="./runs")]})
```

There are hooks for LangChain, CrewAI, OpenAI, Pydantic AI, Claude Agent SDK, AutoGen, Google ADK and Haystack. Agents that share a folder on one machine share one history, across restarts and parallel processes. A hook sees what its framework reports: side effects a tool causes elsewhere are not recorded.

### Languages

| Language | Scan | Record | Hooks | Gate |
| --- | --- | --- | --- | --- |
| Python | yes | yes | eight frameworks | yes |
| Jupyter notebooks | yes | through Python | as Python | yes |
| TypeScript, JavaScript | yes | [`js/` package](js/README.md) | Vercel AI SDK, OpenAI Agents SDK, LangChain.js, MCP | yes |
| Java, Kotlin | yes | through the gateway | | |
| Anything else | | through the [gateway](docs/guides/gateway.md) | | |

The scanner gives equivalent code the same verdict in every language it reads, in 142 of 142 [test cases](SCANNER_EVAL.md). Python and TypeScript write byte-identical records, and CI checks each against the other's verifier. The TypeScript package is not on npm: build it from `js/`.

## Why not just keep logs?

- **Anyone who can edit a log can change it unseen.** Here each record is chained to the one before it, so a change shows.
- **You could rewrite your own history.** On export, an outside timestamp service countersigns it with a key you do not hold. A later rewrite no longer matches. It covers what was recorded before that export, so export regularly: a change made before the first one is not caught.
- **A log has to be believed.** An `.air-evidence` file can be checked by the person receiving it, with none of your secrets.

Test that yourself: [`python bench/proof/prove.py`](bench/proof/) runs five attacks against a plain log, a bare hash chain and AIR.

What it does **not** prove: that every action was recorded, that a record was true when written, or who owns the signing key. Compare the key fingerprint through another channel and pass it with `--expect-key`. Known limits and past breaks are published in the [red-team review](docs/security/red-team-2026-08.md).

## Privacy

Scanning, recording and signing happen on your machine, and keys never leave it. Two things use the network:

- **Export** sends a hash of the history to a timestamp service. `--no-anchor` skips it.
- **Usage telemetry**: `comply`, `replay`, `export` and `demo` send one anonymous event with counts, versions and OS, never code or file names. Turn it off with `AIR_BLACKBOX_TELEMETRY=off`. CI runs send nothing.

The [web scanner](https://airblackbox.ai/console/scan) is separate: it sends the code you paste to our server, checks it, and does not keep it. Use the command line for code that must stay on your machine.

[What is stored, and where](DATA_GOVERNANCE.md) · [Privacy policy](https://airblackbox.ai/privacy)

## Documentation

| | |
|---|---|
| [Operator guide](docs/OPERATOR_GUIDE.md) | Keys, routine checks, and what to do when a chain breaks |
| [Gateway](docs/guides/gateway.md) | Record every model call from any language, plus benchmarks and Kubernetes |
| [Full stack](deploy/README.md) | `make up` runs the gateway with tracing and prompt storage on your machine (needs Docker) |
| [Gate](docs/guides/gate.md) | Policies, approvals, signed receipts, agents that delegate |
| [Your own product](docs/guides/ingest-integration.md) | Signed records from an app you already run |
| [Inside Claude](docs/guides/claude.md) | The MCP server, local or hosted |
| [AI inventory](docs/guides/ai-bom.md) | CycloneDX and SPDX output, custom rules |
| [Lakehouse and sandbox](docs/guides/lake-and-sandbox.md) | Parquet export, graduation runs (preview) |
| [Architecture](ARCHITECTURE.md) and [chain format](docs/spec/audit-chain-v1.md) | How it works inside |
| [How it compares](eval/competitors/README.md) | Four open-source scanners on the same 144 programs, run in October 2026, every verdict published |

## Project status

AIR Blackbox is actively developed, and everything in this repository stays free under Apache 2.0. Bug reports and pull requests are welcome.

**Need help with it?** Setup, custom policies and audit-readiness work are available from the author: [jason@airblackbox.ai](mailto:jason@airblackbox.ai).

It runs in production in [SourcingNav](https://sourcingnav.com), a hiring tool built by the same author. One two-week export held 450 decisions, 93 of them rejections, each naming the person who decided. We later tested that integration and found rejections that had never reached the record. The [case study](https://airblackbox.ai/blog/ai-recruiting-compliance-case-study) says what we missed and how to check your own.

## Also from AIR Blackbox

[Tombstone](https://github.com/airblackbox/tombstone) erases a person's data by destroying the key to every encrypted copy, and gives you a certificate anyone can check: `pip install tombstone-ai`.

## License

[Apache-2.0](LICENSE). To contribute, start with [CONTRIBUTING.md](CONTRIBUTING.md). To report a vulnerability, see [SECURITY.md](SECURITY.md).
