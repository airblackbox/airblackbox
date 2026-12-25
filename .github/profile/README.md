# AIR Blackbox

**The flight recorder for autonomous AI agents. Record, replay, enforce, audit.**

Your agents are calling APIs, writing to databases, and moving money.
When something goes wrong — and it will — you need a record of exactly
what happened, who authorized it, and proof nobody altered the log.

That's what AIR Blackbox builds.

---

## What It Does

```bash
pip install air-blackbox
air-blackbox comply --scan . -v   # EU AI Act gap analysis
```

* **Record** every agent action in a tamper-evident chain, and export it as a signed file anyone can check
* **Scan** Python, TypeScript, JavaScript, Java and Kotlin for EU AI Act, GDPR and US state law gaps
* **Enforce** a policy before an action runs
* **Replay** an incident from the record, not from memory

## Repos

| Repo | What it is |
|---|---|
| [airblackbox](https://github.com/airblackbox/airblackbox) | Gateway + Python scanner + HMAC audit chain + evidence bundles |
| [air-trust](https://github.com/airblackbox/air-trust) | Cryptographic trust layer — Ed25519 signed handoffs + tamper-evident chains |
| [air-platform](https://github.com/airblackbox/air-platform) | Full stack deployment. Gateway + Episode Store + Policy Engine + Jaeger + Prometheus. `make up`. |
| [air-blackbox-mcp](https://github.com/airblackbox/air-blackbox-mcp) | MCP server — expose audit, replay, and compliance tools to any MCP-compatible agent |
| [compliance-action](https://github.com/airblackbox/compliance-action) | GitHub Action — run the scanner in any CI pipeline |

## Install

```bash
pip install air-blackbox
```

[airblackbox.ai](https://airblackbox.ai) · [PyPI](https://pypi.org/project/air-blackbox/) · [Live Demo](https://airblackbox.ai/demo/hub)
