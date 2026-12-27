# Model card: air-compliance

The optional model behind the deep scan in `air-blackbox comply`. The scanner works without it: the rule-based checks are the main result, and the model's findings are shown as a supplement.

## What it is

| | |
|---|---|
| Purpose | Reads a sample of Python code and gives a status per article for EU AI Act Articles 9, 10, 11, 12, 14 and 15 |
| Runs on | Ollama, on your machine or your own AIR server |
| Published | No. It is installed on AIR servers and is not offered for download |
| Method | LoRA fine-tuning with Unsloth ([script](../training/finetune.py)) |
| Base model | Not recorded for the published v3. The training script defaults to Llama 3.1 8B Instruct (4-bit); `air-blackbox retrain` defaults to Llama 3.2 1B |
| Training data | [`training/training_data_combined_v3.jsonl`](../training/), 4,602 examples, largely made by the generation and augmentation scripts beside it |

## Performance

**There is no published accuracy figure for this model.** Nobody has measured it on a held-out, human-checked test set and recorded the result here. Do not quote one.

The rule-based scanner has been measured, and only on its own labelled corpus: see [SCANNER_EVAL.md](../SCANNER_EVAL.md).

## Limits

- Python files only. Other languages and notebooks get the rule-based checks.
- It sees a sample: up to 8,000 characters per file and about 48,000 in total, not the whole project.
- It can be wrong in both directions, and it can cite code that does not support its finding. Read the evidence.
- Code under review can contain text that tries to steer it.
- When the model reports a failure but the rules found passing evidence for the same article, the CLI softens or overrides the model's verdict and says so.

## Do not use it for

Legal conclusions, automatic approval or rejection, or as evidence that a system is compliant.
