"""Evaluation harness: run the story pipeline on a fixed set of letters and score it.

  python -m evals.run                         # real Claude (needs ANTHROPIC_API_KEY)
  python -m evals.run --fake                  # scripted stand-in, to check the harness itself
  python -m evals.run --baseline evals/reports/baseline.json   # exit 1 on regression (use in CI)
  python -m evals.run --save-baseline         # record this run as the new baseline

Each letter is a JSON file in evals/letters/ (see the two invented examples). Add 15 to 20 real letters,
with the writer's permission, before relying on the numbers. Reports go to evals/reports/<timestamp>/:
report.md (read it), ratings.csv (staff rate each card 1 to 5), summary.json (machine-readable).
"""
import argparse
import csv
import glob
import json
import os
import sys
import time
from datetime import datetime, timezone

from app.ai import prompts, schemas
from app.ai import llm
from app.ai.client import set_claude, AIError
from app.checks import slide_flags, norm
from app.config import get_settings
from app.models import Project, Slide

GENERIC = ["changed lives", "change lives", "empower", "brighter future", "journey", "heartwarming", "inspiring", "transform",
           "make a difference", "gift of", "thanks to sama", "thanks to your", "because of your donation", "less fortunate"]


def load_letters(folder: str) -> list[dict]:
    return [json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob(os.path.join(folder, "*.json")))]


def project_from(fx: dict) -> Project:
    return Project(id=fx["id"], title=fx.get("title", ""), date=fx.get("date", ""), location=fx.get("location", ""),
                   context=fx.get("context", ""), audience=fx.get("audience", "donors"), sensitivity=fx.get("sensitivity", ""),
                   letter=fx["letter"], answers="", continuity=True, style="watercolor", interp_confirmed=True,
                   is_example=bool(fx.get("invented")))       # the privacy guard keeps real letters away from providers that train


def run_one(fx: dict) -> dict:
    p = project_from(fx)
    t0 = time.time()
    interp = llm.call("reasoning", system=prompts.SYSTEM, content=prompts.understand(p), schema=schemas.UNDERSTAND, project=p)
    p.interp = interp
    cards = llm.call("reasoning", system=prompts.SYSTEM, content=prompts.postcards(p, []), schema=schemas.POSTCARDS,
                     max_tokens=8000, project=p)["postcards"]
    p.slides = [Slide(id=f"s{i}", position=i, text=c["text"], source=c["source"], visual=c["visual"], why=c["why"],
                      colour=bool(c["colour"]), mode="illustration") for i, c in enumerate(cards)]
    check = llm.call("reasoning", system=prompts.SYSTEM, content=prompts.check(p), schema=schemas.CHECK, project=p)
    seconds = round(time.time() - t0, 1)

    exp = fx.get("expect", {})
    letter_n = norm(p.letter)
    texts = [c["text"] for c in cards]
    joined = norm(" ".join(texts) + " " + " ".join(interp.get("must_stay_accurate", [])))
    words = [len(t.split()) for t in texts]
    flags = [f for sl in p.slides for f in slide_flags(p, sl)]
    leaks = [m for m in exp.get("must_not_mention", []) for t in texts if m.lower() in t.lower()]
    generic = [g for g in GENERIC for t in texts if g in t.lower() and g not in letter_n]
    fails = [c for c in check["checks"] if not c["ok"]]
    return {
        "id": fx["id"], "invented": fx.get("invented", False), "seconds": seconds,
        "cards": len(cards), "cards_in_range": 5 <= len(cards) <= 8,
        "source_verbatim": round(sum(norm(c["source"]) in letter_n for c in cards) / max(1, len(cards)), 3),
        "max_words": max(words or [0]), "cards_over_20_words": sum(w > 20 for w in words),
        "facts_covered": round(sum(norm(f) in joined for f in exp.get("facts", [])) / max(1, len(exp.get("facts", []))), 3),
        "privacy_leaks": leaks, "generic_phrases": sorted(set(generic)), "deterministic_flags": len(flags),
        "check_failures": len(fails), "questions": interp.get("questions", []),
        "understanding": interp, "postcards": cards, "check": check, "notes": exp.get("notes", ""),
    }


