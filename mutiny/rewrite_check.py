"""Rewrite check: run a candidate implementation on every scenario and compare it with the COBOL
reference, using the same comparison as mutation testing. This is the migration use case: once the
suite is strong, any rewrite (hand-written, vendor tool, or AI) is checked against it."""
from __future__ import annotations

import importlib.util
import json
import os

from . import config, engine, runner, scenario


def load_candidate(path: str):
    spec = importlib.util.spec_from_file_location("candidate", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.run


def check(candidate_path: str, suites=("rules", "gemini_guided", "gemini_blind", "edited", "gemini_hunt"),
          include_sample=True, extra=None) -> dict:
    run = load_candidate(candidate_path)
    scs = ([scenario.from_sample(config.CARDDEMO_HOME)] if include_sample else [])
    for s in suites:
        scs += engine.load_suite(s)
    scs += extra or []
    rows = []
    for sc in scs:
        ref = runner.execute(runner.original_source(), sc)
        try:
            cand = run(sc.dd_texts())
        except Exception as e:  # noqa: BLE001 - a crashing candidate is a finding, not a tool failure
            cand = runner.Observation("crash", None, {}, detail=f"{type(e).__name__}: {e}")
        diffs = runner.compare(ref, cand)
        rows.append({"scenario": sc.id, "title": sc.title, "origin": sc.origin,
                     "agree": not diffs, "diffs": [d.__dict__ for d in diffs[:4]],
                     "cobol": f"{ref.status}/RC {ref.rc}", "candidate": f"{cand.status}/RC {cand.rc}",
                     "candidate_detail": cand.detail})
    out = {"candidate": os.path.basename(candidate_path), "scenarios": len(rows),
           "agree": sum(r["agree"] for r in rows), "rows": rows}
    with open(os.path.join(config.RESULTS_DIR, "rewrite_check.json"), "w") as fh:
        json.dump(out, fh, indent=1, default=str)
    return out


def print_report(out: dict):
    print(f"Rewrite check: {out['candidate']} vs COBOL reference: "
          f"{out['agree']}/{out['scenarios']} scenarios agree")
    for r in out["rows"]:
        if not r["agree"]:
            print(f"  DIFFERS  {r['scenario']}  ({r['title'][:50]})  COBOL {r['cobol']} vs rewrite {r['candidate']}")
            for d in r["diffs"]:
                print(f"           {d['surface']}: {str(d['detail'])[:110]}")
