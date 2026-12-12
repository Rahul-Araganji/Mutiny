"""Prompt text and JSON schemas for the two Gemini roles.

Role 1 (understand): one call, plain-English business rules of CBTRN02C. Shown to reviewers and
included in role-2 prompts *alongside* the exact source (never instead of it).
Role 2 (write scenarios): one unresolved mutant per call; returns complete scenarios as data.
"""
from __future__ import annotations

import json
import os

from . import config, runner

AMOUNT = {"type": "string", "description": "decimal string, up to 2 decimal places, e.g. \"-12.50\""}
ID11 = {"type": "integer", "description": "account id, 1 to 99999999999"}

SCENARIO_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "title": {"type": "string"},
        "rationale": {"type": "string", "description": "why this scenario reaches and exposes the target"},
        "business_rule": {"type": "string", "description": "one sentence: the business rule this test protects"},
        "accounts": {"type": "array", "items": {"type": "object", "properties": {
            "acct_id": ID11, "active": {"type": "string"}, "curr_bal": AMOUNT, "credit_limit": AMOUNT,
            "cash_credit_limit": AMOUNT, "open_date": {"type": "string"},
            "expiration_date": {"type": "string", "description": "YYYY-MM-DD"},
            "reissue_date": {"type": "string"}, "cyc_credit": AMOUNT, "cyc_debit": AMOUNT},
            "required": ["acct_id", "credit_limit", "expiration_date"]}},
        "xrefs": {"type": "array", "items": {"type": "object", "properties": {
            "card_num": {"type": "string", "description": "exactly 16 characters"},
            "cust_id": {"type": "integer"}, "acct_id": ID11},
            "required": ["card_num", "acct_id"]}},
        "tcatbals": {"type": "array", "items": {"type": "object", "properties": {
            "acct_id": ID11, "type_cd": {"type": "string", "description": "2 characters"},
            "cat_cd": {"type": "integer", "description": "0-9999"}, "balance": AMOUNT},
            "required": ["acct_id", "type_cd", "cat_cd"]}},
        "transactions": {"type": "array", "items": {"type": "object", "properties": {
            "tran_id": {"type": "string", "description": "at most 16 characters"},
            "type_cd": {"type": "string"}, "cat_cd": {"type": "integer"}, "amount": AMOUNT,
            "card_num": {"type": "string", "description": "exactly 16 characters"},
            "orig_ts": {"type": "string", "description": "'YYYY-MM-DD HH:MM:SS.ffffff'"},
            "desc": {"type": "string"}},
            "required": ["tran_id", "amount", "card_num", "orig_ts"]}},
    },
    "required": ["id", "title", "rationale", "business_rule", "accounts", "xrefs", "tcatbals", "transactions"],
}

GUIDED_SCHEMA = {
    "type": "object",
    "properties": {
        "analysis": {"type": "string", "description": "how the change alters behaviour: reach, infect, propagate"},
        "may_be_equivalent": {"type": "boolean"},
        "equivalence_reason": {"type": "string"},
        "scenarios": {"type": "array", "items": SCENARIO_SCHEMA},
    },
    "required": ["analysis", "may_be_equivalent", "scenarios"],
}

BLIND_SCHEMA = {
    "type": "object",
    "properties": {"scenarios": {"type": "array", "items": SCENARIO_SCHEMA}},
    "required": ["scenarios"],
}

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "purpose": {"type": "string"},
        "inputs_outputs": {"type": "string"},
        "business_rules": {"type": "array", "items": {"type": "object", "properties": {
            "rule": {"type": "string"}, "source_lines": {"type": "string"}}, "required": ["rule"]}},
        "risky_spots": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["purpose", "business_rules"],
}

SCENARIO_GUIDE = """A SCENARIO is the complete starting state of one batch run, as JSON:
- accounts: account master records (ACCTFILE). Money fields are decimal STRINGS.
  credit_limit/curr_bal/cyc_credit/cyc_debit fit PIC S9(10)V99 (max 9999999999.99).
  Cycle debits are normally stored as NEGATIVE numbers (the program ADDs negative amounts to them).
- xrefs: card -> account cross-reference (XREFFILE). card_num is exactly 16 characters.
- tcatbals: category balance records keyed by (acct_id, type_cd, cat_cd); balance fits S9(9)V99.
- transactions: the day's input file (DALYTRAN), processed IN ORDER. amount fits S9(9)V99
  (max 999999999.99). orig_ts is 'YYYY-MM-DD HH:MM:SS.ffffff'; only its first 10 chars (the date)
  are compared with the account expiration date. tran_id at most 16 chars.
Optional fields get defaults (type_cd "01", cat_cd 1, active "Y", other money "0.00").
The clock is frozen at 2022-07-18 00:00:00. Keep scenarios small (a few records each).
Every record you need must be present: the files start EMPTY except for what you list.
Observed outputs: posted-transaction file, rejects file (with reason code), the account file
and the category-balance file after the run, and the job return code."""


