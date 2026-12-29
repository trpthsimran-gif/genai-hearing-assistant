"""Saves and reads data. FirestoreStore is the real one. MemoryStore is for local runs and tests."""
import threading
from datetime import datetime, timedelta, timezone

from app import config


def now() -> datetime:
    return datetime.now(timezone.utc)


def claim_rule(case: dict | None, filename: str) -> tuple[str, dict]:
    """Decide what to do when an event arrives. Cloud events can arrive twice, so this matters.

    START = process it, SKIP = already finished, BUSY = another copy is working on it now.
    """
    if case:
        if case["status"] in ("DONE", "FAILED"):
            return "SKIP", case
        fresh = now() - case["started_at"] < timedelta(minutes=config.LEASE_MINUTES)
        if case["status"] == "PROCESSING" and fresh:
            return "BUSY", case
    case = dict(case or {"filename": filename, "created_at": now(), "attempts": 0, "reviews": []})
    case.update(status="PROCESSING", started_at=now(), attempts=case["attempts"] + 1, error="")
    return "START", case


LIST_FIELDS = ["filename", "status", "created_at", "suggestion", "reviews"]


class MemoryStore:
    def __init__(self):
        self.cases, self.regs, self.lock = {}, [], threading.Lock()

    def claim(self, case_id, filename):
        with self.lock:
            action, case = claim_rule(self.cases.get(case_id), filename)
            self.cases[case_id] = case
            return action, case["attempts"]

    def update(self, case_id, values):
        with self.lock:
            self.cases[case_id] = {**self.cases[case_id], **values}

    def get(self, case_id):
        return self.cases.get(case_id)

    def list(self):
        rows = [{"id": k, **{f: v.get(f) for f in LIST_FIELDS}} for k, v in self.cases.items()]
        return sorted(rows, key=lambda r: r["created_at"], reverse=True)

    def add_review(self, case_id, review):
        with self.lock:
            case = self.cases.get(case_id)
            if not case or case["status"] != "DONE":
                return False
            case["reviews"] = case["reviews"] + [{**review, "at": now()}]
            return True

    def replace_regulations(self, chunks):
        self.regs = chunks

    def search(self, vector, limit):
        score = lambda r: sum(a * b for a, b in zip(vector, r["embedding"]))
        best = sorted(self.regs, key=score, reverse=True)[:limit]
        return [{k: r[k] for k in ("id", "title", "text", "source")} for r in best]


class FirestoreStore:
    def __init__(self):
        from google.cloud import firestore
        self.fs = firestore
        self.db = firestore.Client(project=config.PROJECT_ID)
        self.cases = self.db.collection("cases")
        self.regs = self.db.collection("regulations")

    def claim(self, case_id, filename):
        ref = self.cases.document(case_id)

        # A transaction means two copies of the app cannot claim the same case together.
        @self.fs.transactional
        def run(tx):
            action, case = claim_rule(ref.get(transaction=tx).to_dict(), filename)
            if action == "START":
                tx.set(ref, case)
            return action, case["attempts"]
        return run(self.db.transaction())

    def update(self, case_id, values):
        self.cases.document(case_id).update(values)

    def get(self, case_id):
        return self.cases.document(case_id).get().to_dict()

    def list(self):
        query = (self.cases.order_by("created_at", direction=self.fs.Query.DESCENDING)
                 .select(LIST_FIELDS).limit(50))
        return [{"id": d.id, **d.to_dict()} for d in query.stream()]

    def add_review(self, case_id, review):
        ref = self.cases.document(case_id)

        @self.fs.transactional
        def run(tx):
            case = ref.get(transaction=tx).to_dict()
            if not case or case["status"] != "DONE":
                return False
            # Reviews are added, never overwritten, so the full history stays.
            tx.update(ref, {"reviews": case["reviews"] + [{**review, "at": now()}]})
            return True
        return run(self.db.transaction())

    def replace_regulations(self, chunks):
        from google.cloud.firestore_v1.vector import Vector
        new_ids = {c["id"] for c in chunks}
        for start in range(0, len(chunks), 50):
            batch = self.db.batch()
            for chunk in chunks[start:start + 50]:
                data = {**chunk, "embedding": Vector(chunk["embedding"])}
                batch.set(self.regs.document(chunk["id"]), data)
            batch.commit()
        for ref in self.regs.list_documents():  # remove pieces left from an older load
            if ref.id not in new_ids:
                ref.delete()

    def search(self, vector, limit):
        from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
        from google.cloud.firestore_v1.vector import Vector
        found = self.regs.find_nearest(vector_field="embedding", query_vector=Vector(vector),
                                       distance_measure=DistanceMeasure.COSINE, limit=limit).get()
        rows = [d.to_dict() for d in found]
        return [{k: r[k] for k in ("id", "title", "text", "source")} for r in rows]
