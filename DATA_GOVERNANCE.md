# Data governance: AIR Blackbox

What AIR Blackbox does with data. Last reviewed 2026-12-25 against the code in this repository. For your own system, `air-blackbox init` creates a template.

| Data | Where it goes | Kept |
|---|---|---|
| Source code being scanned | Read on your machine. Sent to a model only if you run one: local Ollama, or the server you set with `AIR_MODEL_SERVER` | Not stored by the scanner |
| Scan results | `~/.air-blackbox/compliance.db` on your machine (`--no-save` skips it) | Until you delete it |
| Audit records (`.air.json`) | The records folder you choose | Until you delete it. Deleting one breaks the chain after it |
| Text inside those records | Some framework hooks (CrewAI, AutoGen, Google ADK, Haystack, Pydantic AI) keep shortened prompts, outputs or tool arguments as plain text. Personal data is not removed | As long as the record |
| Prompts and responses through the gateway | Your own S3 or MinIO vault, if configured | Your storage rules |
| Signing keys | Files in the records folder, or your environment | Until you delete them |
| Timestamp requests on export | A hash of the history goes to an outside timestamp service. `--no-anchor` skips it | By that service |
| Usage telemetry | airblackbox.ai: command, counts, versions, operating system details, a random ID. No code, paths or project names. Off in CI, or with `AIR_BLACKBOX_TELEMETRY=off` | By the project |

AIR Blackbox sets no retention period. If a law requires you to keep or erase records, set that up yourself, and keep personal data out of records so that erasing it does not mean breaking the chain.

Training data for the optional model is in [`training/`](training/), described in the [model card](docs/MODEL_CARD.md).
