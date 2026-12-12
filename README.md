# Mutiny

**Test the tests before you trust a COBOL rewrite.**
Team RedKatz · Code Red '26 · Track 1 (Niveus / NTT DATA) · PS-01 Verified AI Modernization of Legacy Code

Before a legacy program is rewritten, teams sign off on a regression suite: "if the new version
gives the same outputs on these inputs, it is safe". Mutiny measures whether that suite would
actually notice a mistake. It plants small, documented faults in the original COBOL (mutants),
runs every test on the original and on each mutant, and shows which faults go unnoticed. Gemini
then writes complete test scenarios aimed at those gaps; every proposal is **executed** on the
original and the faulty program, and a human approves only tests with a proven, visible difference.

> AI proposes, the machine proves, a human decides. Gemini writes data, never code we run.

![Review screen: a Gemini test, its reason, and the planted fault](docs/review.png)

## What is in the box

| Part | File | What it does |
|---|---|---|
| Reference runner | `mutiny/runner.py` | Runs CBTRN02C (CardDemo daily transaction posting) under GnuCOBOL 3.2 in a fresh folder per run, frozen clock, and captures every output file + return code |
| Exact record codec | `mutiny/cobol.py` | Copybook layouts, mainframe overpunch signs, Decimal money end to end (never float) |
| Scenario model | `mutiny/scenario.py` | A test = full starting state (accounts, card xrefs, category balances, transactions), validated against every PIC clause before execution |
| Mutants | `mutiny/mutants.py` | 22 curated migration-style faults + 79 systematic operator mutants over every business line; dev / hidden split frozen by seed before any generation |
| Rule baseline | `mutiny/baseline.py` | Decision table, boundaries, sign/zero, PIC limits, category cases, seeded random batch. Frozen as `rules-v1` |
| Gemini loop | `mutiny/loop.py`, `prompts.py`, `gemini_client.py` | Role 1 summarises the program; role 2 targets ONE surviving dev mutant per request, gets validation errors or both runs' outputs back, max 4 rounds |
| Evaluation | `mutiny/report.py` | Arms A-E on dev and hidden mutants, raw scores, incremental kills, budget, Gemini usage -> `data/results/report.md` |
| Rewrite check | `mutiny/rewrite_check.py`, `candidates/cbtrn02c_modern.py` | Runs a candidate rewrite (here a Python port with exact decimals) on every scenario and diffs it against the COBOL reference, field by field |
| Gemini hunt | `loop.hunt()` | Gemini reads the COBOL and the rewrite and proposes inputs where they might disagree; both programs run, differences are kept |
| Review screen | `app.py` | Scoreboard, side-by-side evidence, accept / reject / edit (edits are re-run), decisions on surviving mutants, findings |

## Where Gemini is used

- **Model:** `gemini-4-hydrogen` by default (free tier, structured output). Override with `GEMINI_MODEL`.
- **Role 1, understand:** one call, plain-English business rules with line numbers (shown to reviewers, and
  given to role 2 alongside, never instead of, the exact source).
- **Role 2, write scenarios:** structured JSON only. Validated, executed, and retried with real feedback.
- **Hunt:** Gemini reads both the COBOL and a candidate rewrite and proposes scenarios where they may
  differ. It still only writes data; the rewrite it reads is the team's code.
- **Comparison arm:** the same model with no mutant information, so the report shows what mutation guidance
  adds over generic AI help. The budgets differ (4 requests here, 18 for the guided arm) and are reported.
- Every call is cached (`data/gemini_cache/`) and logged (`data/results/gemini_calls.jsonl`) with
  latency and token usage. `MUTINY_REPLAY=1` replays the evaluation offline from the cache.
- Rate limits (429) back off with jitter under a deadline; daily-quota exhaustion stops cleanly and
  keeps completed results; malformed or truncated JSON is kept in the cache and reported, never executed.

## Run it

Inside WSL Ubuntu (or Linux):

```bash
git clone https://github.com/Rahul-Araganji/Mutiny.git && cd Mutiny
bash setup_wsl.sh                    # GnuCOBOL 3.2 + BDB, pinned CardDemo harness, Python venv, gate 1
# put GEMINI_API_KEY=... in .env
bash mutiny.sh baseline              # freeze the rule suite
bash mutiny.sh generate guided       # Gemini closes gaps (dev mutants only)
bash mutiny.sh live M17              # demo: one fresh Gemini request, proved by execution, nothing saved
bash mutiny.sh generate blind        # comparison arm, no fault information
bash mutiny.sh evaluate              # -> data/results/report.md
bash mutiny.sh rewrite-check         # candidate rewrite vs COBOL on every scenario
bash mutiny.sh hunt                  # Gemini searches for rewrite/COBOL disagreements
bash review.sh                       # review screen on http://localhost:8501
~/.venvs/mutiny/bin/python tests/test_offline.py   # offline tests (fake Gemini), no key needed
bash demo.sh                         # the Round 2 demo, replaying cached Gemini answers (no network)
```

