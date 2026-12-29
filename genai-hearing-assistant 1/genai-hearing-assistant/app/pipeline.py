"""The main flow: transcript in, checked suggestion out."""
import logging
import re

from app import config, transcript
from app.guardrails import check_answer, check_facts
from app.steps import STEPS, decide
from app.store import now

log = logging.getLogger("pipeline")


def make_case_id(filename: str, generation: str) -> str:
    """Same file version = same id. That is how we notice a repeated event."""
    stem = filename.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return re.sub(r"[^A-Za-z0-9_-]+", "-", stem)[:80] + f"-{generation}"


def section_of(piece_id: str) -> str:
    """'404.1520b-03' and 'demo-404.1520b' both become '404.1520b'."""
    return re.search(r"404\.\d+[a-z]?", piece_id)[0]


def analyse(raw: str, ai, store) -> dict:
    lines = transcript.parse(raw)                                # 1. clean and hide private details
    found = ai.extract_facts(transcript.as_text(lines))          # 2. AI pulls out facts
    facts, dropped = check_facts(found.facts, lines)             # 3. we check every quote

    results, suggestion, decided_at = [], None, None
    for number, step in STEPS.items():
        step_facts = [f for f in facts if f["step"] == number]
        # 4. Find the regulation pieces closest in meaning to this question and these facts.
        search_text = step["question"] + " " + " ".join(f["statement"] for f in step_facts)
        regs = store.search(ai.embed(search_text, is_question=True), config.REGS_PER_STEP)
        if not regs:
            raise RuntimeError("No regulations are loaded. Run scripts/load_regulations.py first.")
        # 5. AI answers one small question. 6. We check the answer.
        # It sees every fact, because one fact can matter for more than one step.
        answer = check_answer(ai.answer_step(number, facts, regs), facts, regs)
        used = [r for r in regs if r["id"] in answer["regulation_ids"]]
        results.append({"step": number, "title": step["title"], "question": step["question"],
                        **answer, "regulations": used,
                        # Every section the search returned. The evaluation uses this.
                        "searched_sections": sorted({section_of(r["id"]) for r in regs})})
        # 7. Plain code, not the AI, joins the answers.
        suggestion, decided_at = decide([r["answer"] for r in results])
        if suggestion and answer["answer"] != "UNCLEAR" and decided_at == number:
            break  # the legal test ends here, so later steps are not needed

    return {"summary": found.summary, "lines": lines, "facts": facts, "dropped_facts": dropped,
            "steps": results, "suggestion": suggestion, "decided_at": decided_at,
            "model": "fake-local" if config.LOCAL_MODE else config.GEN_MODEL}


def process(case_id: str, filename: str, read_text, ai, store) -> str:
    """Runs one file safely. Returns DONE, SKIP, BUSY, RETRY or FAILED."""
    action, attempt = store.claim(case_id, filename)
    if action != "START":
        log.info("case=%s action=%s", case_id, action)
        return action
    try:
        result = analyse(read_text(), ai, store)
        store.update(case_id, {**result, "status": "DONE", "finished_at": now()})
        log.info("case=%s status=DONE suggestion=%s", case_id, result["suggestion"])
        return "DONE"
    except Exception as error:
        # A bad file will never work, so stop. Other errors may be temporary, so try again.
        stop = isinstance(error, transcript.BadTranscript) or attempt >= config.MAX_ATTEMPTS
        status = "FAILED" if stop else "RETRY"
        log.exception("case=%s status=%s attempt=%s", case_id, status, attempt)
        store.update(case_id, {"status": status, "error": str(error)[:500]})
        return status
