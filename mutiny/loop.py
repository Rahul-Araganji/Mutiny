"""The Gemini loop: AI proposes scenarios as data, the machine proves them by execution.

guided(): for each unresolved DEV mutant, one request at a time. Invalid data -> validation errors
          go back. Valid but not distinguishing -> both runs' observed outputs go back. At most
          MAX_ROUNDS requests per mutant. Anything that distinguishes is kept with its evidence.
blind():  the comparison arm. Same model, same prompt material, NO mutant information; only
          validity feedback. Same request budget as guided() used.
Hidden mutants are never run here.
"""
from __future__ import annotations

import json
import os
import time

from . import config, engine, gemini_client, mutants, prompts, runner
from .scenario import Scenario, ScenarioError

MAX_ROUNDS = 4
PARALLEL = int(os.environ.get("MUTINY_GEMINI_PARALLEL", "3"))
LOOP_LOG = os.path.join(config.RESULTS_DIR, "loop_log.jsonl")
import threading
_save_lock = threading.Lock()


def _log(entry):
    entry["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(LOOP_LOG, "a") as fh:
        fh.write(json.dumps(entry, default=str) + "\n")


def summary() -> dict:
    r = gemini_client.generate_json(prompts.summary_prompt(), prompts.SUMMARY_SCHEMA, "summary", 0.2)
    data = r["data"] or {}
    with open(os.path.join(config.RESULTS_DIR, "program_summary.json"), "w") as fh:
        json.dump(data, fh, indent=1)
    return data


def describe(obs: runner.Observation, limit=8) -> str:
    from .cobol import ACCOUNT, REJECT, TCATBAL
    if obs.status not in ("ok", "abend"):
        return f"status={obs.status} {obs.detail[:200]}"
    lines = [f"status={obs.status} return_code={obs.rc}"]
    rej = obs.files.get("DALYREJS") or []
    lines.append("rejects: " + (", ".join(
        f"{r['ID'].strip()}->{r['REASON']}" for r in map(REJECT.decode, rej[:limit])) or "none"))
    lines.append(f"posted transactions: {len(obs.files.get('TRANFILE') or [])}")
    accts = [ACCOUNT.decode(l) for l in (obs.files.get("ACCTFILE") or [])[:limit]]
    lines.append("accounts after: " + "; ".join(
        f"{a['ACCT_ID']}: bal={a['CURR_BAL']} cyc_credit={a['CURR_CYC_CREDIT']} cyc_debit={a['CURR_CYC_DEBIT']}"
        for a in accts))
    cats = [TCATBAL.decode(l) for l in (obs.files.get("TCATBALF") or [])[:limit]]
    lines.append("category balances after: " + "; ".join(
        f"({c['ACCT_ID']},{c['TYPE_CD']},{c['CAT_CD']})={c['BAL']}" for c in cats))
    return "\n".join(lines)


def _reach_note(sc, m) -> str:
    """Reach / infect / propagate feedback from the real execution trace of the original."""
    from . import trace
    try:
        if m.line not in trace.statement_lines():
            return f"\n(Line {m.line} is a data declaration; it matters only when values exceed its size.)"
        hit = m.line in trace.trace(sc)["lines"]
    except Exception:  # noqa: BLE001 - tracing is advisory
        return ""
    return (f"\nExecution trace: your scenario DID execute line {m.line}, so the change was reached "
            "but did not change any output (pick values where it computes differently, and make sure "
            "the difference reaches an output file)." if hit else
            f"\nExecution trace: your scenario NEVER executed line {m.line}. First make the program reach it.")


def _to_scenarios(raw: list, prefix: str, origin: str, targets: list) -> tuple[list, list]:
    good, problems = [], []
    for i, d in enumerate(raw or []):
        if not isinstance(d, dict):
            problems.append(f"scenario {i}: not an object")
            continue
        d = dict(d)
        d["id"] = f"{prefix}-{i + 1}"
        d["origin"], d["targets"] = origin, targets
        try:
            sc = Scenario.from_dict(d)
            p = sc.validate()
        except Exception as e:  # noqa: BLE001
            problems.append(f"scenario {i}: {type(e).__name__}: {e}")
            continue
        if p:
            problems.extend(f"scenario {i}: {x}" for x in p[:12])
        else:
            good.append(sc)
    return good, problems


def guided(target_ids: list[str], existing: list[Scenario], max_rounds: int = MAX_ROUNDS,
           progress=print, on_done=None) -> dict:
    dev = set(mutants.dev_ids())
    for mid in target_ids:  # checked before ANY call: hidden mutants must never reach Gemini
        assert mid in dev, f"{mid} is not a dev mutant - hidden mutants must never reach Gemini"
    built = engine.built_mutants()
    orig = runner.original_source()
    summ = summary()
    titles = [s.title for s in existing]
    def one(mid):
        kept = []
        m = mutants.BY_ID[mid]
        diff = mutants.diff_text(m, orig)
        feedback, res = "", {"mutant": mid, "status": "unresolved", "rounds": 0, "requests": [],
                             "scenarios": [], "equivalence_hypothesis": None}
        for rnd in range(1, max_rounds + 1):
            res["rounds"] = rnd
            try:
                r = gemini_client.generate_json(prompts.guided_prompt(summ, diff, titles, feedback),
                                                prompts.GUIDED_SCHEMA, f"guided:{mid}:r{rnd}", 0.4)
            except gemini_client.GeminiUnavailable as e:
                res["status"], res["error"] = "gemini_unavailable", str(e)
                progress(f"  {mid}: Gemini unavailable: {e}")
                break
            res["requests"].append(r["request_id"])
            data = r["data"] or {}
            if data.get("may_be_equivalent"):
                res["equivalence_hypothesis"] = data.get("equivalence_reason") or data.get("analysis")
                res["equivalence_votes"] = res.get("equivalence_votes", 0) + 1
            scs, problems = _to_scenarios(data.get("scenarios"), f"G-{mid}-r{rnd}", "gemini", [mid])
            if r.get("parse_error"):
                problems.insert(0, r["parse_error"])
            hit = None
            notes = []
            for sc in scs:
                ref = runner.execute(orig, sc)
                if ref.status not in ("ok", "abend"):
                    notes.append(f"{sc.id}: original program did not complete ({ref.status}): {ref.detail[:200]}")
                    continue
                obs = runner.execute(built[mid]["source"], sc, confirm_timeouts=True)
                v, diffs = runner.verdict(ref, obs)
                if v.startswith("killed"):
                    hit = (sc, v, diffs)
                    break
                notes.append(f"{sc.id} ({sc.title}) did NOT distinguish them. Both produced:\n"
                             + describe(ref) + _reach_note(sc, m))
            _log({"mutant": mid, "round": rnd, "valid": len(scs), "problems": problems[:20],
                  "killed": bool(hit), "request_id": r["request_id"], "cached": r.get("cached")})
            if hit:
                sc, v, diffs = hit
                res["status"] = "killed"
                res["scenarios"].append(sc.id)
                res["evidence"] = [d.__dict__ for d in diffs[:3]]
                kept.append(sc)
                progress(f"  {mid}: killed in round {rnd} by '{sc.title}' ({diffs[0].detail[:80]})")
                break
            if res.get("equivalence_votes", 0) >= 2:  # saves quota; a human still decides
                progress(f"  {mid}: Gemini twice judged it equivalent; stopping, left for human review")
                break
            feedback = "\n\nYOUR PREVIOUS ATTEMPT FAILED. Fix it:\n" + "\n".join(
                (problems + notes)[:20]) if (problems or notes) else ""
            if not scs and not problems:
                feedback = "\n\nYour previous answer contained no scenarios. Provide at least one."
        if res["status"] == "unresolved":
            progress(f"  {mid}: unresolved after {res['rounds']} rounds"
                     + (" (Gemini suggests it may be equivalent)" if res["equivalence_hypothesis"] else ""))
        if on_done:
            with _save_lock:
                on_done(mid, res, kept)
        return res, kept
    from concurrent.futures import ThreadPoolExecutor
    results, kept = {}, []
    with ThreadPoolExecutor(max_workers=PARALLEL) as ex:  # a few mutants at a time; each call is slow
        for mid, (res, k) in zip(target_ids, ex.map(one, target_ids)):
            results[mid] = res
            kept += k
    return {"results": results, "kept": kept, "summary": summ}


def live(mid: str, progress=print) -> bool:
    """One fresh, uncached Gemini request for one dev mutant, proved by running both programs.
    For demos: nothing is saved to the suites, so it can never change the published results."""
    assert mid in set(mutants.dev_ids()), f"{mid} is not a dev mutant - hidden mutants must never reach Gemini"
    m, orig = mutants.BY_ID[mid], runner.original_source()
    diff = mutants.diff_text(m, orig)
    progress(f"Planted fault {mid}: {m.risk}\n{diff}\n\nAsking {gemini_client.model_name()} live (not cached)...")
    r = gemini_client.generate_json(prompts.guided_prompt(summary(), diff, [], ""), prompts.GUIDED_SCHEMA,
                                    f"live:{mid}", 0.4, variant=time.time_ns())
    progress(f"Gemini answered in {r['latency_s']:.0f} s.")
    scs, problems = _to_scenarios((r["data"] or {}).get("scenarios"), f"L-{mid}", "gemini-live", [mid])
    for p in problems:
        progress(f"  rejected by validation: {p}")
    built = engine.built_mutants()[mid]["source"]
    caught = False
    for sc in scs:
        ref = runner.execute(orig, sc)
        v, diffs = runner.verdict(ref, runner.execute(built, sc, confirm_timeouts=True))
        progress(f"\nProposed test: {sc.title}\n  why: {sc.rationale}\n  result of running both programs: {v}")
        for d in diffs[:4]:
            progress(f"    {d.surface}: original vs planted fault: {d.detail}")
        caught |= v.startswith("killed")
    progress("\n" + ("CAUGHT: Gemini's test tells the two programs apart." if caught else
                     "NOT CAUGHT: this answer did not tell them apart. The machine decides, not the AI."))
    return caught


def blind(existing: list[Scenario], n_requests: int, per_request: int = 3, progress=print) -> dict:
    orig = runner.original_source()
    summ = summary()
    titles = [s.title for s in existing]
    kept, log = [], []
    for k in range(n_requests):
        try:
            r = gemini_client.generate_json(prompts.blind_prompt(summ, titles, per_request),
                                            prompts.BLIND_SCHEMA, f"blind:{k}", 0.4, variant=k)
        except gemini_client.GeminiUnavailable as e:
            progress(f"  blind request {k}: Gemini unavailable: {e}")
            log.append({"request": k, "error": str(e)})
            break
        scs, problems = _to_scenarios((r["data"] or {}).get("scenarios"), f"B-{k + 1}", "gemini-blind", [])
        ok = []
        for sc in scs:
            if runner.execute(orig, sc).status in ("ok", "abend"):
                ok.append(sc)
        kept.extend(ok)
        titles += [s.title for s in ok]
        log.append({"request": k, "valid": len(scs), "kept": len(ok), "problems": problems[:10]})
        progress(f"  blind request {k + 1}/{n_requests}: {len(ok)} usable scenarios")
    return {"kept": kept, "log": log}


def hunt(candidate_path: str, existing: list[Scenario], max_rounds: int = 3, progress=print) -> dict:
    """Differential testing of a rewrite: Gemini proposes, both programs run, differences are kept."""
    from . import rewrite_check
    run = rewrite_check.load_candidate(candidate_path)
    with open(candidate_path, encoding="utf-8") as fh:
        cand_src = fh.read()
    orig = runner.original_source()
    summ = summary()
    titles = [s.title for s in existing]
    feedback, found, requests = "", [], []
    for rnd in range(1, max_rounds + 1):
        r = gemini_client.generate_json(prompts.hunt_prompt(summ, cand_src, titles, feedback),
                                        prompts.BLIND_SCHEMA, f"hunt:r{rnd}", 0.5)
        requests.append(r["request_id"])
        scs, problems = _to_scenarios((r["data"] or {}).get("scenarios"), f"H-r{rnd}", "gemini-hunt", [])
        notes = []
        for sc in scs:
            ref = runner.execute(orig, sc)
            try:
                cand = run(sc.dd_texts())
            except Exception as e:  # noqa: BLE001
                cand = runner.Observation("crash", None, {}, detail=str(e))
            diffs = runner.compare(ref, cand)
            if diffs and ref.status in ("ok", "abend"):
                found.append({"scenario": sc, "diffs": [d.__dict__ for d in diffs[:4]]})
                progress(f"  round {rnd}: DIFFERENCE found by '{sc.title}': {diffs[0].detail[:90]}")
            else:
                notes.append(f"{sc.id} ({sc.title}): both programs agreed. COBOL output:\n{describe(ref)}")
        _log({"hunt_round": rnd, "valid": len(scs), "found": len(found), "problems": problems[:10]})
        if found:
            break
        feedback = "\n\nPREVIOUS ATTEMPT FOUND NO DIFFERENCE. Try another angle:\n" + "\n".join((problems + notes)[:15])
    engine.save_suite("gemini_hunt", [f["scenario"] for f in found])
    return {"found": found, "requests": requests}
