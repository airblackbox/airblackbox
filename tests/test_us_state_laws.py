"""State-law checks may only cite duties that exist.

The scanner failed people under "Texas RAIGA (HB 1709)" for having no AI
inventory or risk policy. HB 1709 never became law, and the act that passed
instead (HB 149) puts neither duty on private employers. Naming a law in a
finding is a legal claim, so adding a state means adding it here on purpose.
"""

from air_blackbox.compliance.us_scanner import scan_us_laws

ENACTED = ("Colorado SB 26-189", "Illinois HB 3773", "California ")


def test_every_finding_cites_a_reviewed_law(tmp_path):
    (tmp_path / "app.py").write_text("import openai\nclient = openai.OpenAI()\n")
    findings = scan_us_laws(str(tmp_path))
    assert len(findings) == 7
    unreviewed = {f.law for f in findings if not f.law.startswith(ENACTED)}
    assert not unreviewed, unreviewed


def test_the_bill_that_never_passed_is_not_cited(tmp_path):
    (tmp_path / "app.py").write_text("model_registry = {}\n")
    for f in scan_us_laws(str(tmp_path)):
        assert "1709" not in f.law + f.evidence + f.fix_hint
        assert "Texas" not in f.law + f.evidence + f.fix_hint
