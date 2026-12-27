"""What scripts and CI jobs rely on: exit codes, and stdout that parses."""

import io
import json
import os
import subprocess
import sys

import pytest
from click.testing import CliRunner

from air_blackbox.cli import console, main
from air_blackbox.trust.chain import AuditChain

AGENT = "from openai import OpenAI\nclient = OpenAI()\nclient.chat.completions.create(model='m', messages=[])\n"


@pytest.fixture(autouse=True)
def _clean(tmp_path, monkeypatch):
    monkeypatch.delenv("TRUST_SIGNING_KEY", raising=False)
    monkeypatch.chdir(tmp_path)


def run(*args):
    return CliRunner().invoke(main, [str(a) for a in args])


def records(tmp_path, n=3):
    runs = tmp_path / "runs"
    chain = AuditChain(runs_dir=str(runs), resume=True)
    for i in range(n):
        chain.write({"run_id": f"r{i}", "model": "m", "provider": "p", "status": "success",
                     "tokens": {"total": 1}, "duration_ms": 1})
    return runs


# ---- replay --verify -------------------------------------------------------

def test_verify_intact_exits_0(tmp_path):
    result = run("replay", "--runs-dir", records(tmp_path), "--verify")
    assert result.exit_code == 0 and "CHAIN INTACT" in result.output


def test_verify_tampered_exits_1(tmp_path):
    runs = records(tmp_path)
    path = runs / "r1.air.json"
    path.write_text(path.read_text().replace('"model": "m"', '"model": "x"'))
    result = run("replay", "--runs-dir", runs, "--verify")
    assert result.exit_code == 1 and "CHAIN BROKEN" in result.output
    assert "separate chains" not in result.output


@pytest.mark.parametrize("damage", ["{truncated", "[]"])
def test_verify_notices_a_damaged_newest_record(tmp_path, damage):
    runs = records(tmp_path)
    (runs / "r2.air.json").write_text(damage)
    result = run("replay", "--runs-dir", runs, "--verify")
    assert result.exit_code == 1 and "r2.air.json" in result.output


def test_verify_with_nothing_to_verify_exits_2(tmp_path):
    assert run("replay", "--runs-dir", tmp_path / "none", "--verify").exit_code == 2
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "a.air.json").write_text('{"run_id": "a"}')
    assert run("replay", "--runs-dir", runs, "--verify").exit_code == 2


def test_verify_counts_records_outside_the_chain(tmp_path):
    runs = records(tmp_path)
    (runs / "loose.air.json").write_text('{"run_id": "loose"}')
    result = run("replay", "--runs-dir", runs, "--verify")
    assert result.exit_code == 0 and "1 other record(s)" in result.output


def test_verify_explains_chains_from_writers_that_did_not_resume(tmp_path):
    for i in range(2):  # as trust layers up to 1.18.0 did on every run
        AuditChain(runs_dir=str(tmp_path / "runs")).write({"n": i})
    result = run("replay", "--runs-dir", tmp_path / "runs", "--verify")
    assert result.exit_code == 1 and "2 separate chains" in result.output


def test_verify_warns_about_the_public_default_key(tmp_path, monkeypatch):
    runs = records(tmp_path)
    assert "development key" in run("replay", "--runs-dir", runs, "--verify").output
    monkeypatch.setenv("TRUST_SIGNING_KEY", "mine")
    assert "development key" not in run("replay", "--runs-dir", runs, "--verify").output


def test_unknown_episode_exits_1(tmp_path):
    assert run("replay", "--runs-dir", records(tmp_path), "--episode", "zzz").exit_code == 1


# ---- comply ----------------------------------------------------------------

