"""Kill matrix: run every scenario on the original and on every mutant, record verdicts + evidence."""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from . import config, mutants, runner
from .scenario import Scenario, ScenarioError

_BUILT: dict | None = None


def built_mutants() -> dict:
    global _BUILT
    if _BUILT is None:
        _BUILT = mutants.build_all(runner.original_source())
    return _BUILT


def eligible_ids(which: str = "all") -> list[str]:
    """Distinct, compile-valid mutants in the requested split."""
    b = built_mutants()
    ids = [m.id for m in mutants.CATALOG if b[m.id]["status"] == "compiled"]
    if which == "dev":
        keep = set(mutants.dev_ids())
    elif which == "hidden":
        keep = set(mutants.hidden_ids())
    else:
        keep = set(ids)
    return [i for i in ids if i in keep]


def run_scenario(sc: Scenario, mutant_ids: list[str]) -> dict:
    """One scenario against the original and the given mutants."""
    t0 = time.time()
    orig = runner.original_source()
    try:
        ref = runner.execute(orig, sc)
    except ScenarioError as e:
        return {"scenario": sc.id, "invalid": e.problems, "verdicts": {}}
    b = built_mutants()
    verdicts = {}
    for mid in mutant_ids:
        obs = runner.execute(b[mid]["source"], sc, confirm_timeouts=True)
        v, diffs = runner.verdict(ref, obs)
        verdicts[mid] = {"verdict": v, "diffs": [asdict(d) for d in diffs[:3]]}
    return {"scenario": sc.id, "ref_status": ref.status, "ref_rc": ref.rc,
            "ref_counts": {dd: (len(v) if v is not None else None) for dd, v in ref.files.items()},
            "verdicts": verdicts, "seconds": round(time.time() - t0, 2)}


def kill_matrix(scenarios: list[Scenario], mutant_ids: list[str] | None = None) -> dict:
    mutant_ids = mutant_ids or eligible_ids("all")
    runner.harness_bin()
    built_mutants()
    with ThreadPoolExecutor(max_workers=config.WORKERS) as ex:
        rows = list(ex.map(lambda s: run_scenario(s, mutant_ids), scenarios))
    return {r["scenario"]: r for r in rows}


def killed_by(matrix: dict, scenario_ids=None) -> dict[str, list[str]]:
    """mutant -> scenarios that reproducibly distinguished it."""
    out: dict[str, list[str]] = {}
    for sid, row in matrix.items():
        if scenario_ids is not None and sid not in scenario_ids:
            continue
        for mid, v in row["verdicts"].items():
            if v["verdict"].startswith("killed"):
                out.setdefault(mid, []).append(sid)
    return out


# ------------------------------------------------------------------ suites on disk
def save_suite(name: str, scenarios: list[Scenario]):
    path = os.path.join(config.SUITES_DIR, name + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump([s.to_dict() for s in scenarios], fh, indent=1, default=str)
    os.replace(tmp, path)
    return path


def load_suite(name: str) -> list[Scenario]:
    path = os.path.join(config.SUITES_DIR, name + ".json")
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return [Scenario.from_dict(d) for d in json.load(fh)]
