"""Evaluation: every arm against the same eligible mutants, reported separately for dev and hidden.

Raw score = |killed| / |eligible|, with unresolved and inconclusive mutants kept in the denominator.
Adjusted score (only if a human marked mutants equivalent in review) is shown separately with its
own denominator. Incremental value = mutants killed by (rules + X) that rules alone do not kill.
"""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict

from . import baseline, config, engine, gemini_client, mutants, review_store, runner, scenario


def _usage_by_purpose() -> dict:
    out = defaultdict(lambda: defaultdict(float))
    if not os.path.exists(gemini_client.CALL_LOG):
        return {}
    with open(gemini_client.CALL_LOG) as fh:
        for line in fh:
            e = json.loads(line)
            kind = e.get("purpose", "?").split(":")[0]
            o = out[kind]
            o["calls_" + e.get("outcome", "?").split(":")[0]] += 1
            if e.get("outcome") == "ok":
                o["latency_s"] += e.get("latency_s") or 0
                for k, v in (e.get("usage") or {}).items():
                    if isinstance(v, (int, float)):
                        o[k] += v
    return {k: dict(v) for k, v in out.items()}


def run(_args=None) -> int:
    t0 = time.time()
    sample = [scenario.from_sample(config.CARDDEMO_HOME)]
    rules = engine.load_suite("rules") or baseline.build()
    blind = engine.load_suite("gemini_blind")
    guided = engine.load_suite("gemini_guided")
    decisions = review_store.load_all()
    edited = engine.load_suite("edited")
    approved = [s for s in guided + blind + edited
                if decisions.get(s.id, {}).get("decision") == "accept"
                and not review_store.is_stale(decisions[s.id], s)]

    everything = {s.id: s for s in sample + rules + blind + guided + edited}
    all_ids = engine.eligible_ids("all")
    dev, hidden = set(engine.eligible_ids("dev")), set(engine.eligible_ids("hidden"))
    print(f"running {len(everything)} scenarios x ({len(all_ids)} mutants + original) ...")
    matrix = engine.kill_matrix(list(everything.values()), all_ids)

    base = [s.id for s in sample + rules]
    arms = {
        "A. sample data only": [s.id for s in sample],
        "A2. rules only": [s.id for s in rules],
        "B. sample + strong rules (baseline)": base,
        "C. baseline + Gemini (no mutant info)": base + [s.id for s in blind],
        "D. baseline + Gemini (mutant-guided)": base + [s.id for s in guided],
    }
    if approved:
        arms["E. baseline + human-approved Gemini tests"] = base + [s.id for s in approved]
    equivalent = {mid for mid, d in decisions.items() if d.get("kind") == "mutant" and d.get("decision") == "equivalent"}

    rows = {}
    rules_killed = set(engine.killed_by(matrix, set(base)))
    for arm, ids in arms.items():
        kb = engine.killed_by(matrix, set(ids))
        killed = set(kb)
        row = {}
        for split_name, pool in (("dev", dev), ("hidden", hidden)):
            k = killed & pool
            elig = len(pool)
            new = sorted((killed - rules_killed) & pool)
            adj_pool = pool - equivalent
            row[split_name] = {
                "eligible": elig, "killed": len(k), "score": round(len(k) / elig, 3) if elig else None,
                "killed_ids": sorted(k), "unresolved": sorted(pool - killed),
                "new_vs_rules": new, "pp_vs_rules": round((len(k) - len(rules_killed & pool)) / elig * 100, 1),
                "adjusted_score": round(len(k & adj_pool) / len(adj_pool), 3) if equivalent and adj_pool else None,
            }
        suite = [everything[i] for i in ids]
        row["budget"] = {"scenarios": len(suite), "transactions": sum(len(s.transactions) for s in suite),
                         "executions": len(suite) * (len(all_ids) + 1)}
        rows[arm] = row

    from . import trace
    cov = trace.coverage(list(everything.values()))
    stmts = trace.statement_lines()
    for arm, ids in arms.items():
        lines = set()
        for i in ids:
            lines |= set(cov["per_scenario"][i]["lines"])
        rows[arm]["budget"]["statements_executed"] = f"{len(lines & set(stmts))}/{len(stmts)}"
    with open(os.path.join(config.RESULTS_DIR, "traceability.json"), "w") as fh:
        json.dump({"by_line": {str(k): v for k, v in cov["by_line"].items()},
                   "statements": {str(k): v for k, v in stmts.items()},
                   "per_scenario": cov["per_scenario"]}, fh)

    per_mutant = {}
    for m in mutants.CATALOG:
        if m.id not in all_ids:
            continue
        per_mutant[m.id] = {
            "split": "dev" if m.id in dev else "hidden", "operator": m.operator, "risk": m.risk,
            "first_killed_by": {arm: (engine.killed_by(matrix, set(ids)).get(m.id) or [None])[0]
                                for arm, ids in arms.items()},
            "review": decisions.get(m.id, {}).get("decision"),
        }
    built = engine.built_mutants()
    excluded = {k: v["status"] for k, v in built.items() if v["status"] != "compiled"}
    gres_path = os.path.join(config.RESULTS_DIR, "guided_results.json")
    gres = json.load(open(gres_path)) if os.path.exists(gres_path) else {}

    out = {"generated": time.strftime("%Y-%m-%d %H:%M"), "runtime_profile": runner.profile_id(),
           "model": gemini_client.model_name(), "baseline_version": baseline.BASELINE_VERSION,
           "split": mutants.load_split(), "excluded_mutants": excluded, "arms": rows,
           "per_mutant": per_mutant, "gemini_usage": _usage_by_purpose(), "guided": gres,
           "review_decisions": len(decisions), "matrix": matrix,
           "wall_time_s": round(time.time() - t0, 1)}
    with open(os.path.join(config.RESULTS_DIR, "report.json"), "w") as fh:
        json.dump(out, fh, indent=1, default=str)
    md = render_md(out)
    with open(os.path.join(config.RESULTS_DIR, "report.md"), "w") as fh:
        fh.write(md)
    print(md)
    return 0


