"""Export a portable golden-master test pack: for every scenario, the input files and the outputs the
COBOL reference produced. A rewrite in any language can be checked against it without GnuCOBOL:
produce the four output files + RC for each scenario, then run check_pack.py."""
from __future__ import annotations

import json
import os
import shutil

from . import config, engine, review_store, runner, scenario


def export(out_dir: str, only_approved: bool = False) -> dict:
    decisions = review_store.load_all()
    scs = [scenario.from_sample(config.CARDDEMO_HOME)] + engine.load_suite("rules")
    for name in ("gemini_guided", "gemini_blind", "edited", "gemini_hunt"):
        for s in engine.load_suite(name):
            d = decisions.get(s.id)
            if not only_approved or (d and d.get("decision") == "accept" and not review_store.is_stale(d, s)):
                scs.append(s)
    shutil.rmtree(out_dir, ignore_errors=True)
    manifest = []
    for s in scs:
        obs = runner.execute(runner.original_source(), s)
        base = os.path.join(out_dir, s.id)
        os.makedirs(os.path.join(base, "input"))
        os.makedirs(os.path.join(base, "expected"))
        for dd, text in s.dd_texts().items():
            with open(os.path.join(base, "input", dd + ".txt"), "w", newline="\n") as fh:
                fh.write(text)
        for dd, lines in obs.files.items():
            if lines is not None:
                with open(os.path.join(base, "expected", dd + ".txt"), "w", newline="\n", encoding="latin-1") as fh:
                    fh.write("".join(l + "\n" for l in lines))
        with open(os.path.join(base, "expected", "RC.txt"), "w") as fh:
            fh.write(f"{obs.rc}\n")
        manifest.append({"id": s.id, "title": s.title, "origin": s.origin, "rationale": s.rationale,
                         "content_hash": s.content_hash(), "expected_status": obs.status})
    with open(os.path.join(out_dir, "manifest.json"), "w") as fh:
        json.dump({"program": "CBTRN02C", "runtime_profile": runner.profile_id(),
                   "clock": runner.FROZEN_CLOCK, "scenarios": manifest}, fh, indent=1)
    shutil.copy(os.path.join(config.MUTINY_DIR, "scripts", "check_pack.py"), out_dir)
    return {"dir": out_dir, "scenarios": len(manifest)}
