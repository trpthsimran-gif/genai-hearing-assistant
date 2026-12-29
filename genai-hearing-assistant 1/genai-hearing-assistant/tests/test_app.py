import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import api, pipeline, worker
from app.ai import FakeAI
from app.guardrails import check_answer, check_facts
from app.models import Fact, StepAnswer
from app.steps import NEED_MORE, SUPPORTS_DISABLED, SUPPORTS_NOT_DISABLED, decide
from app.store import now
from app.transcript import BadTranscript, parse
from scripts.load_regulations import cut_into_pieces

DATA = Path(__file__).parent.parent / "data"


@pytest.fixture
def store():
    api.store.cache_clear()
    return api.store()


def run(name, store):
    text = (DATA / "transcripts" / name).read_text("utf-8")
    assert pipeline.process("c1", name, lambda: text, FakeAI(), store) == "DONE"
    return store.get("c1")


# ---- whole flow, on the three sample files ----
@pytest.mark.parametrize("name,suggestion,step", [
    ("case-001-back-injury.txt", SUPPORTS_DISABLED, 5),
    ("case-002-still-working.txt", SUPPORTS_NOT_DISABLED, 1),
    ("case-003-missing-evidence.txt", NEED_MORE, 2),
])
def test_samples(store, name, suggestion, step):
    case = run(name, store)
    assert (case["suggestion"], case["decided_at"]) == (suggestion, step)


def test_private_details_never_reach_ai_or_database(store):
    saved = json.dumps(run("case-001-back-injury.txt", store), default=str)
    assert "000-12-3456" not in saved and "555-010-1234" not in saved
    assert "[SSN HIDDEN]" in saved


# ---- the legal rule ----
@pytest.mark.parametrize("answers,expected", [
    (["YES"], (SUPPORTS_NOT_DISABLED, 1)),
    (["NO"], (None, None)),
    (["NO", "NO"], (SUPPORTS_NOT_DISABLED, 2)),
    (["NO", "YES", "YES"], (SUPPORTS_DISABLED, 3)),
    (["NO", "YES", "NO", "YES"], (SUPPORTS_NOT_DISABLED, 4)),
    (["NO", "YES", "NO", "NO", "YES"], (SUPPORTS_NOT_DISABLED, 5)),
    (["NO", "YES", "NO", "NO", "NO"], (SUPPORTS_DISABLED, 5)),
    (["NO", "UNCLEAR", "YES"], (NEED_MORE, 2)),
])
def test_decide(answers, expected):
    assert decide(answers) == expected


# ---- guardrails ----
LINES = parse("JUDGE: Do you work now?\nCLAIMANT: No, I stopped working in May.")


def test_invented_quote_is_removed_and_wrong_line_is_fixed():
    good = Fact(step=1, statement="x", line=1, quote="I stopped working in May")
    fake = Fact(step=1, statement="x", line=2, quote="I work every day")
    kept, dropped = check_facts([good, fake], LINES)
    assert dropped == 1 and len(kept) == 1 and kept[0]["line"] == 2


def test_answer_without_proof_becomes_unclear():
    answer = StepAnswer(answer="YES", reasoning="x", fact_ids=["F99"], regulation_ids=["r1"],
                        missing_information=[])
    checked = check_answer(answer, [{"id": "F1"}], [{"id": "r1"}])
    assert checked["answer"] == "UNCLEAR" and checked["warning"] and checked["fact_ids"] == []


# ---- repeated events and errors ----
def test_same_event_twice_is_done_once(store):
    run("case-002-still-working.txt", store)
    assert pipeline.process("c1", "x", lambda: 1 / 0, FakeAI(), store) == "SKIP"


def test_second_copy_waits_but_stuck_case_is_picked_up(store):
    assert store.claim("c2", "x")[0] == "START"
    assert store.claim("c2", "x")[0] == "BUSY"
    store.update("c2", {"started_at": now() - timedelta(minutes=16)})
    assert store.claim("c2", "x") == ("START", 2)


def test_temporary_error_retries_three_times(store):
    results = [pipeline.process("c3", "x", lambda: 1 / 0, FakeAI(), store) for _ in range(4)]
    assert results == ["RETRY", "RETRY", "FAILED", "SKIP"]


def test_bad_file_fails_at_once(store):
    assert pipeline.process("c4", "x", lambda: "hello", FakeAI(), store) == "FAILED"
    with pytest.raises(BadTranscript):
        parse("")


def test_worker_reads_cloud_storage_event(store, monkeypatch):
    text = (DATA / "transcripts/case-002-still-working.txt").read_bytes()

    class Storage:
        def bucket(self, name): return self
        def blob(self, name, generation): return self
        def download_as_bytes(self): return text

    monkeypatch.setattr(worker, "parts", lambda: (Storage(), FakeAI(), store))
    client = TestClient(worker.app)
    event = {"bucket": "b", "name": "transcripts/a b.txt", "generation": "7", "size": "100"}
    assert client.post("/", json=event).text == "DONE"
    assert client.post("/", json=event).text == "SKIP"
    assert store.get("a-b-7")["status"] == "DONE"
    assert client.post("/", json={**event, "name": "other/a.txt"}).text == "ignored"
    store.claim("busy-1", "x")
    assert client.post("/", json={**event, "name": "transcripts/busy.txt", "generation": "1"}).status_code == 503


# ---- web API ----
def test_upload_then_review(store):
    client = TestClient(api.app)
    text = (DATA / "transcripts/case-001-back-injury.txt").read_text("utf-8")
    assert client.post("/api/upload", json={"filename": "a.pdf", "text": "x"}).status_code == 400
    assert client.post("/api/upload", json={"filename": "a.txt", "text": text}).status_code == 202
    case = client.get("/api/cases").json()["cases"][0]
    url = f"/api/cases/{case['id']}"
    body = {"reviewer": "Judge A", "decision": "CHANGED", "note": "Check step 5 again."}
    assert client.post(url + "/review", json=body).status_code == 200
    assert client.get(url).json()["reviews"][0]["note"] == "Check step 5 again."
    assert client.post("/api/cases/none/review", json=body).status_code == 409


# ---- regulation loader ----
def test_regulation_xml_is_cut_into_pieces():
    xml = ("<X><DIV8 N='§ 404.1520' TYPE='SECTION'><HEAD>§ 404.1520   Evaluation of disability.</HEAD>"
           f"<P>(a) <I>General.</I> {'a' * 1000}</P><P>{'b' * 1000}</P></DIV8>"
           "<DIV8 N='404.9999'><HEAD>Other</HEAD><P>no</P></DIV8></X>").encode()
    pieces = cut_into_pieces(xml, "test")
    assert [p["id"] for p in pieces] == ["404.1520-01", "404.1520-02"]
    assert pieces[0]["title"] == "20 CFR 404.1520: Evaluation of disability."
