"""Hand-picked, audited mutants of CBTRN02C.

Each mutant changes ONE site, chosen to mirror a mistake a human or AI rewrite could plausibly make
(boundary flips, wrong field, lost sign, shortened PIC, state not reset, check precedence...).
Text replacement is applied only to an exact, unique substring of a known line, and the result
must stay inside the fixed-format code area (columns 8-72). Line numbers refer to CardDemo commit
0cdf1ab (vendor/aisdlc-carddemo); apply() refuses to run if the line text has moved.

The dev / hidden split is made BEFORE any test generation, by site group, with a fixed seed.
Gemini and all tuning only ever see 'dev' mutants. 'hidden' mutants are used once, for the final
generalisation score.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
from dataclasses import asdict, dataclass

from . import config, runner


@dataclass(frozen=True)
class Mutant:
    id: str
    line: int
    find: str
    replace: str
    operator: str
    risk: str          # the real-world mistake this stands for
    group: str = ""    # mutants at the same site share a group (kept on the same side of the split)
    extra: str = ""    # optional extra line inserted after the mutated line (same indent)

    def to_dict(self):
        return asdict(self)


CATALOG: list[Mutant] = [
    Mutant("M01", 407, "ACCT-CREDIT-LIMIT >= WS-TEMP-BAL", "ACCT-CREDIT-LIMIT > WS-TEMP-BAL",
           "relational-boundary", "Over-limit check rejects a transaction that lands exactly on the limit", "limit-cmp"),
    Mutant("M02", 407, "ACCT-CREDIT-LIMIT >=", "ACCT-CASH-CREDIT-LIMIT >=",
           "wrong-field", "Rewrite checks the cash credit limit instead of the credit limit", "limit-cmp"),
    Mutant("M03", 404, "- ACCT-CURR-CYC-DEBIT", "+ ACCT-CURR-CYC-DEBIT",
           "sign", "Cycle debits (stored negative) added instead of subtracted in the limit projection", "limit-calc"),
    Mutant("M04", 405, "+ DALYTRAN-AMT", "+ 0",
           "missing-term", "Limit projection ignores the new transaction's own amount", "limit-calc2"),
    Mutant("M05", 414, "ACCT-EXPIRAION-DATE >= DALYTRAN-ORIG-TS", "ACCT-EXPIRAION-DATE > DALYTRAN-ORIG-TS",
           "relational-boundary", "Transaction made ON the expiry date is wrongly rejected", "expiry"),
    Mutant("M06", 414, "DALYTRAN-ORIG-TS (1:10)", "DALYTRAN-PROC-TS (1:10)",
           "wrong-field", "Expiry compared with the processing timestamp instead of the original one", "expiry"),
    Mutant("M07", 414, "DALYTRAN-ORIG-TS (1:10)", "DALYTRAN-ORIG-TS (1:10)",
           "precedence", "When a card is both over limit and expired, the rewrite reports over-limit (102) "
           "instead of expired (103)", "expiry-prec", extra="   OR WS-VALIDATION-FAIL-REASON = 102"),
    Mutant("M08", 548, "DALYTRAN-AMT >= 0", "DALYTRAN-AMT > 0",
           "relational-boundary", "Zero-amount transactions routed to the debit bucket", "cyc-route"),
    Mutant("M09", 549, "TO ACCT-CURR-CYC-CREDIT", "TO ACCT-CURR-CYC-DEBIT",
           "wrong-field", "Credits posted into the cycle-debit bucket", "cyc-credit"),
    Mutant("M10", 547, "ADD DALYTRAN-AMT  TO ACCT-CURR-BAL", "CONTINUE",
           "missing-statement", "Account balance never updated by a posted transaction", "curr-bal"),
    Mutant("M11", 527, "ADD DALYTRAN-AMT TO TRAN-CAT-BAL", "SUBTRACT DALYTRAN-AMT FROM TRAN-CAT-BAL",
           "arithmetic", "Existing category balance moves the wrong way", "tcat-upd"),
    Mutant("M12", 508, "ADD DALYTRAN-AMT TO TRAN-CAT-BAL", "CONTINUE",
           "missing-statement", "A newly created category balance starts at zero instead of the amount", "tcat-new"),
    Mutant("M13", 471, "MOVE DALYTRAN-CAT-CD TO FD-TRANCAT-CD", "MOVE 1 TO FD-TRANCAT-CD",
           "wrong-key", "Category balance looked up with a hard-coded category code", "tcat-key"),
    Mutant("M14", 229, "IF WS-REJECT-COUNT > 0", "IF WS-REJECT-COUNT > 1",
           "relational-threshold", "Job return code stays 0 when exactly one transaction is rejected", "rc"),
    Mutant("M15", 208, "MOVE 0 TO WS-VALIDATION-FAIL-REASON", "CONTINUE",
           "state-reset", "Reject reason not cleared between records: one reject poisons the rest", "reset-reason"),
    Mutant("M16", 473, "MOVE 'N' TO WS-CREATE-TRANCAT-REC", "CONTINUE",
           "state-reset", "'Create category' flag not cleared between records", "reset-flag"),
    Mutant("M17", 187, "PIC S9(09)V99", "PIC S9(07)V99",
           "pic-shrink", "Working balance field two digits too small: large projections truncate", "temp-pic"),
    Mutant("M18", 187, "PIC S9(09)V99", "PIC 9(09)V99",
           "lost-sign", "Working balance loses its sign: refunds look like spending", "temp-pic"),
    Mutant("M19", 187, "PIC S9(09)V99", "PIC S9(09)V9",
           "lost-precision", "Working balance keeps one decimal place: cents truncated in the limit check", "temp-pic"),
    Mutant("M20", 385, "MOVE 100 TO", "MOVE 101 TO",
           "reason-code", "Unknown card reported as 'account not found'", "reason-100"),
    Mutant("M21", 397, "MOVE 101 TO", "MOVE 100 TO",
           "reason-code", "Missing account reported as 'invalid card'", "reason-101"),
    Mutant("M22", 470, "MOVE DALYTRAN-TYPE-CD TO FD-TRANCAT-TYPE-CD", "MOVE '01' TO FD-TRANCAT-TYPE-CD",
           "wrong-key", "Category balance looked up with a hard-coded transaction type", "tcat-type"),
]
CURATED = list(CATALOG)

# ------------------------------------------------------------------ systematic operators
# Applied mechanically to every business-logic line (not hand-picked), so the pool is not biased
# toward faults any one method happens to catch. Error-handling / file-status boilerplate excluded.
BUSINESS_LINES = list(range(202, 232)) + list(range(370, 423)) + list(range(424, 445)) + \
    list(range(467, 480)) + [495, 497] + list(range(503, 509)) + [527] + list(range(545, 560))
SKIP_TOKENS = ("DISPLAY", "APPL-RESULT", "APPL-AOK", "IO-STATUS", "STATUS", "9910", "9999",
               "END-IF", "END-READ", "END-PERFORM", "ELSE", "EXIT", "INVALID KEY")
ROR = {">=": [">", "<"], "<=": ["<", ">"], " > ": [" >= ", " <= "], " < ": [" <= ", " >= "],
       " = ": [" NOT = "], "NOT =": ["="]}


def _systematic(source: str) -> list[Mutant]:
    lines = source.split("\n")
    out, n = [], 0

    def add(ln, find, rep, op, risk):
        nonlocal n
        code = lines[ln - 1][:72]
        if code.count(find) != 1:
            return
        n += 1
        out.append(Mutant(f"S{n:03d}", ln, find, rep, op, risk, group=f"L{ln}"))

    for ln in BUSINESS_LINES:
        code = lines[ln - 1][6:72]
        stmt = code.strip()
        if not stmt or stmt.startswith("*") or code[:1] == "*" or any(t in stmt for t in SKIP_TOKENS):
            continue
        nxt = lines[ln][6:72].strip() if ln < len(lines) else ""
        continued = nxt.startswith(("TO ", "+", "-", "FD-", "OR ", "AND ")) and not nxt.startswith("TO   ")
        if stmt.startswith("IF "):
            for op, reps in ROR.items():
                if op in stmt:
                    for r in reps:
                        add(ln, op, r, "ror", f"line {ln}: comparison '{op.strip()}' changed to '{r.strip()}'")
                    break
        if stmt.startswith("ADD ") and " TO " in stmt and not continued:
            a, b = stmt[4:].split(" TO ", 1)
            add(ln, stmt, f"SUBTRACT {a.strip()} FROM {b.strip()}", "aor",
                f"line {ln}: ADD turned into SUBTRACT")
        if stmt.startswith(("ADD ", "MOVE ", "PERFORM ", "COMPUTE ")) and not continued and not stmt.startswith("COMPUTE"):
            add(ln, stmt, "CONTINUE", "sdl", f"line {ln}: statement '{stmt[:40]}' deleted")
        if stmt.startswith(("+ ", "- ")):
            add(ln, stmt[:2], ("- " if stmt[0] == "+" else "+ "), "aor",
                f"line {ln}: '{stmt[0]}' changed to '{'-' if stmt[0] == '+' else '+'}' in an expression")
        if "MOVE 'Y'" in stmt:
            add(ln, "MOVE 'Y'", "MOVE 'N'", "constant", f"line {ln}: flag value Y changed to N")
        elif "MOVE 'N'" in stmt:
            add(ln, "MOVE 'N'", "MOVE 'Y'", "constant", f"line {ln}: flag value N changed to Y")
    return out


def _load_systematic():
    try:
        return _systematic(runner.original_source())
    except Exception:  # noqa: BLE001 - source missing: curated catalog still usable
        return []


SYSTEMATIC = _load_systematic()
CATALOG = CURATED + SYSTEMATIC
BY_ID = {m.id: m for m in CATALOG}


class MutationError(ValueError):
    pass


def apply(source: str, m: Mutant) -> str:
    lines = source.split("\n")
    idx = m.line - 1
    line = lines[idx]
    code = line[:72]
    if code.count(m.find) != 1:
        raise MutationError(f"{m.id}: '{m.find}' not found exactly once on line {m.line}: {code.strip()!r}")
    new_code = code.replace(m.find, m.replace).rstrip()
    if len(new_code) > 72:
        raise MutationError(f"{m.id}: mutated line exceeds column 72")
    new = [new_code.ljust(len(line))]
    if m.extra:
        indent = len(code) - len(code.lstrip())
        extra = (" " * indent + m.extra).rstrip()
        if len(extra) > 72:
            raise MutationError(f"{m.id}: extra line exceeds column 72")
        new.append(extra.ljust(len(line)))
    lines[idx:idx + 1] = new
    out = "\n".join(lines)
    if out == source:
        raise MutationError(f"{m.id}: mutation produced identical source")
    return out


def diff_text(m: Mutant, original: str) -> str:
    lines = original.split("\n")
    before = lines[m.line - 1][:72].rstrip()
    after = apply(original, m).split("\n")[m.line - 1: m.line + (1 if m.extra else 0)]
    out = [f"@@ CBTRN02C.cbl line {m.line} @@", f"- {before.strip()}"]
    out += [f"+ {a[:72].strip()}" for a in after]
    return "\n".join(out)


def build_all(original: str | None = None) -> dict:
    """Apply and compile every mutant (in parallel). Returns id -> {status, source, messages}."""
    from concurrent.futures import ThreadPoolExecutor
    original = original or runner.original_source()
    out, seen, todo = {}, {runner.source_hash(original): "original"}, []
    for m in CATALOG:
        try:
            src = apply(original, m)
        except MutationError as e:
            out[m.id] = {"status": "invalid_mutation", "messages": str(e), "source": None}
            continue
        h = runner.source_hash(src)
        if h in seen:
            out[m.id] = {"status": "duplicate", "messages": f"same source as {seen[h]}", "source": src}
            continue
        seen[h] = m.id
        todo.append((m.id, src))
    runner.harness_bin()
    with ThreadPoolExecutor(max_workers=config.WORKERS) as ex:
        res = list(ex.map(lambda t: runner.compile_program(t[1]), todo))
    for (mid, src), (prog, msgs) in zip(todo, res):
        out[mid] = {"status": "compiled" if prog else "compile_invalid", "messages": msgs, "source": src}
    return {m.id: out[m.id] for m in CATALOG}


# ------------------------------------------------------------------ dev / hidden split
SPLIT_SEED = 2026
HIDDEN_FRACTION = 0.3
SPLIT_FILE = os.path.join(config.DATA_DIR, "split.json")


def make_split(seed: int = SPLIT_SEED) -> dict:
    # group = source line: every mutant on the same line lands on the same side of the split
    groups = sorted({m.line for m in CATALOG})
    rng = random.Random(seed)
    rng.shuffle(groups)
    target = round(len(CATALOG) * HIDDEN_FRACTION)
    hidden_groups, n = [], 0
    for g in groups:
        size = sum(1 for m in CATALOG if m.line == g)
        if n + size <= target:
            hidden_groups.append(g)
            n += size
        if n >= target:
            break
    split = {m.id: ("hidden" if m.line in hidden_groups else "dev") for m in CATALOG}
    catalog_hash = hashlib.sha256(json.dumps([m.to_dict() for m in CATALOG]).encode()).hexdigest()[:12]
    return {"seed": seed, "catalog_hash": catalog_hash, "split": split}


def load_split() -> dict:
    """The split is frozen to disk the first time and never regenerated silently."""
    fresh = make_split()
    if os.path.exists(SPLIT_FILE):
        with open(SPLIT_FILE) as fh:
            saved = json.load(fh)
        if saved.get("catalog_hash") != fresh["catalog_hash"]:
            raise RuntimeError("mutant catalog changed after the split was frozen; "
                               "delete data/split.json deliberately and record why")
        return saved
    with open(SPLIT_FILE, "w") as fh:
        json.dump(fresh, fh, indent=1)
    return fresh


def dev_ids() -> list[str]:
    return [k for k, v in load_split()["split"].items() if v == "dev"]


def hidden_ids() -> list[str]:
    return [k for k, v in load_split()["split"].items() if v == "hidden"]
