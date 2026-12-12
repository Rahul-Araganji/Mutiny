"""Mutiny command line.

  python -m mutiny selftest              gate 1: reference run reproduces the published golden outputs
  python -m mutiny mutants               build + compile every mutant, show the frozen dev/hidden split
  python -m mutiny baseline              build and freeze the rule-based suite
  python -m mutiny generate guided       Gemini closes gaps left by the rules (dev mutants only)
  python -m mutiny generate blind        comparison arm: Gemini without mutant information
  python -m mutiny live [M17]            demo: one fresh Gemini request, proved by execution, nothing saved
  python -m mutiny rewrite-check         run a candidate rewrite on every scenario vs the COBOL reference
  python -m mutiny hunt                  Gemini hunts for inputs where the rewrite and COBOL disagree
  python -m mutiny export                portable test pack (inputs + COBOL-expected outputs) for any rewrite
  python -m mutiny evaluate              all arms on dev AND hidden mutants -> data/results/report.md
  MUTINY_REPLAY=1 python -m mutiny ...   replay cached Gemini answers only (no API calls)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import baseline, config, engine, mutants, runner, scenario


def cmd_selftest(_):
    sc = scenario.from_sample(config.CARDDEMO_HOME)
    runs = [runner.execute(runner.original_source(), sc, use_cache=False) for _ in range(2)]
    same = runs[0].to_dict() == runs[1].to_dict()
    gold = os.path.join(config.CARDDEMO_HOME, "legacy", "golden", "CBTRN02C")
    ok = same
    print(f"profile {runner.profile_id()}  status={runs[0].status} rc={runs[0].rc}")
    print(f"repeatable (two fresh runs identical): {'YES' if same else 'NO'}")
    for dd in ("TRANFILE", "DALYREJS", "ACCTFILE", "TCATBALF"):
        with open(os.path.join(gold, dd + ".txt"), encoding="latin-1") as fh:
            g = [l.rstrip("\r\n") for l in fh]
        m = g == runs[0].files[dd]
        ok &= m
        print(f"  {dd:9s} {len(runs[0].files[dd]):4d} records  {'MATCHES golden' if m else 'DIFFERS from golden'}")
    print("GATE 1:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def cmd_mutants(_):
    built = engine.built_mutants()
    split = mutants.load_split()
    print(f"split seed {split['seed']}, catalog {split['catalog_hash']}")
    orig = runner.original_source()
    for m in mutants.CATALOG:
        b = built[m.id]
        print(f"{m.id} [{split['split'][m.id]:6s}] {b['status']:15s} {m.operator:20s} {m.risk}")
        if b["status"] == "compiled":
            for l in mutants.diff_text(m, orig).split("\n")[1:]:
                print("      " + l)
    return 0


def cmd_baseline(_):
    suite = baseline.build()
    path = engine.save_suite("rules", suite)
    print(f"{baseline.BASELINE_VERSION}: {len(suite)} scenarios, "
          f"{sum(len(s.transactions) for s in suite)} transactions -> {path}")
    return 0


def cmd_generate(a):
    from . import loop
    rules = engine.load_suite("rules") or baseline.build()
    base = [scenario.from_sample(config.CARDDEMO_HOME)] + rules  # what a careful team already has
    if a.arm == "guided":
        dev = engine.eligible_ids("dev")
        m = engine.kill_matrix(base, dev)
        killed = engine.killed_by(m)
        rpath = os.path.join(config.RESULTS_DIR, "guided_results.json")
        prev = json.load(open(rpath)) if os.path.exists(rpath) else {}
        done = {k for k, v in prev.items() if v["status"] in ("killed", "unresolved")}
        targets = a.only or [i for i in dev if i not in killed and i not in done]
        print(f"sample + rules leave {len([i for i in dev if i not in killed])} dev mutants unresolved; "
              f"this run targets {targets}")
        def checkpoint(mid, res, new_scs):
            cur = json.load(open(rpath)) if os.path.exists(rpath) else {}
            cur[mid] = res
            with open(rpath + ".tmp", "w") as fh:
                json.dump(cur, fh, indent=1, default=str)
            os.replace(rpath + ".tmp", rpath)
            suite = [s for s in engine.load_suite("gemini_guided") if mid not in s.targets]
            engine.save_suite("gemini_guided", suite + new_scs)
        out = loop.guided(targets, base, on_done=checkpoint)
        # merge with earlier runs (one run per mutant is kept; re-targeting replaces it)
        kept = [s for s in engine.load_suite("gemini_guided") if not set(s.targets) & set(targets)]
        engine.save_suite("gemini_guided", kept + out["kept"])
        prev.update(out["results"])
        with open(rpath, "w") as fh:
            json.dump(prev, fh, indent=1, default=str)
        req = sum(len(r["requests"]) for r in out["results"].values())
        print(f"kept {len(out['kept'])} new scenarios using {req} Gemini requests")
        missed = [k for k, r in out["results"].items() if r["status"] == "gemini_unavailable"]
        if missed:
            print(f"INCOMPLETE: Gemini unavailable for {missed}; run the same command again to resume")
            return 3
    else:
        budget = a.requests
        if budget is None:
            p = os.path.join(config.RESULTS_DIR, "guided_results.json")
            budget = 4
            if os.path.exists(p):
                with open(p) as fh:
                    budget = max(1, sum(len(r["requests"]) for r in json.load(fh).values()))
        print(f"blind arm: {budget} requests")
        out = loop.blind(base, budget)
        failed = [x for x in out["log"] if "error" in x]
        if failed and len(out["kept"]) < len(engine.load_suite("gemini_blind")):
            print("INCOMPLETE: Gemini unavailable; the earlier, larger blind suite was left untouched")
            return 3
        engine.save_suite("gemini_blind", out["kept"])
        with open(os.path.join(config.RESULTS_DIR, "blind_results.json"), "w") as fh:
            json.dump(out["log"], fh, indent=1, default=str)
        print(f"kept {len(out['kept'])} scenarios")
        if failed:
            print("INCOMPLETE: Gemini unavailable; run the same command again to resume from the cache")
            return 3
    return 0


def cmd_live(a):
    from . import loop
    loop.live(a.mutant)
    return 0


def cmd_rewrite(a):
    from . import rewrite_check
    out = rewrite_check.check(a.candidate)
    rewrite_check.print_report(out)
    return 0


def cmd_hunt(a):
    from . import loop
    existing = [scenario.from_sample(config.CARDDEMO_HOME)] + (engine.load_suite("rules") or baseline.build())
    out = loop.hunt(a.candidate, existing)
    print(f"{len(out['found'])} differing scenarios found with {len(out['requests'])} Gemini requests "
          "(saved to suite gemini_hunt)")
    return 0


def cmd_export(a):
    from . import export
    out = export.export(a.out, a.approved_only)
    print(f"exported {out['scenarios']} scenarios to {out['dir']} (check any rewrite with check_pack.py)")
    return 0


def cmd_evaluate(a):
    from . import report
    return report.run(a)


def main(argv=None):
    p = argparse.ArgumentParser(prog="mutiny", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest").set_defaults(fn=cmd_selftest)
    sub.add_parser("mutants").set_defaults(fn=cmd_mutants)
    sub.add_parser("baseline").set_defaults(fn=cmd_baseline)
    g = sub.add_parser("generate")
    g.add_argument("arm", choices=["guided", "blind"])
    g.add_argument("--requests", type=int, default=None)
    g.add_argument("--only", nargs="*", help="dev mutant ids to target (default: all baseline survivors)")
    g.set_defaults(fn=cmd_generate)
    lv = sub.add_parser("live", help="demo: one fresh Gemini request for one planted fault (nothing saved)")
    lv.add_argument("mutant", nargs="?", default="M17")
    lv.set_defaults(fn=cmd_live)
    rw = sub.add_parser("rewrite-check", help="compare a candidate rewrite with the COBOL reference")
    rw.add_argument("candidate", nargs="?", default=os.path.join(config.MUTINY_DIR, "candidates", "cbtrn02c_modern.py"))
    rw.set_defaults(fn=cmd_rewrite)
    h = sub.add_parser("hunt", help="Gemini looks for inputs where a rewrite and the COBOL disagree")
    h.add_argument("candidate", nargs="?", default=os.path.join(config.MUTINY_DIR, "candidates", "cbtrn02c_modern.py"))
    h.set_defaults(fn=cmd_hunt)
    x = sub.add_parser("export", help="portable golden-master pack: inputs + COBOL-expected outputs")
    x.add_argument("--out", default=os.path.join(config.DATA_DIR, "pack"))
    x.add_argument("--approved-only", action="store_true")
    x.set_defaults(fn=cmd_export)
    e = sub.add_parser("evaluate")
    e.set_defaults(fn=cmd_evaluate)
    a = p.parse_args(argv)
    t = time.time()
    from .gemini_client import GeminiUnavailable
    try:
        rc = a.fn(a)
    except GeminiUnavailable as e:
        print(f"Gemini is not available: {e}\nCompleted results so far are kept; run again later, "
              "or use MUTINY_REPLAY=1 to replay cached answers.", file=sys.stderr)
        rc = 3
    print(f"[{time.time() - t:.1f}s]", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
