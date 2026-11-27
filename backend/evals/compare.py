"""Compare language-model setups on the same letters, with a blind rating sheet for staff.

  # 1. Run every setup (keys come from .env as usual; setups are in a JSON file)
  python -m evals.compare --configs evals/configs.example.json --only groq,gemma-local

  # 2. Staff fill in ratings.csv. It hides which model wrote what: each letter's sets are labelled
  #    "Set 1", "Set 2"... in a different random order. Don't open comparison.md first; it names the models.

  # 3. Reveal and tally
  python -m evals.compare --score evals/reports/compare-<time>/ratings.csv

Outputs (in evals/reports/compare-<time>/): comparison.md (automatic measures + every postcard, named),
ratings.csv (blind), key.json (which set is which model; keep it away from raters), results.json.
"""
import argparse
import csv
import json
import os
import random
import statistics
import sys
from datetime import datetime, timezone

from app.ai import client as aiclient, llm, providers
from app.config import get_settings
from evals.run import load_letters, run_one, aggregate

SETTING_KEYS = ("llm_reasoning", "llm_fast", "llm_vision", "llm_fallback")
MEASURES = [("source_verbatim", "Quoted passages found in the letter", "higher"), ("facts_covered", "Expected facts kept", "higher"),
            ("cards_in_range", "Letters with 5 to 8 postcards", "higher"), ("privacy_leaks", "Private details leaked", "lower"),
            ("generic_phrases", "Generic charity phrases", "lower"), ("cards_over_20_words", "Postcards over 20 words", "lower"),
            ("check_failures", "Cards failing the model's own check", "lower"), ("errors", "Letters that failed", "lower")]
RATING_COLS = ["faithful (1-5)", "in the writer's voice (1-5)", "dignity (1-5)"]


def apply(overrides: dict) -> dict:
    s = get_settings()
    before = {k: getattr(s, k) for k in SETTING_KEYS}
    for k in SETTING_KEYS:
        setattr(s, k, overrides.get(k, ""))
    llm._clients.clear()
    providers._unsupported.clear()
    return before


def run_config(name: str, overrides: dict, letters: list[dict]) -> list[dict]:
    before = apply(overrides)
    try:
        out = []
        for fx in letters:
            try:
                r = run_one(fx)
                print(f"  ✓ {name} · {fx['id']} ({r['seconds']}s)")
            except Exception as e:      # one failing setup mustn't stop the comparison
                r = {"id": fx["id"], "error": getattr(e, "message", str(e))}
                print(f"  ✗ {name} · {fx['id']}: {r['error']}")
            out.append(r)
        return out
    finally:
        apply(before)


