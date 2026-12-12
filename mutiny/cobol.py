"""Fixed-width record layouts for CBTRN02C's files, and exact encode/decode.

Money is handled as Decimal end to end (never float). Signed zoned decimals use the
mainframe overpunch characters found in CardDemo's ASCII sample data:
  '{' = +0, 'A'..'I' = +1..+9, '}' = -0, 'J'..'R' = -1..-9
Field definitions are copied from the copybooks CVTRA06Y, CVTRA05Y, CVACT01Y,
CVACT03Y and CVTRA01Y (AWS CardDemo, Apache-2.0).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

POS = "{ABCDEFGHI"
NEG = "}JKLMNOPQR"


class FieldError(ValueError):
    pass


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # 'X' alphanumeric, '9' unsigned numeric, 'S' signed numeric
    int_digits: int = 0
    frac_digits: int = 0
    width_x: int = 0

    @property
    def width(self) -> int:
        return self.width_x if self.kind == "X" else self.int_digits + self.frac_digits

    # ---- encode -------------------------------------------------------------
    def encode(self, value) -> str:
        if self.kind == "X":
            s = "" if value is None else str(value)
            if len(s) > self.width:
                raise FieldError(f"{self.name}: '{s}' longer than {self.width} chars")
            if any(ord(c) < 32 or ord(c) > 126 for c in s):
                raise FieldError(f"{self.name}: only printable ASCII allowed")
            return s.ljust(self.width)
        d = to_decimal(value, self.name)
        if self.kind == "9" and d < 0:
            raise FieldError(f"{self.name}: unsigned field cannot be negative ({d})")
        scaled = d.scaleb(self.frac_digits)
        if scaled != scaled.to_integral_value():
            raise FieldError(f"{self.name}: {d} has more than {self.frac_digits} decimal places")
        n = abs(int(scaled))
        digits = str(n)
        if len(digits) > self.width:
            raise FieldError(f"{self.name}: {d} does not fit PIC {self.pic}")
        digits = digits.zfill(self.width)
        if self.kind == "9":
            return digits
        last = int(digits[-1])
        return digits[:-1] + (NEG[last] if d < 0 else POS[last])

    # ---- decode -------------------------------------------------------------
    def decode(self, text: str):
        if self.kind == "X":
            return text.rstrip()
        if self.kind == "9":
            if not text.isdigit():
                return text  # keep raw if not numeric (shown as-is in evidence)
            return Decimal(int(text)).scaleb(-self.frac_digits)
        body, last = text[:-1], text[-1:]
        if last in POS:
            sign, digit = 1, POS.index(last)
        elif last in NEG:
            sign, digit = -1, NEG.index(last)
        elif last.isdigit():
            sign, digit = 1, int(last)
        else:
            return text
        if not body.isdigit():
            return text
        return (sign * Decimal(int(body + str(digit)))).scaleb(-self.frac_digits)

    @property
    def pic(self) -> str:
        if self.kind == "X":
            return f"X({self.width_x})"
        s = "S" if self.kind == "S" else ""
        v = f"V9({self.frac_digits})" if self.frac_digits else ""
        return f"{s}9({self.int_digits}){v}"

    @property
    def max_abs(self) -> Decimal:
        return Decimal(10 ** self.width - 1).scaleb(-self.frac_digits)


def X(name, w):
    return Field(name, "X", width_x=w)


def N(name, i, f=0):
    return Field(name, "9", i, f)


def S(name, i, f=0):
    return Field(name, "S", i, f)


def to_decimal(value, name="value") -> Decimal:
    if isinstance(value, float):
        raise FieldError(f"{name}: pass money as a string or int, not float ({value!r})")
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise FieldError(f"{name}: '{value}' is not a number")
    if not d.is_finite():
        raise FieldError(f"{name}: '{value}' is not a finite number")
    return d


@dataclass(frozen=True)
class Layout:
    name: str
    fields: tuple

    @property
    def length(self) -> int:
        return sum(f.width for f in self.fields)

    def encode(self, rec: dict) -> str:
        out = []
        for f in self.fields:
            if f.name == "FILLER0":  # CardDemo's tcatbal sample data zero-fills its FILLER
                out.append("0" * f.width)
            elif f.name.startswith("FILLER"):
                out.append(" " * f.width)
            else:
                out.append(f.encode(rec.get(f.name, "" if f.kind == "X" else 0)))
        line = "".join(out)
        assert len(line) == self.length, (self.name, len(line))
        return line

    def decode(self, line: str) -> dict:
        line = line.rstrip("\r\n").ljust(self.length)
        rec, pos = {}, 0
        for f in self.fields:
            chunk = line[pos:pos + f.width]
            pos += f.width
            if not f.name.startswith("FILLER"):
                rec[f.name] = f.decode(chunk)
        return rec

    def field(self, name) -> Field:
        for f in self.fields:
            if f.name == name:
                return f
        raise KeyError(name)


DALYTRAN = Layout("DALYTRAN", (
    X("ID", 16), X("TYPE_CD", 2), N("CAT_CD", 4), X("SOURCE", 10), X("DESC", 100),
    S("AMT", 9, 2), N("MERCHANT_ID", 9), X("MERCHANT_NAME", 50), X("MERCHANT_CITY", 50),
    X("MERCHANT_ZIP", 10), X("CARD_NUM", 16), X("ORIG_TS", 26), X("PROC_TS", 26), X("FILLER", 20),
))
TRAN = Layout("TRAN", DALYTRAN.fields)  # CVTRA05Y has the same shape
ACCOUNT = Layout("ACCOUNT", (
    N("ACCT_ID", 11), X("ACTIVE_STATUS", 1), S("CURR_BAL", 10, 2), S("CREDIT_LIMIT", 10, 2),
    S("CASH_CREDIT_LIMIT", 10, 2), X("OPEN_DATE", 10), X("EXPIRATION_DATE", 10),
    X("REISSUE_DATE", 10), S("CURR_CYC_CREDIT", 10, 2), S("CURR_CYC_DEBIT", 10, 2),
    X("ADDR_ZIP", 10), X("GROUP_ID", 10), X("FILLER", 178),
))
XREF = Layout("XREF", (X("CARD_NUM", 16), N("CUST_ID", 9), N("ACCT_ID", 11), X("FILLER", 14)))
TCATBAL = Layout("TCATBAL", (
    N("ACCT_ID", 11), X("TYPE_CD", 2), N("CAT_CD", 4), S("BAL", 9, 2), X("FILLER0", 22),
))
REJECT = Layout("REJECT", DALYTRAN.fields + (N("REASON", 4), X("REASON_DESC", 76)))

assert DALYTRAN.length == 350 and ACCOUNT.length == 300 and XREF.length == 50
assert TCATBAL.length == 50 and REJECT.length == 430

# DD name -> (layout, key fields) for the files we compare
OUTPUT_LAYOUTS = {
    "TRANFILE": (TRAN, ("ID",)),
    "DALYREJS": (REJECT, None),  # sequential: write order matters
    "ACCTFILE": (ACCOUNT, ("ACCT_ID",)),
    "TCATBALF": (TCATBAL, ("ACCT_ID", "TYPE_CD", "CAT_CD")),
}
