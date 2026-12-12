"""Human review decisions, persisted outside the UI (one JSON file per item, atomic writes).

A decision is bound to the exact content it was made on (scenario content hash + source hash +
runtime profile). If any of those change, the decision is reported as STALE and must be redone.
Kinds: 'scenario' (accept / reject / edit) and 'mutant' (equivalent / real-gap / defer).
"""
from __future__ import annotations

import json
import os
import time

from . import config, runner


def _path(item_id: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in item_id)
    return os.path.join(config.REVIEW_DIR, safe + ".json")


def binding(scenario=None) -> dict:
    return {"source_hash": runner.source_hash(runner.original_source()),
            "profile": runner.profile_id(),
            "scenario_hash": scenario.content_hash() if scenario is not None else None}


def save(item_id: str, kind: str, decision: str, reviewer: str, note: str = "", scenario=None,
         extra: dict | None = None) -> dict:
    rec = {"id": item_id, "kind": kind, "decision": decision, "reviewer": reviewer or "anonymous",
           "note": note, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "binding": binding(scenario)}
    if extra:
        rec.update(extra)
    p = _path(item_id)
    history = []
    if os.path.exists(p):
        with open(p) as fh:
            old = json.load(fh)
        history = old.get("history", []) + [{k: v for k, v in old.items() if k != "history"}]
    rec["history"] = history
    tmp = p + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(rec, fh, indent=1)
    os.replace(tmp, p)
    return rec


def load_all() -> dict:
    out = {}
    for f in os.listdir(config.REVIEW_DIR):
        if f.endswith(".json"):
            with open(os.path.join(config.REVIEW_DIR, f)) as fh:
                rec = json.load(fh)
            out[rec["id"]] = rec
    return out


def is_stale(rec: dict, scenario=None) -> bool:
    b = binding(scenario)
    old = rec.get("binding", {})
    return any(old.get(k) != b[k] for k in ("source_hash", "profile")) or (
        scenario is not None and old.get("scenario_hash") != b["scenario_hash"])