def write(folder: str, configs: dict, results: dict[str, list[dict]], seed: int) -> None:
    os.makedirs(folder, exist_ok=True)
    names = list(results)
    summary = {n: aggregate(results[n]) for n in names}
    for n in names:
        ok = [r for r in results[n] if "error" not in r]
        summary[n]["seconds_per_letter"] = round(statistics.mean(r["seconds"] for r in ok), 1) if ok else None
    json.dump({"configs": configs, "summary": summary, "results": results}, open(os.path.join(folder, "results.json"), "w"), indent=2, ensure_ascii=False)

    # blind rating sheet: per letter, sets in a random order with neutral labels
    rng = random.Random(seed)
    key: dict[str, dict[str, str]] = {}
    with open(os.path.join(folder, "ratings.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["letter", "set", "card", "text", "from the letter", *RATING_COLS, "notes"])
        letter_ids = [r["id"] for r in results[names[0]]]
        for lid in letter_ids:
            order = names[:]
            rng.shuffle(order)
            key[lid] = {}
            for i, n in enumerate(order, 1):
                label = f"Set {i}"
                key[lid][label] = n
                r = next(x for x in results[n] if x["id"] == lid)
                if "error" in r:
                    w.writerow([lid, label, "", "(this set failed to produce postcards)", "", "", "", "", ""])
                    continue
                for c_i, c in enumerate(r["postcards"], 1):
                    w.writerow([lid, label, c_i, c["text"], c["source"], "", "", "", ""])
        w.writerow([])
        w.writerow(["For each letter, which set would you post? Write the set label in the 'set' column of a row with card = 'best'."])
        for lid in letter_ids:
            w.writerow([lid, "", "best", "", "", "", "", "", ""])
    json.dump({"seed": seed, "key": key}, open(os.path.join(folder, "key.json"), "w"), indent=2)

    L = [f"# Model comparison, {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC", "",
         "This report names the models. Raters should use ratings.csv first, which doesn't.", "", "## Setups", ""]
    L += [f"- **{n}**: reasoning `{configs[n].get('llm_reasoning')}`, fast `{configs[n].get('llm_fast')}`, vision `{configs[n].get('llm_vision')}`" for n in names]
    L += ["", "## Automatic measures", "", "| Measure | " + " | ".join(names) + " |", "| --- |" + " --- |" * len(names)]
    for k, label, better in MEASURES + [("seconds_per_letter", "Seconds per letter", "lower")]:
        vals = [summary[n].get(k) for n in names]
        nums = [v for v in vals if isinstance(v, (int, float))]
        best = (max(nums) if better == "higher" else min(nums)) if nums and len(set(nums)) > 1 else None
        L.append(f"| {label} | " + " | ".join(f"**{v}**" if v == best else str(v) for v in vals) + " |")
    L += ["", "Bold marks the best value where setups differ. These measures catch mechanical problems; whether a postcard is "
          "faithful, in the writer's voice and dignified only staff ratings can tell."]
    for lid in [r["id"] for r in results[names[0]]]:
        L += ["", f"## {lid}"]
        for n in names:
            r = next(x for x in results[n] if x["id"] == lid)
            L += ["", f"### {n}", ""]
            if "error" in r:
                L += [f"Failed: {r['error']}"]
                continue
            L += [f"Centre: {r['understanding']['centre']}", ""] + [f"{i}. {c['text']}" for i, c in enumerate(r["postcards"], 1)]
    open(os.path.join(folder, "comparison.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")


def score(ratings_path: str) -> dict:
    folder = os.path.dirname(ratings_path)
    key = json.load(open(os.path.join(folder, "key.json")))["key"]
    per: dict[str, dict[str, list[float]]] = {}
    wins: dict[str, int] = {}
    with open(ratings_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            lid, label, card = row.get("letter", ""), row.get("set", ""), row.get("card", "")
            if not lid or lid not in key:
                continue
            if card == "best":
                n = key[lid].get(label.strip())
                if n:
                    wins[n] = wins.get(n, 0) + 1
                continue
            n = key[lid].get(label)
            if not n:
                continue
            for col in RATING_COLS:
                v = (row.get(col) or "").strip()
                if v:
                    try:
                        per.setdefault(n, {}).setdefault(col, []).append(float(v))
                    except ValueError:
                        pass
    out = {n: {col: round(statistics.mean(v), 2) for col, v in cols.items()} for n, cols in per.items()}
    for n in set(out) | set(wins):
        out.setdefault(n, {})["chosen as best"] = wins.get(n, 0)
    lines = ["| Setup | " + " | ".join(RATING_COLS + ["chosen as best"]) + " |", "| --- |" + " --- |" * (len(RATING_COLS) + 1)]
    for n, v in sorted(out.items(), key=lambda kv: -kv[1].get("chosen as best", 0)):
        lines.append(f"| {n} | " + " | ".join(str(v.get(c, "–")) for c in RATING_COLS + ["chosen as best"]) + " |")
    open(os.path.join(folder, "scores.md"), "w").write("# Staff ratings, revealed\n\n" + "\n".join(lines) + "\n")
    print("\n".join(lines))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", default=os.path.join(os.path.dirname(__file__), "configs.example.json"))
    ap.add_argument("--only", default="", help="comma-separated setup names to run")
    ap.add_argument("--letters", default=os.path.join(os.path.dirname(__file__), "letters"))
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "reports"))
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--fake", action="store_true", help="scripted stand-in for every setup (checks the tool itself)")
    ap.add_argument("--allow-training-providers", action="store_true")
    ap.add_argument("--score", default=None, help="path to a filled-in ratings.csv: reveal and tally")
    a = ap.parse_args(argv)
    if a.score:
        score(a.score)
        return 0
    configs = json.load(open(a.configs))
    if a.only:
        wanted = [x.strip() for x in a.only.split(",") if x.strip()]
        missing = [w for w in wanted if w not in configs]
        if missing:
            print(f"Unknown setups: {', '.join(missing)}. Available: {', '.join(configs)}")
            return 2
        configs = {k: configs[k] for k in wanted}
    if len(configs) < 2:
        print("Compare at least two setups.")
        return 2
    if a.allow_training_providers:
        get_settings().allow_training_providers = True
    previous = aiclient._claude
    if a.fake:
        from tests.fakes import FakeClaude
        aiclient.set_claude(FakeClaude())
    try:
        letters = load_letters(a.letters)
        results = {}
        for name, overrides in configs.items():
            print(f"{name}:")
            results[name] = run_config(name, overrides, letters)
    finally:
        aiclient.set_claude(previous)
    folder = os.path.join(a.out, "compare-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
    write(folder, configs, results, a.seed if a.seed is not None else random.SystemRandom().randrange(1 << 30))
    print(f"Blind rating sheet: {folder}/ratings.csv   (comparison.md names the models; open it after rating)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
