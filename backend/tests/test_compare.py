import csv
import json
from app.ai import client
from app.config import get_settings
from evals import compare


def test_compare_blinds_ratings_and_reveals_scores(tmp_path):
    previous, s = client._claude, get_settings()
    before = {k: getattr(s, k) for k in compare.SETTING_KEYS}
    try:
        rc = compare.main(["--fake", "--only", "groq,gemma-local", "--out", str(tmp_path), "--seed", "7"])
    finally:
        client.set_claude(previous)
    assert rc == 0
    assert {k: getattr(s, k) for k in compare.SETTING_KEYS} == before          # settings restored
    folder = next(tmp_path.iterdir())
    rows = list(csv.reader(open(folder / "ratings.csv", encoding="utf-8")))
    flat = json.dumps(rows)
    assert "groq" not in flat and "gemma" not in flat                            # blind
    key = json.load(open(folder / "key.json"))["key"]
    assert set(key["invented-green-footprints"].values()) == {"groq", "gemma-local"}
    assert "groq" in (folder / "comparison.md").read_text()

    # a rater prefers whichever set is gemma-local on every letter and scores it higher
    out = []
    for r in rows:
        if len(r) >= 3 and r[0] in key:
            model = key[r[0]].get(r[1]) if r[2] != "best" else None
            if r[2] == "best":
                r[1] = next(lbl for lbl, m in key[r[0]].items() if m == "gemma-local")
            elif model:
                r[5:8] = ["5", "5", "5"] if model == "gemma-local" else ["3", "4", "4"]
        out.append(r)
    filled = folder / "ratings-filled.csv"
    csv.writer(open(filled, "w", newline="", encoding="utf-8")).writerows(out)
    import shutil
    shutil.copy(folder / "key.json", tmp_path / "key.json")
    res = compare.score(str(filled))
    assert res["gemma-local"]["chosen as best"] == 2 and res["gemma-local"]["faithful (1-5)"] == 5.0
    assert res["groq"]["faithful (1-5)"] == 3.0
    assert (folder / "scores.md").exists()


def test_rejects_unknown_or_single_setup(tmp_path):
    assert compare.main(["--fake", "--only", "nope", "--out", str(tmp_path)]) == 2
    assert compare.main(["--fake", "--only", "groq", "--out", str(tmp_path)]) == 2
