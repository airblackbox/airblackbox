# AIR Blackbox

**Don't trust our logs. Check them yourself.**

AIR Blackbox is the flight recorder for AI. It keeps a sealed record of what your agent did, and anyone can check that nobody changed it. It also scans code for EU AI Act gaps, and can stop an action before it runs. Everything runs on your machine.

```bash
pip install air-blackbox
```

## Record something and prove it

```python
import air_blackbox as air

with air.record("support-agent") as rec:
    rec.action("read_ticket", "ticket #4821: customer charged twice")
    rec.action("issue_refund", "order 991, $40",
               human_reviewer="dana@acme.com", decision_type="refund",
               review_reason="bank statement shows two charges")

print(rec.bundle_path)   # a signed .air-evidence file
```

Drop that file on [airblackbox.ai/verify](https://airblackbox.ai/verify), or run `air-evidence verify FILE`.

## Commands

```bash
air-blackbox comply --scan . --no-llm -v   # EU AI Act, GDPR and US state law gaps
air-blackbox discover --scan-path .        # AI inventory: table, CycloneDX or SPDX
air-blackbox replay --verify               # has any record changed?
air-blackbox export --format air-evidence  # signed file anyone can verify
```

This is a starting point to find gaps, not a certified compliance test.

## Record a framework

```bash
pip install "air-blackbox[langchain]"
```

```python
from air_blackbox.trust.langchain import AirLangChainHandler

chain.invoke(inputs, config={"callbacks": [AirLangChainHandler(runs_dir="./runs")]})
```

Other extras: `crewai`, `openai`, `claude`, `autogen`, `adk`, `haystack`.

Set `TRUST_SIGNING_KEY` to a secret of yours first. Without it, trust layers sign with a public development key that anyone can use to forge records.

## Privacy

`comply`, `replay`, `export` and `demo` send one anonymous usage event with counts, versions and OS, never code or file names. Turn it off with `AIR_BLACKBOX_TELEMETRY=off`. Exports send a hash to a timestamp service unless you pass `--no-anchor`. [Privacy policy](https://airblackbox.ai/privacy)

## Links

- [Full documentation](https://github.com/airblackbox/airblackbox#documentation)
- [Changelog](https://github.com/airblackbox/airblackbox/blob/main/CHANGELOG.md)
- [License: Apache-2.0](https://github.com/airblackbox/airblackbox/blob/main/LICENSE)
