"""A candidate 'modern' rewrite of CBTRN02C in Python, written by the team.

It stands in for what a migration would deliver (hand-written, AWS Transform, or AI-translated):
the same business rules, idiomatic code, and exact decimal arithmetic (like Java BigDecimal) with
no fixed field widths in the middle of calculations. Mutiny checks it against the COBOL reference
on every scenario; any difference is reported field by field.

Interface: run(texts) where texts maps DD name -> file content (fixed-width lines), returns an
Observation with the same output files the COBOL harness unloads.
"""
from __future__ import annotations

from decimal import Decimal

from mutiny.cobol import ACCOUNT, DALYTRAN, TCATBAL, XREF
from mutiny.runner import Observation

PROC_TS = "2022-07-18-00.00.00.000000"  # same frozen clock as the reference runs


def _lines(text: str) -> list[str]:
    return [l for l in text.split("\n") if l]


def run(texts: dict) -> Observation:
    from mutiny.cobol import FieldError
    try:
        return _run(texts)
    except FieldError as e:  # a value no longer fits the record layout: the rewrite stops
        return Observation("crash", 1, {}, detail=f"rewrite could not write a record: {e}")


def _run(texts: dict) -> Observation:
    xref = {}
    for l in _lines(texts["XREFFILE"]):
        r = XREF.decode(l)
        xref[r["CARD_NUM"].ljust(16)] = r
    accounts = {}
    for l in _lines(texts["ACCTFILE"]):
        r = ACCOUNT.decode(l)
        accounts[int(r["ACCT_ID"])] = (r, l)
    tcat = {}
    for l in _lines(texts["TCATBALF"]):
        r = TCATBAL.decode(l)
        tcat[(int(r["ACCT_ID"]), r["TYPE_CD"].ljust(2), int(r["CAT_CD"]))] = (r, l)
    posted, rejects = {}, []
    last_tcat_filler = " " * 22  # record area starts as spaces; READ INTO refreshes it

    for raw in _lines(texts["DALYTRAN"]):
        raw = raw.ljust(350)
        t = DALYTRAN.decode(raw)
        reason, desc = 0, ""
        card = raw[262:278]  # DALYTRAN-CARD-NUM, bytes 263-278
        x = xref.get(card)
        acct = None
        if x is None:
            reason, desc = 100, "INVALID CARD NUMBER FOUND"
        else:
            entry = accounts.get(int(x["ACCT_ID"]))
            if entry is None:
                reason, desc = 101, "ACCOUNT RECORD NOT FOUND"
            else:
                acct = entry[0]
                projected = acct["CURR_CYC_CREDIT"] - acct["CURR_CYC_DEBIT"] + t["AMT"]
                if projected > acct["CREDIT_LIMIT"]:
                    reason, desc = 102, "OVERLIMIT TRANSACTION"
                if acct["EXPIRATION_DATE"].ljust(10) < t["ORIG_TS"][:10].ljust(10):
                    reason, desc = 103, "TRANSACTION RECEIVED AFTER ACCT EXPIRATION"
        if reason:
            rejects.append(raw + f"{reason:04d}" + desc.ljust(76))
            continue
        acct_id = int(x["ACCT_ID"])
        # category balance
        key = (acct_id, raw[16:18], int(t["CAT_CD"]))
        if key in tcat:
            rec, line = tcat[key]
            last_tcat_filler = line[28:50]
            rec = dict(rec, BAL=rec["BAL"] + t["AMT"])
            tcat[key] = (rec, TCATBAL.encode(rec)[:28] + line[28:50])
        else:
            rec = {"ACCT_ID": acct_id, "TYPE_CD": raw[16:18], "CAT_CD": int(t["CAT_CD"]), "BAL": t["AMT"]}
            tcat[key] = (rec, TCATBAL.encode(rec)[:28] + last_tcat_filler)
        # account
        a, line = accounts[acct_id]
        a = dict(a, CURR_BAL=a["CURR_BAL"] + t["AMT"])
        if t["AMT"] >= 0:
            a["CURR_CYC_CREDIT"] += t["AMT"]
        else:
            a["CURR_CYC_DEBIT"] += t["AMT"]
        new = ACCOUNT.encode(a)
        accounts[acct_id] = (a, new[:122] + line[122:])  # keep fields we do not own byte-for-byte
        tid = raw[:16]
        if tid in posted:
            return _abend(accounts, tcat, posted, rejects, f"duplicate transaction id {tid.strip()}")
        posted[tid] = raw[:304] + PROC_TS + " " * 20

    return _finish(accounts, tcat, posted, rejects, 4 if rejects else 0, "ok")


def _abend(accounts, tcat, posted, rejects, why):
    obs = _finish(accounts, tcat, posted, rejects, 16, "abend")
    obs.detail = why
    return obs


def _finish(accounts, tcat, posted, rejects, rc, status) -> Observation:
    files = {
        "TRANFILE": [posted[k] for k in sorted(posted)],
        "DALYREJS": rejects,
        "ACCTFILE": [accounts[k][1] for k in sorted(accounts, key=lambda i: f"{i:011d}")],
        "TCATBALF": [tcat[k][1] for k in sorted(tcat, key=lambda k: (f"{k[0]:011d}", k[1], f"{k[2]:04d}"))],
    }
    return Observation(status, rc, files)