def test_comply_json_is_the_only_thing_on_stdout(tmp_path):
    (tmp_path / "agent.py").write_text(AGENT)
    done = subprocess.run(
        [sys.executable, "-m", "air_blackbox.cli", "comply", "--scan", ".", "--no-llm", "--no-save",
         "--format", "json"],
        capture_output=True, text=True, cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    assert done.returncode == 0, done.stderr
    assert {9, 12, 15} <= {group["number"] for group in json.loads(done.stdout)}
    assert "Scanning" in done.stderr


def test_json_mode_does_not_leak_into_the_next_command(tmp_path):
    (tmp_path / "agent.py").write_text(AGENT)
    run("comply", "--scan", tmp_path, "--no-llm", "--no-save", "--format", "json")
    assert console.stderr is False


def test_fail_on(tmp_path):
    (tmp_path / "agent.py").write_text(AGENT)
    base = ["comply", "--scan", tmp_path, "--no-llm", "--no-save"]
    assert run(*base).exit_code == 0
    assert run(*base, "--fail-on", "fail").exit_code == 1
    assert run(*base, "--format", "json", "--fail-on", "warn").exit_code == 1


def test_scanning_a_missing_path_is_an_error(tmp_path):
    result = run("comply", "--scan", tmp_path / "typo", "--no-llm", "--no-save")
    assert result.exit_code == 2 and "does not exist" in result.output


# ---- validate --------------------------------------------------------------

def test_validate_exit_codes():
    assert run("validate", "--content", "hello").exit_code == 0
    assert run("validate", "--content", "rm -rf / ; DROP TABLE users;").exit_code == 1
    assert run("validate", "--tool", "shell", "--allowlist", "web_search").exit_code == 1
    assert run("validate").exit_code == 2


# ---- demo and export -------------------------------------------------------

def test_the_demo_verifies_and_exports(tmp_path):
    from air_blackbox.evidence_verify import verify_bundle

    for _ in range(2):  # running it again extends the same history
        assert run("demo", "-o", tmp_path / "d").exit_code == 0
    runs = tmp_path / "d" / "runs"
    verified = run("replay", "--runs-dir", runs, "--verify")
    assert verified.exit_code == 0 and "20 records" in verified.output
    assert "development key" not in verified.output

    bundle = tmp_path / "new" / "demo.air-evidence"
    result = run("export", "--runs-dir", runs, "--format", "air-evidence", "--no-anchor", "-o", bundle)
    assert result.exit_code == 0, result.output
    assert verify_bundle(str(bundle), out=io.StringIO())["records"] == 20


@pytest.mark.parametrize("output, zip_in", [("out.zip", "."), ("folder", "folder"), ("a/b/out.zip", "a/b")])
def test_evidence_zip_goes_where_asked_and_verifies_with_the_directory_key(tmp_path, output, zip_in):
    import zipfile

    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / ".air-signing-key").write_text("directory-key")
    records(tmp_path)
    result = run("export", "--runs-dir", runs, "--format", "evidence", "-o", output)
    assert result.exit_code == 0, result.output
    assert "(custom)" in result.output
    made = list((tmp_path / zip_in).glob("*.zip"))
    assert len(made) == 1
    with zipfile.ZipFile(made[0]) as zf:
        zf.extractall(tmp_path / "x")
    check = subprocess.run([sys.executable, "verify.py", "--key", "directory-key"],
                           cwd=tmp_path / "x", capture_output=True, text=True)
    assert check.returncode == 0, check.stdout + check.stderr


@pytest.mark.parametrize("state, label", [("intact", "INTACT"), ("broken", "BROKEN"), ("empty", "Nothing to verify")])
def test_export_reports_the_real_chain_state(tmp_path, state, label):
    runs = records(tmp_path, 0 if state == "empty" else 2)
    if state == "broken":
        (runs / "r0.air.json").unlink()
    result = run("export", "--runs-dir", runs, "-o", tmp_path / "e.json")
    assert label in result.output
    doc = json.loads((tmp_path / "e.json").read_text())
    assert doc["audit_trail"]["chain_verification"]["intact"] is (state != "broken")
