"""Checks on the AI's work. The AI's word is never trusted without proof."""
import re

from app.models import Fact, StepAnswer


def _simple(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text.lower()).split())


def check_facts(facts: list[Fact], lines: list[dict]) -> tuple[list[dict], int]:
    """Keep a fact only if its quote really is in the transcript."""
    texts = {x["line"]: f" {_simple(x['text'])} " for x in lines}
    kept, dropped = [], 0
    for fact in facts:
        quote = _simple(fact.quote)
        found = None
        if len(quote.split()) >= 2:
            # Look at the line the AI named first, then at all other lines.
            order = [fact.line] + [n for n in texts if n != fact.line]
            found = next((n for n in order if f" {quote} " in texts.get(n, "")), None)
        if found is None:
            dropped += 1
            continue
        speaker = next(x["speaker"] for x in lines if x["line"] == found)
        kept.append({"id": f"F{len(kept) + 1}", "step": fact.step, "statement": fact.statement,
                     "line": found, "speaker": speaker, "quote": fact.quote})
    return kept, dropped


def check_answer(answer: StepAnswer, facts: list[dict], regulations: list[dict]) -> dict:
    """A YES or NO needs at least one real fact AND one real regulation behind it."""
    real_facts = {f["id"] for f in facts}
    real_regs = {r["id"] for r in regulations}
    result = answer.model_dump()
    result["fact_ids"] = [i for i in answer.fact_ids if i in real_facts]
    result["regulation_ids"] = [i for i in answer.regulation_ids if i in real_regs]
    result["warning"] = ""
    if answer.answer != "UNCLEAR" and not (result["fact_ids"] and result["regulation_ids"]):
        result["warning"] = (f"The AI said {answer.answer} but did not give a valid fact and a "
                             "valid regulation, so this was changed to UNCLEAR.")
        result["answer"] = "UNCLEAR"
    return result