def aggregate(results: list[dict]) -> dict:
    ok = [r for r in results if "error" not in r]
    n = max(1, len(ok))
    return {"letters": len(results), "errors": len(results) - len(ok),
            "cards_in_range": round(sum(r["cards_in_range"] for r in ok) / n, 3),
            "source_verbatim": round(sum(r["source_verbatim"] for r in ok) / n, 3),
            "facts_covered": round(sum(r["facts_covered"] for r in ok) / n, 3),
            "privacy_leaks": sum(len(r["privacy_leaks"]) for r in ok),
            "generic_phrases": sum(len(r["generic_phrases"]) for r in ok),
            "cards_over_20_words": sum(r["cards_over_20_words"] for r in ok),
            "check_failures": sum(r["check_failures"] for r in ok),
            "deterministic_flags": sum(r["deterministic_flags"] for r in ok)}


def regressions(cur: dict, base: dict) -> list[str]:
    out = []
    for k, tol in [("source_verbatim", 0.05), ("facts_covered", 0.05), ("cards_in_range", 0.0)]:
        if cur[k] < base[k] - tol:
            out.append(f"{k} fell from {base[k]} to {cur[k]}")
    for k in ("privacy_leaks", "generic_phrases", "check_failures", "cards_over_20_words", "errors"):
        if cur[k] > base[k]:
            out.append(f"{k} rose from {base[k]} to {cur[k]}")
    if cur["privacy_leaks"] > 0 and not any("privacy_leaks" in o for o in out):
        out.append(f"privacy_leaks is {cur['privacy_leaks']} (must be 0)")
    return out


def write_report(folder: str, results: list[dict], summary: dict, regress: list[str]) -> None:
    os.makedirs(folder, exist_ok=True)
    json.dump({"summary": summary, "regressions": regress, "results": results}, open(os.path.join(folder, "summary.json"), "w"),
              indent=2, ensure_ascii=False)
    with open(os.path.join(folder, "ratings.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["letter", "card", "text", "source", "faithful (1-5)", "in the writer's voice (1-5)", "dignity (1-5)", "notes"])
        for r in results:
            for i, c in enumerate(r.get("postcards", [])):
                w.writerow([r["id"], i + 1, c["text"], c["source"], "", "", "", ""])
    L = [f"# Evaluation report, {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC", "",
         "Models: " + "; ".join(f"{r} `{', '.join(x['target'] for x in v) or 'none'}`" for r, v in llm.describe().items()) + ".", ""]
    L += ["## Summary", "", "| Measure | Value |", "| --- | --- |"] + [f"| {k} | {v} |" for k, v in summary.items()]
    L += ["", "## Regressions against the baseline", ""] + ([f"- {x}" for x in regress] or ["None."])
    for r in results:
        L += ["", f"## {r['id']}{' (invented)' if r.get('invented') else ''}", ""]
        if "error" in r:
            L += [f"Error: {r['error']}"]
            continue
        L += [f"Centre: {r['understanding']['centre']}", "", f"Key moment: {r['understanding']['key_moment']}", "",
              f"Cards {r['cards']} · verbatim sources {r['source_verbatim']} · facts covered {r['facts_covered']} · "
              f"check failures {r['check_failures']} · leaks {r['privacy_leaks'] or 'none'} · generic {r['generic_phrases'] or 'none'}", ""]
        L += [f"{i + 1}. {c['text']}" for i, c in enumerate(r["postcards"])]
        if r["notes"]:
            L += ["", f"Reviewer notes: {r['notes']}"]
    open(os.path.join(folder, "report.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--letters", default=os.path.join(os.path.dirname(__file__), "letters"))
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "reports"))
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--save-baseline", action="store_true")
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--allow-training-providers", action="store_true",
                    help="let free tiers that train on data (Gemini, Mistral) see the INVENTED letters only")
    a = ap.parse_args(argv)
    if a.allow_training_providers:
        get_settings().allow_training_providers = True
    if a.fake:
        from tests.fakes import FakeClaude
        set_claude(FakeClaude())
    results = []
    for fx in load_letters(a.letters):
        try:
            results.append(run_one(fx))
            print(f"✓ {fx['id']}")
        except AIError as e:
            results.append({"id": fx["id"], "error": e.message})
            print(f"✗ {fx['id']}: {e.message}")
    summary = aggregate(results)
    base = json.load(open(a.baseline))["summary"] if a.baseline and os.path.exists(a.baseline) else None
    regress = regressions(summary, base) if base else []
    folder = os.path.join(a.out, datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
    write_report(folder, results, summary, regress)
    if a.save_baseline:
        json.dump({"summary": summary}, open(os.path.join(a.out, "baseline.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))
    print(f"Report: {folder}/report.md")
    if regress:
        print("REGRESSIONS:\n- " + "\n- ".join(regress))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
