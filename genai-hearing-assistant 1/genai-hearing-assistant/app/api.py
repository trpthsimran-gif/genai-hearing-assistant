"""Service 2: the web page and API that the judge uses."""
import json
import logging
import re
import time
from functools import lru_cache
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse

from app import config, pipeline
from app.models import Review, Upload

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Hearing assistant")
HERE = Path(__file__).parent


@lru_cache
def store():
    if not config.LOCAL_MODE:
        from app.store import FirestoreStore
        return FirestoreStore()
    from app.ai import FakeAI
    from app.store import MemoryStore
    memory = MemoryStore()
    regs = json.loads((HERE.parent / "data/regulations_sample.json").read_text("utf-8"))
    for reg in regs:
        reg["embedding"] = FakeAI().embed(reg["title"] + " " + reg["text"], is_question=False)
    memory.replace_regulations(regs)
    return memory


@app.get("/")
def page():
    return FileResponse(HERE / "static/index.html")


@app.get("/api/cases")
def list_cases():
    return {"local": config.LOCAL_MODE, "cases": store().list()}


@app.get("/api/cases/{case_id}")
def get_case(case_id: str):
    case = store().get(case_id)
    if not case:
        raise HTTPException(404, "Case not found")
    return {"id": case_id, **case}


@app.post("/api/upload", status_code=202)
def upload(body: Upload, background: BackgroundTasks):
    if not body.filename.lower().endswith(".txt"):
        raise HTTPException(400, "Please upload a .txt file")
    if len(body.text.encode()) > config.MAX_FILE_BYTES:
        raise HTTPException(413, "File is too large")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", body.filename[:-4]).strip("-") or "transcript"
    name = f"transcripts/{stem}-{int(time.time())}.txt"

    if config.LOCAL_MODE:  # no bucket here, so run the pipeline directly
        from app.ai import FakeAI
        background.add_task(pipeline.process, pipeline.make_case_id(name, "1"), name,
                            lambda: body.text, FakeAI(), store())
    else:  # only save the file; the bucket event starts the worker
        from google.cloud import storage
        blob = storage.Client(project=config.PROJECT_ID).bucket(config.BUCKET).blob(name)
        blob.upload_from_string(body.text, content_type="text/plain; charset=utf-8",
                                if_generation_match=0)
    return {"file": name}


@app.post("/api/cases/{case_id}/review")
def review(case_id: str, body: Review):
    if not store().add_review(case_id, body.model_dump()):
        raise HTTPException(409, "This case is not ready for review")
    return {"ok": True}