## Results so far (12 Dec 2026, GnuCOBOL 3.2, gemini-4-hydrogen)

| Arm | Practice faults caught | Hidden faults caught | COBOL statements executed |
|---|---|---|---|
| Sample data only (300 transactions) | 45/65 (69%) | 21/26 | 203/315 |
| Strong rules only (19 scenarios) | 50/65 (77%) | 25/26 | 210/315 |
| Baseline: sample + rules | 53/65 (82%) | 26/26 | 210/315 |
| Baseline + Gemini, not told about the faults (4 requests) | **54/65 (83%)**, +M17 | 26/26 | 210/315 |
| Baseline + Gemini, shown each surviving fault (18 requests) | **54/65 (83%)**, +M17 | 26/26 | 210/315 |

- **Gemini adds one fault over strong rules, with or without guidance.** Showing Gemini the planted fault
  did not catch more than leaving it out. This is one run on one program, so it is not a general result.
  What guidance did add: a reasoned argument for 8 survivors that no input can reveal them.
- **How M17 was caught, guided:** on its first request, Gemini reasoned that a
  working field shortened to 7 digits truncates a projected balance of 10,000,001.00 and built exactly that
  case. Executed: original rejects (RC 4), faulty version posts it (RC 0).
- **Most remaining survivors cannot change a business output**, and Gemini says so with reasons (e.g. a
  counter only printed to the job log; a zero amount added to either bucket). These stay "unresolved"
  until a human decides; they are not dropped from the score.
- **The hidden set cannot show a gain**: the baseline already catches all 26. We report it anyway.
- **Not finished:** Gemini gave only one opinion on S017 and none yet on S020 and S079 (daily quota).
- **Gemini hunt, 1 request**: three scenarios where the Python rewrite and the COBOL disagree, all confirmed
  by execution, including a new one (an account balance of 9,999,999,990.00 + 50.00 becomes 40.00 in COBOL).
- **Gemini's program summary** flagged the working-balance truncation, the wrong-status copy-paste slip and
  the duplicate-id path unprompted.
- Free tier: 20 requests per day for this model; 24 answered requests took 12 s to 5 min each (median 48 s,
  about 538,000 tokens in total, no cost). Full numbers: `data/results/report.md`, `data/results/gemini_calls.jsonl`.

## How the score is kept honest

- **Gate 1:** the unmodified program reproduces the published golden outputs byte for byte, twice
  (262 posted, 38 rejected, return code 4) before anything else is trusted.
- **Killed** = a difference in the posted-transaction file, rejects file, account file, category-balance
  file or return code. The clock is frozen, so nothing is masked. If the original fails on a scenario the
  result is *inconclusive*, never a kill. Timeouts are re-run before being trusted.
- **Raw score** keeps every eligible mutant in the denominator, including unresolved ones. Compile-invalid
  and duplicate mutants are listed and excluded before scoring.
- **Hidden mutants** are split off by site group with a fixed seed before any test generation and never
  reach Gemini (enforced in code and tested).
- **A survivor is an open question**, not proof of harmlessness. Gemini may offer an equivalence
  hypothesis; only a named human decision with a reason changes how a mutant is counted.
- **Approvals are bound** to the scenario content hash, program source hash and runtime profile; any change
  makes the approval stale.

## Scope and limits

- Results describe behaviour under **GnuCOBOL 3.2** with the V2-Digital harness configuration
  (`-fsign=EBCDIC -fassign-clause=ibm`). They are not a claim of parity with IBM Enterprise COBOL.
- One program (CBTRN02C) so far: a case study, not a general claim.
- Mutation score is an adequacy signal, not a probability that a migration is safe.

## Credits and prior work

- **AWS CardDemo** (Apache-2.0): the COBOL application under test.
- **V2-Digital/aisdlc-carddemo `legacy/`** (Apache-2.0): GnuCOBOL loader, program driver, abend stub,
  compile flags and golden outputs. Mutiny reuses this harness, unmodified, as its reference runner.
- **kliraai/coboling** (MIT): closest prior work. It checks equivalence on fixed inputs and discards mutants
  with no visible difference; Mutiny starts where it stops, by generating inputs that make them visible.
- Mutation-guided LLM test generation: Meta ACH, MuTAP, MutGen (Java/Kotlin/Python).

See `FINDINGS.md` for behaviour of the original program discovered along the way (including a silent
truncation in the over-limit check).
