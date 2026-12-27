"""The standalone air-openai-trust package writes chains the SDK can verify."""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "packages" / "air-openai-trust"))

from air_blackbox.replay.engine import ReplayEngine
from air_openai_trust import AuditChain


def verify(runs):
    engine = ReplayEngine(runs_dir=str(runs))
    engine.load()
    return engine.verify_chain()


def test_a_second_run_continues_the_same_chain(tmp_path):
    for _ in range(2):
        chain = AuditChain(runs_dir=str(tmp_path))
        assert chain.write({"type": "llm_call"}) and chain.write({"type": "llm_call"})
    result = verify(tmp_path)
    assert result.intact and result.verified_records == 4


def test_a_second_run_does_not_hide_tampering(tmp_path):
    chain = AuditChain(runs_dir=str(tmp_path))
    chain.write({"run_id": "a", "amount": 40})
    chain.write({"run_id": "b", "amount": 50})
    path = tmp_path / "a.air.json"
    record = json.loads(path.read_text())
    record["amount"] = 4000
    path.write_text(json.dumps(record))
    AuditChain(runs_dir=str(tmp_path)).write({"run_id": "c"})
    assert not verify(tmp_path).intact
