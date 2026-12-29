"""Service 1: the worker. Eventarc calls it each time a file lands in the bucket."""
import logging
from functools import lru_cache

from fastapi import FastAPI, Request, Response

from app import config, pipeline
from app.transcript import BadTranscript

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Hearing worker")


@lru_cache
def parts():
    from google.cloud import storage
    from app.ai import GeminiAI
    from app.store import FirestoreStore
    return storage.Client(project=config.PROJECT_ID), GeminiAI(), FirestoreStore()


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/")
async def receive(request: Request):
    from fastapi.concurrency import run_in_threadpool
    return await run_in_threadpool(handle, await request.json())


def handle(event: dict) -> Response:
    name, generation = event["name"], str(event["generation"])
    if not name.startswith("transcripts/") or not name.lower().endswith(".txt"):
        return Response("ignored", 200)

    storage_client, ai, store = parts()

    def read_text() -> str:
        if int(event.get("size", 0)) > config.MAX_FILE_BYTES:
            raise BadTranscript("The file is too large.")
        blob = storage_client.bucket(event["bucket"]).blob(name, generation=int(generation))
        try:
            return blob.download_as_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise BadTranscript("The file is not UTF-8 text.")

    status = pipeline.process(pipeline.make_case_id(name, generation), name, read_text, ai, store)
    # A 5xx code tells Eventarc "send it again later". A 200 code tells it "finished".
    return Response(status, 503 if status in ("RETRY", "BUSY") else 200)
