# Gateway

A local proxy that records every model call, from any language.

One proxy swap. Complete coverage. Runs locally.

```python
# Before
client = OpenAI(base_url="https://api.openai.com/v1")

# After - the calls you make stay the same
client = OpenAI(
    base_url="http://localhost:8080/v1",
    default_headers={"X-Gateway-Key": "your-key"}
)
```

Every LLM call now generates a signed, tamper-evident, replayable audit record. No SDK changes. No refactoring. Measured overhead: ~3 ms per call, under 0.4% of a typical LLM request ([benchmarks](../../BENCHMARKS.md)).

The gateway serves the OpenAI chat completions and Responses APIs (forwarded
to `PROVIDER_URL`) and the Anthropic Messages API (forwarded to
`ANTHROPIC_URL`, default `https://api.anthropic.com`), so one gateway covers
both providers. For Anthropic, point the SDK at the gateway root and send the
gateway key in `X-Gateway-Key`; the Anthropic key stays in `x-api-key` and is
passed through:

```ts
const anthropic = new Anthropic({
  baseURL: "http://localhost:8080",
  defaultHeaders: { "X-Gateway-Key": "your-key" },
});
```

Libraries disagree on whether the base URL includes `/v1`:

| Client | Base URL setting | Gateway key header |
|---|---|---|
| OpenAI SDK (Python, TS) | `base_url` / `baseURL`: `http://localhost:8080/v1` | `default_headers` / `defaultHeaders` |
| Anthropic SDK (Python, TS) | `base_url` / `baseURL`: `http://localhost:8080` | `default_headers` / `defaultHeaders` |
| Vercel AI SDK, `@ai-sdk/openai` and `@ai-sdk/anthropic` | `baseURL`: `http://localhost:8080/v1` | `headers` |
| LangChain `ChatOpenAI` (Python, JS) | `base_url` / `configuration.baseURL`: `http://localhost:8080/v1` | `default_headers` / `configuration.defaultHeaders` |
| LangChain `ChatAnthropic` (Python, JS) | `base_url` / `anthropicApiUrl`: `http://localhost:8080` | `default_headers` / `clientOptions.defaultHeaders` |

What to know before you switch:

- The gateway serves `POST /v1/chat/completions`, `/v1/responses` and
  `/v1/messages`. Other endpoints (embeddings, `models.list`, token counting,
  retrieving a stored response) return 404, so call those directly.
- The client's headers and query string are passed to the provider, and the
  provider's headers (request ids, `retry-after`, rate limits) come back, so
  SDK retries behave as they would without the gateway. Streams are passed
  through as they arrive; if the provider's stream breaks, the client's
  connection is broken too, so the SDK raises instead of returning a partial
  answer.
- Streamed chat completions report token usage only when the request sets
  `stream_options: {"include_usage": true}`; without it the record has zero
  tokens. The Responses and Messages APIs always report usage.

The gateway sees model calls, never whether a tool then ran or what it did.
Its records hold the model, provider, token counts and timing; with a vault
configured, the full request and response (including any tool calls the model
asked for) are stored there by reference. To record tool executions, use a
trust layer (Python) or the [TypeScript package](../../js/README.md).

## Limits for runaway agents

Set `GUARDRAILS_CONFIG` to a copy of [`guardrails.yaml`](../../guardrails.yaml). The gateway then answers 429 when a session goes over its token or cost budget, repeats a prompt or an identical tool call, or keeps failing. It answers 403 when a request breaks a policy, such as one on personal data.

**Send an `X-Session-ID` header**, one value per conversation or task:

```python
client.chat.completions.create(..., extra_headers={"X-Session-ID": task_id})
```

Without it, everything that uses one API key looks like a single session, so the gateway logs and alerts but does not block. Budgets need the provider to report usage: for streamed OpenAI chat completions, set `stream_options={"include_usage": True}`.

Personal data is redacted from the whole conversation before it leaves, tool results included. It finds formats, such as card numbers and US social security numbers, not names or addresses. Refused calls are recorded with status `blocked`, without their content.

## Performance

Measured, reproducible, and published in [BENCHMARKS.md](../../BENCHMARKS.md):

* ~0.3 ms median overhead per call at low concurrency, ~3 ms under heavy load
* Under 0.4% of a realistic 800 ms LLM call at the median, under 1% at p99
* ~7,200 requests/sec single-node ceiling with full recording enabled
* 100/100 requests succeeded with the vault and OTel collector down - recording is best-effort, proxying is guaranteed

Reproduce it yourself: `bash bench/run-bench.sh && bash bench/failure-injection.sh`

## Replay UI

Every request through the gateway produces a tamper-evident AIR record. The replay UI turns those records into a browsable timeline: model, provider, token usage, latency, checksums, and live audit chain verification.

![Episode replay UI](../replay-ui.png)

```bash
pip3 install -r dashboard/requirements.txt
python3 dashboard/replay.py   # open http://localhost:8090
```

To re-execute a recorded run against the provider and diff the behavior, use `replayctl replay <run.air.json>`.

## Full stack

```bash
git clone https://github.com/airblackbox/airblackbox.git
cd airblackbox
cp .env.example .env      # optional: gateway key, vault login, alerts
make up                   # the first run builds two images, so it takes a while
make status
```

* Traces: `localhost:16686` (Jaeger)
* Vault console: `localhost:9001`
* Metrics: `localhost:9091` (Prometheus), when started with `make up` in `deploy/`

`make test` checks the running stack. This used to be the separate
`air-platform` repository.

## Kubernetes

```bash
helm install air deploy/helm/air-gateway \
  --set providerURL=https://api.openai.com \
  --set vault.existingSecret=air-vault-creds \
  --set trustSigningKey.existingSecret=air-signing-key
```

Ships with 2 replicas, pod anti-affinity, health probes, and optional HPA. See [deploy/HA.md](../../deploy/HA.md) for the high-availability story, including how per-replica audit chains stay independently verifiable.
