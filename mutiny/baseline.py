"""The frozen rule-based baseline: what a careful test lead writes WITHOUT AI and WITHOUT seeing
any mutant. Built only from the copybooks and the documented validation rules.

Recipe (fixed before any measurement; changing it creates a new baseline version):
  R1  Decision table over validation outcomes: unknown card, card whose account is missing, and a
      valid account crossed with {below, at, above} the credit limit x {before, on, after} expiry.
  R2  Boundary values for amount vs limit: limit-0.01, limit, limit+0.01 (inside R1).
  R3  Sign and zero: a positive, a negative and a zero amount on a valid account.
  R4  Picture limits: largest positive and negative amount the field allows.
  R5  Category balance: posting to an existing category and to a category with no balance record.
  R6  Random batch: one seeded random file of 20 transactions drawn from the fixture keys.
Each scenario starts from its own small fixture, so every case is readable on its own.
"""
from __future__ import annotations

import random
from decimal import Decimal

from .scenario import Scenario

BASELINE_VERSION = "rules-v1"
LIMIT = Decimal("1000.00")
EXPIRY = "2025-12-31"
CARD = "4000000000001001"
ACCT = 1001


def _account(acct_id=ACCT, limit=LIMIT, expiry=EXPIRY, **kw):
    d = {"acct_id": acct_id, "credit_limit": str(limit), "expiration_date": expiry,
         "curr_bal": "0.00", "cyc_credit": "0.00", "cyc_debit": "0.00"}
    d.update(kw)
    return d


def _tran(tid, amount, card=CARD, ts="2022-06-15 10:00:00.000000", **kw):
    d = {"tran_id": tid, "card_num": card, "amount": str(amount), "orig_ts": ts,
         "type_cd": "01", "cat_cd": 1}
    d.update(kw)
    return d


def _base(sid, title, rationale, trans, accounts=None, xrefs=None, tcatbals=None):
    return Scenario(
        id=sid, title=title, rationale=rationale, origin="rule",
        accounts=accounts if accounts is not None else [_account()],
        xrefs=xrefs if xrefs is not None else [{"card_num": CARD, "acct_id": ACCT}],
        tcatbals=tcatbals if tcatbals is not None else [
            {"acct_id": ACCT, "type_cd": "01", "cat_cd": 1, "balance": "50.00"}],
        transactions=trans,
    )


def _date_ts(date):
    return f"{date} 10:00:00.000000"


def build() -> list[Scenario]:
    out: list[Scenario] = []
    # R1 - decision table ------------------------------------------------------------------
    out.append(_base("R1-unknown-card", "Unknown card number",
                     "Card not in the cross-reference file: expect reject 100.",
                     [_tran("T000000000000001", "10.00", card="4999999999999999")]))
    out.append(_base("R1-missing-account", "Card points to a missing account",
                     "Card is cross-referenced to an account that does not exist: expect reject 101.",
                     [_tran("T000000000000001", "10.00", card="4000000000009999")],
                     xrefs=[{"card_num": CARD, "acct_id": ACCT},
                            {"card_num": "4000000000009999", "acct_id": 9999}]))
    amounts = {"below": LIMIT - Decimal("0.01"), "at": LIMIT, "above": LIMIT + Decimal("0.01")}
    dates = {"before": "2025-12-30", "on": EXPIRY, "after": "2026-01-01"}
    for an, amt in amounts.items():
        for dn, dt in dates.items():
            out.append(_base(f"R1-{an}-limit-{dn}-expiry",
                             f"Amount {an} the limit, dated {dn} expiry",
                             f"Decision table cell: amount {amt} vs limit {LIMIT}; date {dt} vs expiry {EXPIRY}.",
                             [_tran("T000000000000001", amt, ts=_date_ts(dt))]))
    # R3 - sign and zero -----------------------------------------------------------------
    for name, amt in (("positive", "25.00"), ("negative", "-25.00"), ("zero", "0.00")):
        out.append(_base(f"R3-{name}-amount", f"{name.title()} amount",
                         "Sign handling of the amount and the cycle credit/debit buckets.",
                         [_tran("T000000000000001", amt)]))
    # R4 - picture limits ----------------------------------------------------------------
    big_limit = Decimal("9999999999.99")
    out.append(_base("R4-max-positive", "Largest positive amount",
                     "Amount at its PIC limit (S9(9)V99) on an account with the largest credit limit.",
                     [_tran("T000000000000001", "999999999.99")],
                     accounts=[_account(limit=big_limit)]))
    out.append(_base("R4-max-negative", "Largest negative amount",
                     "Most negative amount the field allows.",
                     [_tran("T000000000000001", "-999999999.99")],
                     accounts=[_account(limit=big_limit)]))
    # R5 - category balance --------------------------------------------------------------
    out.append(_base("R5-existing-category", "Posting to an existing category balance",
                     "Category balance record exists: expect it to be updated.",
                     [_tran("T000000000000001", "30.00")]))
    out.append(_base("R5-new-category", "Posting to a category with no balance record",
                     "No balance record for category 2: expect one to be created.",
                     [_tran("T000000000000001", "30.00", cat_cd=2)]))
    # R6 - seeded random batch -----------------------------------------------------------
    rng = random.Random(7)
    accts = [_account(1001 + i, limit=Decimal(rng.choice([500, 1000, 2500])),
                      expiry=rng.choice(["2022-06-30", "2025-12-31"])) for i in range(3)]
    cards = [f"40000000000010{i:02d}" for i in range(3)]
    xrefs = [{"card_num": c, "acct_id": 1001 + i} for i, c in enumerate(cards)]
    trans = []
    for i in range(20):
        card = rng.choice(cards + ["4999999999999999"])
        amt = Decimal(rng.randint(-50000, 150000)).scaleb(-2)
        day = rng.choice(["2022-06-15", "2022-07-01", "2022-07-15"])
        trans.append(_tran(f"T{i + 1:015d}", amt, card=card, ts=_date_ts(day),
                           type_cd=rng.choice(["01", "02"]), cat_cd=rng.choice([1, 2, 3])))
    out.append(_base("R6-random-batch", "Seeded random batch of 20 transactions",
                     "Classic random testing: mixed cards, amounts, dates, types and categories.",
                     trans, accounts=accts, xrefs=xrefs, tcatbals=[
                         {"acct_id": 1001, "type_cd": "01", "cat_cd": 1, "balance": "100.00"}]))
    for s in out:
        s.check()
    return out