def _read(path):
    with open(path, encoding="ascii", errors="replace") as fh:
        return fh.read()


def program_text() -> str:
    """Exact source with sequence columns stripped, plus the copybooks it uses."""
    src = "\n".join(f"{i + 1:4d} {l[6:72].rstrip()}" for i, l in enumerate(runner.original_source().split("\n")))
    cpys = []
    for c in ("CVTRA06Y", "CVTRA05Y", "CVACT01Y", "CVACT03Y", "CVTRA01Y"):
        cpys.append(f"--- copybook {c} ---\n" + "\n".join(
            l[6:72].rstrip() for l in _read(os.path.join(config.COPYBOOK_DIR, c + ".cpy")).split("\n")))
    return "=== CBTRN02C.cbl (line-numbered) ===\n" + src + "\n\n" + "\n".join(cpys)


def summary_prompt() -> str:
    return ("You are a senior mainframe engineer. Read this COBOL batch program and its copybooks and "
            "explain, for a test lead who will sign off a rewrite, what it does: purpose, inputs and "
            "outputs, every business rule (with source line numbers) and the spots where a rewrite is "
            "most likely to go wrong (arithmetic, field sizes, signs, ordering, state between records).\n\n"
            + program_text())


def guided_prompt(summary: dict, mutant_diff: str, existing_titles: list[str], feedback: str = "") -> str:
    return f"""You write regression test data for a COBOL batch program before it is rewritten.

A test suite already exists, but it does NOT detect the following small change to the program
(a planted fault standing for a mistake a rewrite could make):

{mutant_diff}

Your job: design 1-2 SCENARIOS where the ORIGINAL program and the CHANGED program produce
DIFFERENT observable output. Think it through: (1) which input reaches the changed line,
(2) what values make the changed line compute something different, (3) how that difference
reaches an output file or the return code. If you are convinced NO input can ever produce a
different output, set may_be_equivalent=true and explain why (still try a scenario).

{SCENARIO_GUIDE}

Existing tests (do not repeat them): {"; ".join(existing_titles)}

Business summary (a helper; the exact source below is authoritative):
{json.dumps(summary, indent=1)[:6000]}

{program_text()}
{feedback}"""


def blind_prompt(summary: dict, existing_titles: list[str], n: int) -> str:
    return f"""You write regression test data for a COBOL batch program before it is rewritten.
Design {n} NEW scenarios that would best catch mistakes a rewrite could make (arithmetic, field
sizes, signs, boundaries, record ordering, state carried between records, lookups). Each scenario
must be meaningfully different from the existing tests.

{SCENARIO_GUIDE}

Existing tests (do not repeat them): {"; ".join(existing_titles)}

Business summary (a helper; the exact source below is authoritative):
{json.dumps(summary, indent=1)[:6000]}

{program_text()}"""


def hunt_prompt(summary: dict, candidate_source: str, existing_titles: list[str], feedback: str = "") -> str:
    return f"""You verify a migration. Below are the ORIGINAL COBOL batch program and a CANDIDATE
rewrite of it in Python. Find inputs where they produce DIFFERENT observable output (posted
transactions, rejects with reason codes, account file, category-balance file, return code).
Look for semantic differences: fixed-size COBOL fields that truncate or wrap silently versus exact
decimals, sign handling, boundary comparisons, ordering, state between records, error handling.
Design 1-3 SCENARIOS that expose a difference. Explain the suspected difference in 'rationale'.

{SCENARIO_GUIDE}

Existing tests (already agree; do not repeat them): {"; ".join(existing_titles)}

Business summary: {json.dumps(summary, indent=1)[:4000]}

=== CANDIDATE REWRITE (Python) ===
{candidate_source}

{program_text()}
{feedback}"""
