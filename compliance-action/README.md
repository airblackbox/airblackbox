# Compliance scan for GitHub Actions

Runs the AIR Blackbox scanner in a job and lists the gaps in the job summary. It needs Python 3.10 or newer on the runner, and no API key.

```yaml
- uses: actions/checkout@v4
- uses: airblackbox/airblackbox/compliance-action@main
  with:
    path: .
    strict: 'false'   # 'true' fails the job when a check fails
```

Outputs: `score`, `status`, `total_checks`, `passed`, `warned`, `failed`. If the scan cannot run, the job fails.

Runtime checks, which describe a running gateway, are left out. This is a starting point to find gaps, not a certified compliance test.
