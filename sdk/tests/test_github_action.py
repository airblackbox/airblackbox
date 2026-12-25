"""The GitHub Action must report real numbers, and fail when it has none."""

import os
import subprocess
import sys

import pytest

from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "compliance-action" / "scan.py"


def run(tmp_path, scan_path, **env):
    out = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True,
        env={**os.environ, "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
             "SCAN_PATH": str(scan_path), **env})
    values = dict(line.split("=", 1) for line in out.read_text().splitlines()) if out.exists() else {}
    return result, values


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "agent.py").write_text("import openai\n\ndef ask(q):\n    return openai.chat(q)\n")
    return folder


def test_it_reports_the_scan(tmp_path, project):
    result, values = run(tmp_path, project)
    assert result.returncode == 0, result.stderr
    assert int(values["total_checks"]) > 30 and int(values["failed"]) > 0 and values["status"] == "fail"


def test_strict_fails_the_job(tmp_path, project):
    assert run(tmp_path, project, STRICT="true")[0].returncode == 1


def test_a_scan_that_cannot_run_fails_the_job(tmp_path):
    result, values = run(tmp_path, tmp_path / "missing")
    assert result.returncode == 1 and values == {}
    assert "could not run" in result.stderr
