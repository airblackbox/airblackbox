"""Run the scan for the GitHub Action and report it to the job.

A scan that cannot run fails the job. An action that reports zero findings
because it read nothing looks exactly like a clean project.
"""

import json
import os
import subprocess
import sys
from collections import Counter

ICONS = {"pass": "✅", "warn": "⚠️", "fail": "❌"}


def summarize(articles):
    """Counts over the checks that read code and documents. Runtime checks
    describe a running gateway, which a CI job does not have."""
    checks = [(a, c) for a in articles for c in a["checks"] if c.get("tier") != "runtime"]
    counts = Counter(c["status"] for _, c in checks)
    if not checks:
        sys.exit("::error::the scan returned no checks")
    status = "fail" if counts["fail"] else "warn" if counts["warn"] else "pass"
    return checks, counts, status, 100 * counts["pass"] / len(checks)


def main():
    path = os.environ.get("SCAN_PATH") or "."
    cli = os.path.join(os.path.dirname(sys.executable), "air-blackbox")
    run = subprocess.run([cli, "comply", "--scan", path, "--no-llm", "--no-save", "--format", "json"],
                         capture_output=True, text=True)
    if run.returncode != 0:
        sys.exit(f"::error::the scan could not run: {run.stderr.strip()[-500:]}")
    checks, counts, status, score = summarize(json.loads(run.stdout))

    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"score={score:.0f}\nstatus={status}\ntotal_checks={len(checks)}\n"
                f"passed={counts['pass']}\nwarned={counts['warn']}\nfailed={counts['fail']}\n")
    lines = [f"## Compliance scan: {counts['pass']} of {len(checks)} checks pass", "",
             f"{counts['warn']} warnings, {counts['fail']} failures. A starting point to find gaps, "
             "not a legal determination.", "", "| | Check | Found |", "|---|---|---|"]
    for article, c in checks:
        if c["status"] != "pass":
            found = c["evidence"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {ICONS[c['status']]} | {c['name']} | {found} |")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{len(checks)} checks: {counts['pass']} pass, {counts['warn']} warn, {counts['fail']} fail")
    if os.environ.get("STRICT") == "true" and counts["fail"]:
        sys.exit(f"::error::{counts['fail']} compliance check(s) failed. See the job summary.")


if __name__ == "__main__":
    main()
