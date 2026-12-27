"""One runs directory, one chain, whoever writes it.

Trust layers used to start a new chain in every process, so an agent that was
simply run twice left a history that verified as CHAIN BROKEN. These tests pin
what sharing must and must not do: runs, objects and parallel processes extend
one history, and following other writers never hides a removed record.
"""

import json
import logging
import os
import subprocess
import sys

import pytest

from air_blackbox.replay.engine import ReplayEngine
from air_blackbox.trust.chain import AuditChain, resolve_signing_key


@pytest.fixture(autouse=True)
def _no_env_key(monkeypatch):
    monkeypatch.delenv("TRUST_SIGNING_KEY", raising=False)


def _verify(runs):
    engine = ReplayEngine(runs_dir=str(runs))
    engine.load()
    return engine.verify_chain()


def _path_of(runs, seq):
    for name in os.listdir(runs):
        if name.endswith(".air.json"):
            path = os.path.join(runs, name)
            with open(path) as f:
                if json.load(f).get("chain_seq") == seq:
                    return path
    raise AssertionError(f"no record with chain_seq {seq}")


_WRITER = """
import sys
from air_blackbox.trust.chain import AuditChain
chain = AuditChain(runs_dir=sys.argv[1], resume=True)
for i in range(int(sys.argv[2])):
    assert chain.write({"n": i}), "record lost"
"""


def _writer(runs, n):
    return subprocess.Popen([sys.executable, "-c", _WRITER, str(runs), str(n)],
                            env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})


LAYERS = ["langchain", "crewai", "openai_agents", "autogen", "adk", "haystack", "claude_agent"]


@pytest.mark.parametrize("layer", LAYERS)
def test_running_an_agent_twice_leaves_one_chain(layer, tmp_path):
    """Each loop stands for a fresh process: a new layer object, no shared state."""
    import importlib
    module = importlib.import_module(f"air_blackbox.trust.{layer}")
    for run in range(3):
        record = {"run_id": f"run-{run}"}
        if layer == "claude_agent":
            if hasattr(module._get_chain, "_chains"):
                del module._get_chain._chains
            module._write_record(record, str(tmp_path))
            continue
        cls = next(c for c in vars(module).values()
                   if isinstance(c, type) and c.__module__ == module.__name__
                   and hasattr(c, "_write_record"))
        obj = object.__new__(cls)
        obj._client = object()  # what the OpenAI wrapper proxies to
        obj.runs_dir = str(tmp_path)
        cls._write_record(obj, record)
    result = _verify(tmp_path)
    assert result.intact and result.verified_records == 3


def test_two_writers_in_one_process_interleave(tmp_path):
    a = AuditChain(runs_dir=str(tmp_path), resume=True)
    b = AuditChain(runs_dir=str(tmp_path), resume=True)
    for i in range(5):
        assert a.write({"from": "a", "n": i})
        assert b.write({"from": "b", "n": i})
    result = _verify(tmp_path)
    assert result.intact and result.verified_records == 10


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX file locks")
def test_parallel_processes_extend_one_chain(tmp_path):
    writers = [_writer(tmp_path, 40) for _ in range(4)]
    assert [w.wait(timeout=120) for w in writers] == [0, 0, 0, 0]
    result = _verify(tmp_path)
    assert result.intact and result.verified_records == 160


@pytest.mark.parametrize("seq", [1, 2, 3])
def test_a_live_writer_does_not_heal_a_deleted_record(tmp_path, seq):
    chain = AuditChain(runs_dir=str(tmp_path), resume=True)
    for i in range(3):
        chain.write({"n": i})
    os.unlink(_path_of(tmp_path, seq))
    chain.write({"n": 3})
    assert not _verify(tmp_path).intact


def test_a_live_writer_does_not_follow_a_rewritten_history(tmp_path, caplog):
    chain = AuditChain(runs_dir=str(tmp_path), resume=True)
    chain.write({"n": 0})
    chain.write({"n": 1})
    os.unlink(_path_of(tmp_path, 2))
    forger = AuditChain(runs_dir=str(tmp_path), signing_key="not the key", resume=True)
    forger.write({"n": "forged"})
    with caplog.at_level(logging.WARNING):
        chain.write({"n": 2})
    assert "removed" in caplog.text
    assert not _verify(tmp_path).intact


def test_a_repeated_run_id_keeps_both_records(tmp_path):
    chain = AuditChain(runs_dir=str(tmp_path))
    chain.write({"run_id": "same", "n": 0})
    chain.write({"run_id": "same", "n": 1})
    result = _verify(tmp_path)
    assert result.intact and result.verified_records == 2


def test_writer_uses_the_key_file_the_verifier_uses(tmp_path, monkeypatch):
    (tmp_path / ".air-signing-key").write_text("directory-key\n")
    AuditChain(runs_dir=str(tmp_path)).write({"n": 0})
    assert _verify(tmp_path).intact
    assert resolve_signing_key(str(tmp_path)) == "directory-key"
    monkeypatch.setenv("TRUST_SIGNING_KEY", "env-key")
    assert resolve_signing_key(str(tmp_path)) == "env-key"
    assert resolve_signing_key(str(tmp_path), "explicit") == "explicit"


def test_a_lost_record_is_logged_and_does_not_raise(tmp_path, caplog):
    chain = AuditChain(runs_dir=str(tmp_path))
    record = {"value": object()}
    with caplog.at_level(logging.WARNING):
        assert chain.write(record) is None
    assert "NOT written" in caplog.text
    assert "chain_hash" not in record
    assert chain.write({"value": 1})
    result = _verify(tmp_path)
    assert result.intact and result.verified_records == 1
    assert not [n for n in os.listdir(tmp_path) if n.endswith(".tmp")]


def test_resuming_with_the_wrong_key_warns(tmp_path, caplog):
    AuditChain(runs_dir=str(tmp_path), signing_key="one").write({"n": 0})
    with caplog.at_level(logging.WARNING):
        AuditChain(runs_dir=str(tmp_path), signing_key="two", resume=True)
    assert "do not verify" in caplog.text
