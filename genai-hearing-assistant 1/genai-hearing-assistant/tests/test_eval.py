import json

import pytest

from app.models import Fact, FactList, StepAnswer
from app.steps import NEED_MORE, SUPPORTS_DISABLED, decide
from app.transcript import parse
from evals import make_cases, run_eval

CASES = make_cases.build()


class PerfectAI:
    """Knows the answer sheet. Used only to prove that the scoring is right."""
    broken = False   # True = always says YES, like a bad model

    def __init__(self):
        self.key = {}

    def extract_facts(self, text):
        case = next(c for c in CASES if as_text(c) == text)
        line = parse(case["transcript"])[1]
        # The statement carries the case id, so later steps can find the answer sheet.
        return FactList(summary="x", facts=[Fact(step=1, statement=case["id"], line=2, quote=line["text"])])

    def answer_step(self, step, facts, regs):
        case = next(c for c in CASES if c["id"] == facts[0]["statement"])
        answers = case["answers"]
        answer = "YES" if self.broken else answers[step - 1] if step <= len(answers) else "UNCLEAR"
        return StepAnswer(answer=answer, reasoning="x", fact_ids=["F1"],
                          regulation_ids=[regs[0]["id"]], missing_information=[])

    def embed(self, text, is_question):
        return []


def as_text(case):
    from app.transcript import as_text as make
    return make(parse(case["transcript"]))


class Rules:
    def search(self, vector, limit):
        return [{"id": f"{s}-01", "title": "", "text": "", "source": ""}
                for s in ("404.1572", "404.1521", "404.1525", "404.1560")]


def use(monkeypatch, tmp_path, ai):
    for name in ("cases.jsonl", "limits.json"):
        (tmp_path / name).write_text((run_eval.HERE / name).read_text("utf-8"), "utf-8")
    monkeypatch.setattr(run_eval, "HERE", tmp_path)
    monkeypatch.setattr(run_eval, "get_parts", lambda: (ai, Rules()))


def test_answer_sheet_agrees_with_the_legal_rule():
    assert len({c["transcript"] for c in CASES}) == len(CASES) == 40
    for case in CASES:
        assert decide(case["answers"]) == (case["suggestion"], len(case["answers"])), case["id"]


def test_saved_file_is_up_to_date():
    saved = (run_eval.HERE / "cases.jsonl").read_text("utf-8").splitlines()
    assert [json.loads(x) for x in saved] == CASES


def test_quick_set_has_every_group():
    assert {c["group"] for c in CASES if c["smoke"]} == {c["group"] for c in CASES}


def test_good_ai_passes(monkeypatch, tmp_path, capsys):
    use(monkeypatch, tmp_path, PerfectAI())
    assert run_eval.main([]) == 0
    assert "PASSED" in capsys.readouterr().out


def test_bad_ai_is_blocked(monkeypatch, tmp_path, capsys):
    ai = PerfectAI()
    ai.broken = True
    use(monkeypatch, tmp_path, ai)
    assert run_eval.main(["--set", "smoke"]) == 1
    assert "opposite_result" in capsys.readouterr().out


def test_many_errors_means_not_measured(monkeypatch, tmp_path):
    class Down(PerfectAI):
        def extract_facts(self, text): raise RuntimeError("Gemini is down")
    use(monkeypatch, tmp_path, Down())
    assert run_eval.main([]) == 2


def test_scores_by_hand():
    base = {"error": "", "group": "g", "id": "a", "rules_found": [True, False], "facts_kept": 3, "facts_false": 1}
    rows = [{**base, "expected": SUPPORTS_DISABLED, "got": SUPPORTS_DISABLED, "expected_answers": ["NO", "YES"], "got_answers": ["NO", "YES"]},
            {**base, "expected": NEED_MORE, "got": SUPPORTS_DISABLED, "expected_answers": ["NO", "UNCLEAR"], "got_answers": ["NO", "NO"]}]
    s = run_eval.score(rows)
    assert (s["suggestion_accuracy"], s["step_accuracy"], s["rule_found"], s["false_quote"]) == (0.5, 0.75, 0.5, 0.25)
    assert s["opposite_result"] == 0 and s["guessed_when_missing"] == 1
    assert run_eval.likely_range(32, 40) == pytest.approx((0.652, 0.895), abs=0.002)
