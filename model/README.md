# The compliance model

The optional deep scan in `air-blackbox comply` can use a fine-tuned model. The
model is not published: it is installed on AIR servers. The rule-based checks,
which are the main result, need no model.

On a server, the model is baked into a local Docker image
(`docker-compose.enterprise.yaml`, `deploy-enterprise.sh`), and teammates use it
by setting `AIR_MODEL_SERVER`.

To use a model of your own on your machine, name one that Ollama can pull:

```bash
export AIR_COMPLIANCE_MODEL=<model name>
air-blackbox setup
```

## What the scanner expects back

The scanner's prompt asks for a status per article (Articles 9, 10, 11, 12,
14, 15). It reads JSON, `Article N - Name: PASS|WARN|FAIL` markdown, and the
`FINDING / ARTICLE / SEVERITY / EVIDENCE / RECOMMENDATION` blocks the system
prompt in `Modelfile` asks for. A model whose answers match none of these adds
no findings to the scan.
