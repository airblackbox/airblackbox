# Risk assessment: AIR Blackbox

Risks of using AIR Blackbox itself. Last reviewed 2026-12-25 against the code in this repository. For your own system, `air-blackbox init` creates a template.

| Risk | What could happen | What limits it | What remains |
|---|---|---|---|
| A scan is read as legal compliance | A team ships believing the law is met | Every report says it is not a certified test | High. People skim reports |
| A gap is missed, or a good practice flagged | Wrong priorities | Measured on a labelled corpus, misses listed in [SCANNER_EVAL.md](SCANNER_EVAL.md) | The corpus is small. Real code varies more |
| The optional model is wrong | A misleading finding | Shown as a supplement, checked against the rules | No measured accuracy ([model card](docs/MODEL_CARD.md)) |
| Records are altered | False evidence | HMAC chain, signed bundles | A key holder can rewrite history unless it was timestamped externally |
| The public development key is used | Anyone can forge records | `replay --verify` warns | Recording still works without a real key |
| Actions are never recorded | Evidence looks complete but is not | Gateway and trust layers record automatically; failures are logged | Nothing can prove an unrecorded action did not happen |
| Recording fails | Missing evidence | The agent keeps running and a warning is logged | Someone has to read the logs |
| Private data ends up in records | Privacy breach | Fields are limited, prompts go to a vault you run | Your own code can put anything in a record |
| A signing key leaks | Forged bundles look genuine | Key files are readable by their owner only | No automatic revocation |

Bundle and verifier attacks are covered in detail in the [red-team review](docs/security/red-team-2026-08.md).
