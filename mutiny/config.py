"""Paths and settings. Everything can be overridden with environment variables."""
import os

PKG_DIR = os.path.dirname(os.path.abspath(__file__))
MUTINY_DIR = os.path.dirname(PKG_DIR)                 # .../mutiny
PROJECT_ROOT = os.path.dirname(MUTINY_DIR)            # .../Code Red Hackathon

CARDDEMO_HOME = os.environ.get("CARDDEMO_HOME", os.path.join(MUTINY_DIR, "vendor", "aisdlc-carddemo"))
HARNESS_DIR = os.path.join(CARDDEMO_HOME, "legacy", "harness")
COPYBOOK_DIR = os.path.join(CARDDEMO_HOME, "app", "cpy")
ORIGINAL_SOURCE = os.path.join(CARDDEMO_HOME, "app", "cbl", "CBTRN02C.cbl")

# Linux-side dirs (fast, and BDB file locking behaves) - not on /mnt/c
CACHE_DIR = os.environ.get("MUTINY_CACHE", os.path.expanduser("~/.cache/mutiny"))
RUN_TMP = os.environ.get("MUTINY_TMP", "/tmp")

# Project-side dirs (results the team and the review screen read)
DATA_DIR = os.environ.get("MUTINY_DATA", os.path.join(MUTINY_DIR, "data"))
SUITES_DIR = os.path.join(DATA_DIR, "suites")
GEMINI_CACHE_DIR = os.path.join(DATA_DIR, "gemini_cache")
RESULTS_DIR = os.path.join(DATA_DIR, "results")
REVIEW_DIR = os.path.join(DATA_DIR, "review")
# .env next to the repo (mutiny/.env); the parent folder's .env also works
ENV_FILE = next((p for p in (os.path.join(MUTINY_DIR, ".env"), os.path.join(PROJECT_ROOT, ".env"))
                 if os.path.exists(p)), os.path.join(MUTINY_DIR, ".env"))

WORKERS = int(os.environ.get("MUTINY_WORKERS", "8"))

for _d in (CACHE_DIR, DATA_DIR, SUITES_DIR, GEMINI_CACHE_DIR, RESULTS_DIR, REVIEW_DIR):
    os.makedirs(_d, exist_ok=True)
