import json
from app.ai import client
from evals import run


def test_harness_scores_and_detects_regression(tmp_path):
    previous = client._claude
    try:
        rc = run.main(["--fake", "--out", str(tmp_path), "--save-baseline"])
    finally:
        client.set_claude(previous)
    assert rc == 0
    base = json.load(open(tmp_path / "baseline.json"))["summary"]
    assert base["letters"] == 2 and base["errors"] == 0
    # the scripted Claude writes 3 cards: outside 5-8, which the harness must notice
    assert base["cards_in_range"] == 0
    # it also uses "Meera" nowhere and invents nothing generic
    assert base["generic_phrases"] == 0
    report = next(p for p in tmp_path.iterdir() if p.is_dir())
    assert (report / "report.md").exists() and (report / "ratings.csv").read_text().count("\n") >= 7
    worse = dict(base, privacy_leaks=1, source_verbatim=base["source_verbatim"] - 0.2)
    msgs = run.regressions(worse, base)
    assert any("privacy_leaks" in m for m in msgs) and any("source_verbatim" in m for m in msgs)
