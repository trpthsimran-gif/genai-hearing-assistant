"""Give the app hearings with known answers, and score it like an exam.

Real AI, all 40 cases:     python -m evals.run_eval
Real AI, quick set:        python -m evals.run_eval --set smoke
Free check with fake AI:   LOCAL_MODE=1 python -m evals.run_eval

Exit code: 0 = passed, 1 = quality too low, 2 = could not measure properly.
Cloud Build stops the deploy when the code is not 0.
"""
import argparse
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from app import config, pipeline
from app.steps import NEED_MORE

HERE = Path(__file__).parent
MAX_ERROR_RATE = 0.10

# For each step, the search should bring back at least one of these sections.
RIGHT_RULES = {
    1: {"404.1571", "404.1572", "404.1573", "404.1574"},
    2: {"404.1509", "404.1521", "404.1522"},
    3: {"404.1525", "404.1526"},
    4: {"404.1545", "404.1560", "404.1565"},
    5: {"404.1560", "404.1563", "404.1564", "404.1566", "404.1567", "404.1568"},
}


def run_case(case, ai, store) -> dict:
    row = {"id": case["id"], "group": case["group"], "expected": case["suggestion"],
           "expected_answers": case["answers"], "error": ""}
    try:
        got = pipeline.analyse(case["transcript"], ai, store)
    except Exception as error:  # one broken case must not stop the whole exam
        return {**row, "error": f"{type(error).__name__}: {error}"[:300]}
    return {**row, "got": got["suggestion"], "got_answers": [s["answer"] for s in got["steps"]],
            "reasons": [s["reasoning"] for s in got["steps"]],
            "rules_found": [bool(RIGHT_RULES[s["step"]] & set(s["searched_sections"])) for s in got["steps"]],
            "facts_kept": len(got["facts"]), "facts_false": got["dropped_facts"]}


def share(good, total) -> float:
    return good / total if total else 0.0


def likely_range(good, total) -> tuple[float, float]:
    """95% Wilson range: where the true score probably is. Few cases = wide range."""
    if not total:
        return 0.0, 1.0
    z, p = 1.96, good / total
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    spread = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return max(0.0, middle - spread), min(1.0, middle + spread)


def score(rows) -> dict:
    done = [r for r in rows if not r["error"]]
    right = sum(r["got"] == r["expected"] for r in done)
    steps = [(want, r["got_answers"][i] if i < len(r["got_answers"]) else None)
             for r in done for i, want in enumerate(r["expected_answers"])]
    rules = [found for r in done for found in r["rules_found"]]
    false = sum(r["facts_false"] for r in done)
    facts = false + sum(r["facts_kept"] for r in done)
    # The worst mistake: saying "disabled" when it is "not disabled", or the reverse.
    opposite = sum(r["got"] != r["expected"] and NEED_MORE not in (r["got"], r["expected"]) for r in done)
    # Also bad: giving a result when evidence is missing.
    guessed = sum(r["expected"] == NEED_MORE and r["got"] != NEED_MORE for r in done)
    return {"cases": len(rows), "errors": len(rows) - len(done),
            "suggestion_accuracy": share(right, len(done)),
            "suggestion_range": likely_range(right, len(done)),
            "step_accuracy": share(sum(a == b for a, b in steps), len(steps)),
            "rule_found": share(sum(rules), len(rules)),
            "false_quote": share(false, facts), "facts": facts,
            "opposite_result": share(opposite, len(done)), "guessed_when_missing": guessed}


def problems(scores, limits) -> list[str]:
    found = []
    for name, limit in limits.items():
        key, kind = name.rsplit("_", 1)
        value = scores[key]
        if (kind == "min" and value < limit) or (kind == "max" and value > limit):
            found.append(f"{key} is {value:.0%}, the limit is {kind} {limit:.0%}")
    if not scores["facts"]:
        found.append("the AI found no facts at all")
    return found


def report(scores, rows, failed, model) -> str:
    low, high = scores["suggestion_range"]
    out = [f"# Evaluation report", "", f"Model: {model}",
           f"Result: {'FAILED' if failed else 'PASSED'}", "",
           "| Score | Value |", "|---|---|",
           f"| Cases (errors) | {scores['cases']} ({scores['errors']}) |",
           f"| Right final suggestion | {scores['suggestion_accuracy']:.0%} (likely {low:.0%} to {high:.0%}) |",
           f"| Right answer per step | {scores['step_accuracy']:.0%} |",
           f"| Search found a right rule | {scores['rule_found']:.0%} |",
           f"| False quotes | {scores['false_quote']:.0%} |",
           f"| Opposite result | {scores['opposite_result']:.0%} |",
           f"| Guessed when evidence was missing | {scores['guessed_when_missing']} |", "",
           "| Group | Right |", "|---|---|"]
    for group in dict.fromkeys(r["group"] for r in rows):
        mine = [r for r in rows if r["group"] == group]
        out.append(f"| {group} | {sum(r.get('got') == r['expected'] for r in mine)}/{len(mine)} |")
    out += ["", "## Problems"] + [f"- {p}" for p in failed] if failed else []
    wrong = [r for r in rows if r.get("got") != r["expected"] or r["error"]]
    if wrong:
        out += ["", "## Wrong cases"]
        for r in wrong:
            if r["error"]:
                out.append(f"- **{r['id']}** error: {r['error']}")
                continue
            place = next((i for i, w in enumerate(r["expected_answers"])
                          if i >= len(r["got_answers"]) or r["got_answers"][i] != w), 0)
            why = r["reasons"][place] if place < len(r["reasons"]) else "stopped too early"
            out.append(f"- **{r['id']}** step {place + 1}: expected {r['expected_answers']}, "
                       f"got {r['got_answers']}. AI's reason: {why}")
    return "\n".join(out) + "\n"


def get_parts():
    if config.LOCAL_MODE:
        from app.ai import FakeAI
        from app.api import store
        return FakeAI(), store()
    from app.ai import GeminiAI
    from app.store import FirestoreStore
    return GeminiAI(), FirestoreStore()


def main(argv=None) -> int:
    options = argparse.ArgumentParser()
    options.add_argument("--set", choices=["all", "smoke", "off"], default="all")
    options.add_argument("--workers", type=int, default=4)
    args = options.parse_args(argv)
    if args.set == "off":
        print("Evaluation is switched off.")
        return 0

    cases = [json.loads(x) for x in (HERE / "cases.jsonl").read_text("utf-8").splitlines()]
    cases = [c for c in cases if args.set == "all" or c["smoke"]]
    ai, store = get_parts()
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(lambda c: run_case(c, ai, store), cases))

    scores = score(rows)
    failed = problems(scores, json.loads((HERE / "limits.json").read_text("utf-8")))
    model = "FAKE word matching, these scores mean nothing" if config.LOCAL_MODE else config.GEN_MODEL
    text = report(scores, rows, failed, model)
    print(text)

    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    name = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    (folder / f"{name}.md").write_text(text, "utf-8")
    (folder / f"{name}.json").write_text(json.dumps({"model": model, "scores": scores, "rows": rows}, indent=1), "utf-8")

    if scores["errors"] > MAX_ERROR_RATE * len(rows):
        print("Too many errors, so the scores cannot be trusted.")
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
