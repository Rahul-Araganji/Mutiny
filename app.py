"""Mutiny review screen (Streamlit).  Run inside WSL:  bash review.sh   then open http://localhost:8501

Rendering never generates or executes anything new except re-running a scenario the reviewer
explicitly edits (cheap, cached by content). All decisions are written to data/review/ on disk.
"""
from __future__ import annotations

import json
import os

import pandas as pd
import streamlit as st

from mutiny import config, engine, mutants, review_store, runner
from mutiny.cobol import OUTPUT_LAYOUTS
from mutiny.scenario import SECTIONS, Scenario

st.set_page_config(page_title="Mutiny review", layout="wide")


@st.cache_data(show_spinner=False)
def _report():
    p = os.path.join(config.RESULTS_DIR, "report.json")
    return json.load(open(p)) if os.path.exists(p) else None


@st.cache_data(show_spinner=False)
def _guided():
    p = os.path.join(config.RESULTS_DIR, "guided_results.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def _suites():
    out = []
    for name in ("gemini_guided", "gemini_hunt", "gemini_blind", "edited"):
        out += [(name, s) for s in engine.load_suite(name)]
    return out


@st.cache_resource(show_spinner=False)
def _built():
    return engine.built_mutants()


def _evidence(sc: Scenario, mid: str | None):
    ref = runner.execute(runner.original_source(), sc)
    if not mid and sc.origin.startswith("gemini-hunt"):  # compare COBOL with the candidate rewrite
        from mutiny import rewrite_check
        run = rewrite_check.load_candidate(os.path.join(config.MUTINY_DIR, "candidates", "cbtrn02c_modern.py"))
        try:
            cand = run(sc.dd_texts())
        except Exception as e:  # noqa: BLE001
            cand = runner.Observation("crash", None, {}, detail=str(e))
        diffs = runner.compare(ref, cand)
        return ref, cand, ("rewrite differs from COBOL" if diffs else "rewrite agrees with COBOL"), diffs
    if not mid:
        return ref, None, "n/a", []
    obs = runner.execute(_built()[mid]["source"], sc)
    v, diffs = runner.verdict(ref, obs)
    return ref, obs, v, diffs


def _records(obs, dd):
    layout, _ = OUTPUT_LAYOUTS[dd]
    rows = [layout.decode(l) for l in (obs.files.get(dd) or [])]
    keep = {"TRANFILE": ["ID", "CARD_NUM", "AMT", "ORIG_TS"], "DALYREJS": ["ID", "CARD_NUM", "AMT", "REASON", "REASON_DESC"],
            "ACCTFILE": ["ACCT_ID", "CURR_BAL", "CREDIT_LIMIT", "CURR_CYC_CREDIT", "CURR_CYC_DEBIT", "EXPIRATION_DATE"],
            "TCATBALF": ["ACCT_ID", "TYPE_CD", "CAT_CD", "BAL"]}[dd]
    return pd.DataFrame([{k: str(r.get(k, "")) for k in keep} for r in rows])


reviewer = st.sidebar.text_input("Reviewer name", value=st.session_state.get("reviewer", ""))
st.session_state["reviewer"] = reviewer
page = st.sidebar.radio("Page", ["Scoreboard", "Review Gemini tests", "Surviving mutants", "Traceability", "Rewrite check", "Findings"])
st.sidebar.caption("Runtime: GnuCOBOL 3.2, frozen clock, V2-Digital CardDemo harness. "
                   f"Profile {runner.profile_id()}")

# ------------------------------------------------------------------ scoreboard
if page == "Scoreboard":
    st.title("Mutiny: do our tests actually catch mistakes?")
    r = _report()
    if not r:
        st.info("No evaluation yet. Run `bash mutiny.sh evaluate` in WSL, then reload.")
    else:
        st.caption(f"Generated {r['generated']} · model {r['model']} · baseline {r['baseline_version']} · "
                   "raw scores (unresolved mutants stay in the denominator)")
        rows = []
        for arm, row in r["arms"].items():
            rows.append({"Arm": arm, "Dev caught": f"{row['dev']['killed']}/{row['dev']['eligible']}",
                         "Hidden caught": f"{row['hidden']['killed']}/{row['hidden']['eligible']}",
                         "New vs baseline": ", ".join(row["dev"]["new_vs_rules"] + row["hidden"]["new_vs_rules"]) or "-",
                         "Scenarios": row["budget"]["scenarios"], "Transactions": row["budget"]["transactions"]})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        st.subheader("Per mutant")
        pm = [{"Mutant": k, "Split": v["split"], "Fault it stands for": v["risk"],
               **{a.split(".")[0]: (s or "·") for a, s in v["first_killed_by"].items()},
               "Review": v.get("review") or ""} for k, v in r["per_mutant"].items()]
        st.dataframe(pd.DataFrame(pm), hide_index=True, use_container_width=True)
        if r.get("gemini_usage"):
            st.subheader("Gemini usage")
            st.json(r["gemini_usage"])

# ------------------------------------------------------------------ review tests
elif page == "Review Gemini tests":
    st.title("Review Gemini's proposed tests")
    items = _suites()
    decisions = review_store.load_all()
    if not items:
        st.info("No Gemini scenarios yet. Run `bash mutiny.sh generate guided` (needs GEMINI_API_KEY in .env).")
    else:
        labels = []
        for suite, s in items:
            d = decisions.get(s.id)
            tag = "⏳ pending" if not d else ("⚠ stale" if review_store.is_stale(d, s) else d["decision"])
            labels.append(f"{s.id} · {s.title[:60]} · {tag}")
        i = st.selectbox("Scenario", range(len(items)), format_func=lambda k: labels[k])
        suite, sc = items[i]
        mid = sc.targets[0] if sc.targets else None
        c1, c2 = st.columns([3, 2])
        with c1:
            st.subheader(sc.title)
            st.markdown(f"**Why (Gemini's explanation, a hypothesis until checked):** {sc.rationale}")
            if sc.business_rule:
                st.markdown(f"**Business rule it protects (Gemini's words):** {sc.business_rule}")
            st.caption(f"origin: {sc.origin} · suite: {suite} · {sc.summary()} · content hash {sc.content_hash()}")
        with c2:
            if mid:
                m = mutants.BY_ID[mid]
                st.markdown(f"**Target fault {mid}** ({m.operator}): {m.risk}")
                st.code(mutants.diff_text(m, runner.original_source()), language="diff")
        ref, obs, v, diffs = _evidence(sc, mid)
        from mutiny import trace as _trace
        try:
            tr = _trace.trace(sc)
            stm = _trace.statement_lines()
            biz = [l for l in tr["lines"] if l in stm and not any(k in stm[l] for k in ("DISPLAY", "APPL-RESULT", "OPEN", "CLOSE"))]
            reach = ""
            if mid:
                ml = mutants.BY_ID[mid].line
                reach = (f" · fault line {ml}: " + ("executed ✅" if ml in tr["lines"] else
                         ("data declaration" if ml not in stm else "NOT executed")))
            st.caption(f"Traceability (from a real execution trace): runs {len(tr['lines'])} COBOL lines in "
                       f"{len(tr['paragraphs'])} paragraphs{reach}. Business lines: {', '.join(map(str, biz))}")
        except Exception as e:  # noqa: BLE001
            st.caption(f"trace unavailable: {e}")
        plain = {"killed_output": "CAUGHT, the outputs differ", "killed_abnormal": "CAUGHT, the faulty program fails",
                 "survived": "NOT caught, same outputs", "n/a": "original program's outputs"}.get(v, v.replace("_", " "))
        st.markdown(f"### Executed evidence: {plain}")
        if mid:
            st.caption(f"Left value = original program (return code {ref.rc}), right value = program with the planted "
                       f"fault (return code {obs.rc}). TRANFILE = posted transactions, DALYREJS = rejects, "
                       "ACCTFILE = accounts, TCATBALF = category balances, RC = return code.")
        for d in diffs:
            st.error(f"{d.surface}: {d.detail}")
        tabs = st.tabs(["Starting data"] + [f"Output {dd}" for dd in OUTPUT_LAYOUTS])
        with tabs[0]:
            for sec in SECTIONS:
                rows = getattr(sc, sec)
                if rows:
                    st.markdown(f"**{sec}**")
                    st.dataframe(pd.DataFrame(rows).astype(str), hide_index=True, use_container_width=True)
        for t, dd in zip(tabs[1:], OUTPUT_LAYOUTS):
            with t:
                a, b = st.columns(2)
                a.markdown("**Original program**")
                a.dataframe(_records(ref, dd), hide_index=True, use_container_width=True)
                if obs is not None:
                    b.markdown(f"**With fault {mid}**" if mid else "**Candidate rewrite**")
                    b.dataframe(_records(obs, dd), hide_index=True, use_container_width=True)

        st.markdown("### Decision")
        d = decisions.get(sc.id)
        if d:
            stale = review_store.is_stale(d, sc)
            st.info(f"Current: **{d['decision']}** by {d['reviewer']} at {d['at']}"
                    + (" — ⚠ STALE: program, runtime or data changed since; decide again." if stale else ""))
        note = st.text_input("Note (why)", key=f"note-{sc.id}")
        b1, b2 = st.columns(2)
        if b1.button("✅ Accept into the regression suite", disabled=not reviewer or v.startswith("inconclusive")):
            review_store.save(sc.id, "scenario", "accept", reviewer, note, sc, {"verdict_at_review": v})
            st.success("Accepted.")
            st.rerun()
        if b2.button("❌ Reject", disabled=not reviewer):
            review_store.save(sc.id, "scenario", "reject", reviewer, note, sc)
            st.rerun()
        if not reviewer:
            st.caption("Enter your name in the sidebar to record decisions.")
        with st.expander("✏️ Edit this scenario (creates a new revision that is re-run before it can be accepted)"):
            txt = st.text_area("Scenario JSON", json.dumps(sc.to_dict(), indent=1, default=str), height=300)
            if st.button("Validate and re-run edited version", disabled=not reviewer):
                try:
                    new = Scenario.from_dict(json.loads(txt))
                    n = len([s for s in engine.load_suite("edited") if s.id.startswith(sc.id + "-edit")]) + 1
                    new.id, new.origin = f"{sc.id}-edit{n}", sc.origin + "+human"
                    problems = new.validate()
                    if problems:
                        st.error("Not valid:\n- " + "\n- ".join(problems))
                    else:
                        _, _, v2, d2 = _evidence(new, mid)
                        engine.save_suite("edited", engine.load_suite("edited") + [new])
                        review_store.save(sc.id, "scenario", "edited", reviewer, f"replaced by {new.id}", sc)
                        st.success(f"Saved as {new.id}: {v2}. Review it from the list to accept it.")
                except Exception as e:  # noqa: BLE001
                    st.error(f"{type(e).__name__}: {e}")

# ------------------------------------------------------------------ mutants
elif page == "Surviving mutants":
    st.title("Faults no test catches yet")
    st.caption("A surviving fault is an open question, not proof of harmlessness. Decide each one with a reason.")
    r = _report()
    g = _guided()
    decisions = review_store.load_all()
    if not r:
        st.info("Run the evaluation first.")
    else:
        best = list(r["arms"])[-1]
        for mid, p in r["per_mutant"].items():
            if p["first_killed_by"].get(best):
                continue
            m = mutants.BY_ID[mid]
            with st.container(border=True):
                st.markdown(f"**{mid}** ({p['split']}, {m.operator}): {m.risk}")
                st.code(mutants.diff_text(m, runner.original_source()), language="diff")
                if mid in g and g[mid].get("equivalence_hypothesis"):
                    st.warning(f"Gemini's equivalence hypothesis (unverified): {g[mid]['equivalence_hypothesis']}")
                d = decisions.get(mid)
                if d:
                    st.info(f"Decision: {d['decision']} by {d['reviewer']} — {d.get('note', '')}")
                note = st.text_input("Reason", key=f"mnote-{mid}")
                c = st.columns(3)
                for col, (label, dec) in zip(c, [("Equivalent (can never change output)", "equivalent"),
                                                  ("Real gap (needs a test)", "real-gap"), ("Defer", "defer")]):
                    if col.button(label, key=f"{dec}-{mid}", disabled=not reviewer or not note):
                        review_store.save(mid, "mutant", dec, reviewer, note)
                        st.rerun()

# ------------------------------------------------------------------ traceability
elif page == "Traceability":
    st.title("Which COBOL lines does each test actually run?")
    st.caption("From GnuCOBOL execution traces (-ftraceall) of the original program, not from Gemini's description.")
    p = os.path.join(config.RESULTS_DIR, "traceability.json")
    if not os.path.exists(p):
        st.info("Run the evaluation first.")
    else:
        t = json.load(open(p))
        rows = [{"Line": int(k), "Statement": t["statements"][k], "Tests that execute it": len(v),
                 "Examples": ", ".join(v[:4])} for k, v in t["by_line"].items()]
        df = pd.DataFrame(rows).sort_values("Line")
        only_never = st.toggle("Show only lines no test executes")
        if only_never:
            df = df[df["Tests that execute it"] == 0]
        st.metric("Statements executed by at least one test",
                  f"{sum(1 for r in rows if r['Tests that execute it'])} / {len(rows)}")
        st.dataframe(df, hide_index=True, use_container_width=True, height=600)

# ------------------------------------------------------------------ rewrite check
elif page == "Rewrite check":
    st.title("Does the rewrite behave like the COBOL?")
    st.caption("Every scenario in every suite is run on the COBOL reference and on the candidate rewrite. "
               "Run `bash mutiny.sh rewrite-check` (and `bash mutiny.sh hunt` for Gemini's search) to refresh.")
    p = os.path.join(config.RESULTS_DIR, "rewrite_check.json")
    if not os.path.exists(p):
        st.info("No rewrite check yet.")
    else:
        rc = json.load(open(p))
        c1, c2 = st.columns(2)
        c1.metric("Scenarios that agree", f"{rc['agree']} / {rc['scenarios']}")
        c2.metric("Candidate", rc["candidate"])
        for r in rc["rows"]:
            if r["agree"]:
                continue
            with st.container(border=True):
                st.markdown(f"**{r['scenario']}** · {r['title']} · origin {r['origin']}")
                st.markdown(f"COBOL (status/return code): `{r['cobol']}` · rewrite: `{r['candidate']}` {r.get('candidate_detail') or ''}")
                for d in r["diffs"]:
                    st.error(f"{d['surface']}: {d['detail']}")
        with st.expander("Scenarios that agree"):
            st.dataframe(pd.DataFrame([{"scenario": r["scenario"], "title": r["title"], "origin": r["origin"]}
                                       for r in rc["rows"] if r["agree"]]), hide_index=True)

# ------------------------------------------------------------------ findings
else:
    st.title("Findings about the original program")
    p = os.path.join(config.MUTINY_DIR, "FINDINGS.md")
    st.markdown(open(p, encoding="utf-8").read() if os.path.exists(p) else "No findings recorded.")
