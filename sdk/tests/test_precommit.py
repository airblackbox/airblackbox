"""The commit hook blocks what a commit breaks, and only that."""

import subprocess

import pytest

from air_blackbox.precommit import main

GOOD = '''"""Agent."""
import logging

logger = logging.getLogger(__name__)


def ask(client, question: str) -> str:
    """Ask the model."""
    logger.info("asked")
    return client.chat.completions.create(messages=[question])
'''
BAD = '''def ask(client, question):
    return client.chat.completions.create(messages=[question])
'''


def git(*args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                   check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    return tmp_path


def commit(repo, text):
    (repo / "agent.py").write_text(text)
    git("add", "-A")
    git("commit", "-qm", "x", "--no-verify")


def test_a_commit_that_breaks_a_check_is_blocked(repo, capsys):
    commit(repo, GOOD)
    (repo / "agent.py").write_text(BAD)
    git("add", "-A")
    assert main([]) == 1
    assert "Application logging" in capsys.readouterr().err


def test_problems_that_were_already_there_do_not_block(repo):
    commit(repo, BAD)
    (repo / "notes.txt").write_text("hello")
    git("add", "-A")
    assert main(["--strict"]) == 0


def test_only_staged_changes_count(repo):
    commit(repo, GOOD)
    (repo / "agent.py").write_text(BAD)
    assert main([]) == 0


def test_fixing_things_and_first_commits_pass(repo):
    (repo / "agent.py").write_text(BAD)
    git("add", "-A")
    assert main([]) == 0
    commit(repo, BAD)
    (repo / "agent.py").write_text(GOOD)
    git("add", "-A")
    assert main([]) == 0


def test_old_configurations_still_run(repo):
    commit(repo, GOOD)
    assert main(["--gdpr", "--bias", "--strict", "agent.py"]) == 0


def test_outside_a_repository_it_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert main([]) == 2
    assert "Not inside a git repository" in capsys.readouterr().err
