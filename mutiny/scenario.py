"""A test scenario = the complete starting state of one CBTRN02C batch run.

It holds the reference datasets (accounts, card cross-references, category balances) plus the
ordered daily transactions. The clock is frozen by the runner (2022-07-18 00:00:00.00), so the
scenario never contains run timestamps. Everything is plain JSON so Gemini can write it and a
human can read it. Money is always a decimal string such as "1940.00" or "-12.50".

validate() is the gate between model output and execution: nothing reaches COBOL unless it
fits every PIC clause, has unique keys and stays within the size limits.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from . import cobol
from .cobol import ACCOUNT, DALYTRAN, TCATBAL, XREF, FieldError

MAX_ACCOUNTS = 40
MAX_XREFS = 60
MAX_TCATBALS = 80
MAX_TRANSACTIONS = 60
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}$")

# friendly JSON key -> (layout field, default)
ACCOUNT_FIELDS = {
    "acct_id": ("ACCT_ID", None), "active": ("ACTIVE_STATUS", "Y"),
    "curr_bal": ("CURR_BAL", "0.00"), "credit_limit": ("CREDIT_LIMIT", None),
    "cash_credit_limit": ("CASH_CREDIT_LIMIT", "0.00"), "open_date": ("OPEN_DATE", "2015-01-01"),
    "expiration_date": ("EXPIRATION_DATE", None), "reissue_date": ("REISSUE_DATE", "2015-01-01"),
    "cyc_credit": ("CURR_CYC_CREDIT", "0.00"), "cyc_debit": ("CURR_CYC_DEBIT", "0.00"),
    "zip": ("ADDR_ZIP", ""), "group_id": ("GROUP_ID", ""),
}
XREF_FIELDS = {"card_num": ("CARD_NUM", None), "cust_id": ("CUST_ID", 1), "acct_id": ("ACCT_ID", None)}
TCATBAL_FIELDS = {"acct_id": ("ACCT_ID", None), "type_cd": ("TYPE_CD", None),
                  "cat_cd": ("CAT_CD", None), "balance": ("BAL", "0.00")}
TRAN_FIELDS = {
    "tran_id": ("ID", None), "type_cd": ("TYPE_CD", "01"), "cat_cd": ("CAT_CD", 1),
    "source": ("SOURCE", "POS TERM"), "desc": ("DESC", "Test purchase"), "amount": ("AMT", None),
    "merchant_id": ("MERCHANT_ID", 1), "merchant_name": ("MERCHANT_NAME", "Test Merchant"),
    "merchant_city": ("MERCHANT_CITY", "Test City"), "merchant_zip": ("MERCHANT_ZIP", "00000"),
    "card_num": ("CARD_NUM", None), "orig_ts": ("ORIG_TS", None),
}
SECTIONS = {
    "accounts": (ACCOUNT, ACCOUNT_FIELDS, MAX_ACCOUNTS, ("acct_id",)),
    "xrefs": (XREF, XREF_FIELDS, MAX_XREFS, ("card_num",)),
    "tcatbals": (TCATBAL, TCATBAL_FIELDS, MAX_TCATBALS, ("acct_id", "type_cd", "cat_cd")),
    # duplicate transaction ids are allowed on purpose: they are a legitimate failure scenario
    "transactions": (DALYTRAN, TRAN_FIELDS, MAX_TRANSACTIONS, None),
}
# DD name each section is loaded into
SECTION_DD = {"accounts": "ACCTFILE", "xrefs": "XREFFILE", "tcatbals": "TCATBALF",
              "transactions": "DALYTRAN"}


class ScenarioError(ValueError):
    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class Scenario:
    id: str
    title: str = ""
    rationale: str = ""
    accounts: list = field(default_factory=list)
    xrefs: list = field(default_factory=list)
    tcatbals: list = field(default_factory=list)
    transactions: list = field(default_factory=list)
    origin: str = "manual"           # sample | rule | gemini | gemini-blind | manual
    targets: list = field(default_factory=list)  # mutant ids this scenario was aimed at
    # Gemini's own business explanation is a hypothesis; kept separately from evidence.
    business_rule: str = ""

    # ------------------------------------------------------------------ io
    @classmethod
    def from_dict(cls, d: dict) -> "Scenario":
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        if "id" not in known:
            known["id"] = "scenario"
        return cls(**known)

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}

    def content_hash(self) -> str:
        """Hash of the behaviour-relevant content only (not title / rationale / origin)."""
        payload = {k: getattr(self, k) for k in SECTIONS}
        return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]

    # ---------------------------------------------------------- validation
    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self.transactions:
            problems.append("transactions: at least one transaction is required")
        for section, (layout, fields, limit, key) in SECTIONS.items():
            rows = getattr(self, section)
            if not isinstance(rows, list):
                problems.append(f"{section}: must be a list")
                continue
            if len(rows) > limit and self.origin != "sample":
                problems.append(f"{section}: {len(rows)} rows exceeds limit {limit}")
            seen = set()
            for i, row in enumerate(rows):
                where = f"{section}[{i}]"
                if not isinstance(row, dict):
                    problems.append(f"{where}: must be an object")
                    continue
                unknown = set(row) - set(fields)
                if unknown:
                    problems.append(f"{where}: unknown fields {sorted(unknown)}")
                for k, (fname, default) in fields.items():
                    if default is None and k not in row:
                        problems.append(f"{where}: missing required field '{k}'")
                try:
                    layout.encode(self._record(row, fields))
                except FieldError as e:
                    problems.append(f"{where}: {e}")
                except Exception as e:  # noqa: BLE001 - report, never crash on model data
                    problems.append(f"{where}: {type(e).__name__}: {e}")
                if key:
                    k = tuple(str(row.get(f, "")).strip() for f in key)
                    norm = tuple(_norm_key(v) for v in k)
                    if norm in seen:
                        problems.append(f"{where}: duplicate key {k}")
                    seen.add(norm)
                for dk in ("expiration_date", "open_date", "reissue_date"):
                    if dk in row and not DATE_RE.match(str(row[dk])):
                        problems.append(f"{where}: {dk} must be YYYY-MM-DD")
                if section == "transactions" and "orig_ts" in row and not TS_RE.match(str(row["orig_ts"])):
                    problems.append(f"{where}: orig_ts must be 'YYYY-MM-DD HH:MM:SS.ffffff'")
                if section == "xrefs" and "card_num" in row and len(str(row["card_num"])) != 16:
                    problems.append(f"{where}: card_num must be exactly 16 characters")
                if section == "transactions" and "card_num" in row and len(str(row["card_num"])) != 16:
                    problems.append(f"{where}: card_num must be exactly 16 characters")
        return problems

    def check(self) -> "Scenario":
        p = self.validate()
        if p:
            raise ScenarioError(p)
        return self

    # --------------------------------------------------------- serialise
    @staticmethod
    def _record(row: dict, fields: dict) -> dict:
        rec = {}
        for k, (fname, default) in fields.items():
            v = row.get(k, default)
            if v is None:
                raise FieldError(f"missing '{k}'")
            rec[fname] = v
        return rec

    def dd_texts(self) -> dict[str, str]:
        """DD name -> file content (fixed-width lines, LF)."""
        self.check()
        out = {}
        for section, (layout, fields, _, _) in SECTIONS.items():
            lines = [layout.encode(self._record(r, fields)) for r in getattr(self, section)]
            out[SECTION_DD[section]] = "".join(l + "\n" for l in lines)
        return out

    def summary(self) -> str:
        return (f"{len(self.accounts)} accounts, {len(self.xrefs)} cards, "
                f"{len(self.tcatbals)} category balances, {len(self.transactions)} transactions")


def _norm_key(v: str) -> str:
    v = v.strip()
    return v.lstrip("0") or "0" if v.isdigit() else v


# ------------------------------------------------------------------ helpers
def from_sample(carddemo_home: str) -> Scenario:
    """The stock CardDemo sample data as a scenario (arm 'sample')."""
    import os
    data = os.path.join(carddemo_home, "app", "data", "ASCII")

    def read(name, layout):
        with open(os.path.join(data, name), encoding="ascii") as fh:
            return [layout.decode(l.rstrip("\r\n")) for l in fh if l.strip()]

    inv = {sec: {v[0]: k for k, v in f.items()} for sec, (_, f, _, _) in SECTIONS.items()}

    def friendly(section, rec):
        out = {}
        for fname, val in rec.items():
            k = inv[section].get(fname)
            if k is None:
                continue
            out[k] = _plain(val)
        return out

    sc = Scenario(id="sample", title="CardDemo stock sample data", origin="sample",
                  rationale="The data shipped with CardDemo: what a team would test with by default.")
    sc.accounts = [friendly("accounts", r) for r in read("acctdata.txt", ACCOUNT)]
    sc.xrefs = [friendly("xrefs", r) for r in read("cardxref.txt", XREF)]
    sc.tcatbals = [friendly("tcatbals", r) for r in read("tcatbal.txt", TCATBAL)]
    sc.transactions = [friendly("transactions", r) for r in read("dailytran.txt", DALYTRAN)]
    return sc


def _plain(v):
    from decimal import Decimal
    if isinstance(v, Decimal):
        return str(v) if v != v.to_integral_value() or v.as_tuple().exponent < 0 else int(v)
    return v