def render_md(r: dict) -> str:
    L = [f"# Mutiny evaluation - CBTRN02C", "",
         f"Generated {r['generated']} · runtime profile `{r['runtime_profile']}` (GnuCOBOL 3.2, frozen clock) · "
         f"model `{r['model']}` · baseline `{r['baseline_version']}` · split seed {r['split']['seed']}", "",
         "Scores are raw: every eligible mutant stays in the denominator, including unresolved ones. "
         "Dev mutants are the ones Gemini was allowed to target; hidden mutants were never shown to it.", "",
         "| Arm | Dev killed | Dev score | Hidden killed | Hidden score | New vs baseline B (dev / hidden) | Scenarios | Transactions | COBOL statements executed |",
         "|---|---|---|---|---|---|---|---|---|"]
    for arm, row in r["arms"].items():
        d, h, b = row["dev"], row["hidden"], row["budget"]
        L.append(f"| {arm} | {d['killed']}/{d['eligible']} | {d['score']:.0%} | {h['killed']}/{h['eligible']} | "
                 f"{h['score']:.0%} | {', '.join(d['new_vs_rules']) or '-'} / {', '.join(h['new_vs_rules']) or '-'} | "
                 f"{b['scenarios']} | {b['transactions']} | {b.get('statements_executed', '')} |")
    L += ["", "## Per mutant", "", "| Mutant | Split | Fault it stands for | " +
          " | ".join(a.split('.')[0] for a in r["arms"]) + " |",
          "|---|---|---|" + "---|" * len(r["arms"])]
    for mid, p in r["per_mutant"].items():
        cells = [("✔ " + v) if v else "·" for v in p["first_killed_by"].values()]
        L.append(f"| {mid} | {p['split']} | {p['risk']} | " + " | ".join(cells) + " |")
    if r["guided"]:
        L += ["", "## Gemini loop (dev survivors of the rule baseline)", ""]
        STATUS = {"gemini_unavailable": "not finished (Gemini quota or network)"}
        for mid, g in r["guided"].items():
            eq = f" · Gemini's equivalence hypothesis: {g['equivalence_hypothesis'][:160]}" if g.get("equivalence_hypothesis") else ""
            L.append(f"- **{mid}**: {STATUS.get(g['status'], g['status'])} · {len(g['requests'])} Gemini answer(s){eq}")
    if r["gemini_usage"]:
        L += ["", "## Gemini usage (all calls logged, including failures and cache hits)", ""]
        for k, v in r["gemini_usage"].items():
            L.append(f"- {k}: " + ", ".join(f"{kk}={round(vv, 1)}" for kk, vv in sorted(v.items())))
    if r["excluded_mutants"]:
        L += ["", "Excluded before scoring: " + ", ".join(f"{k} ({v})" for k, v in r["excluded_mutants"].items())]
    L += ["", f"Evaluation wall time: {r['wall_time_s']}s. Results hold for GnuCOBOL 3.2 under the "
          "V2-Digital harness configuration; they are not a claim about IBM Enterprise COBOL."]
    return "\n".join(L) + "\n"
