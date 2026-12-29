"""All settings in one place. Values come from environment variables."""
import os

PROJECT_ID = os.getenv("PROJECT_ID", "")
BUCKET = os.getenv("BUCKET", "")

# Model names change often, so they are settings and not fixed in the code.
GEN_MODEL = os.getenv("GEN_MODEL", "gemini-3.8-flash")
GEN_LOCATION = os.getenv("GEN_LOCATION", "global")
EMBED_MODEL = os.getenv("EMBED_MODEL", "gemini-embedding-001")
EMBED_LOCATION = os.getenv("EMBED_LOCATION", "us-central1")
EMBED_SIZE = 768  # must match the Firestore vector index

# LOCAL_MODE=1 runs everything on one machine with a fake AI. No cloud, no cost.
LOCAL_MODE = os.getenv("LOCAL_MODE") == "1"

MAX_FILE_BYTES = 500_000  # one Firestore document can hold at most 1 MiB
MAX_ATTEMPTS = 3        # give up on a file after this many failed tries
LEASE_MINUTES = 15      # after this, a stuck case may be picked up again
REGS_PER_STEP = 5       # how many regulation pieces to give the AI per step
