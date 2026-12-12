# Findings about the original CBTRN02C

These come from executing the **unmodified** program under GnuCOBOL 3.2 (V2-Digital harness flags,
frozen clock). They describe current legacy behaviour. Whether a rewrite must **preserve** or
**fix** each one is a business decision that needs a named owner.

## F1. The over-limit check silently drops digits once cycle credit reaches about 1 billion

`WS-TEMP-BAL` is declared `PIC S9(09)V99` (max 999,999,999.99), but it receives
`ACCT-CURR-CYC-CREDIT - ACCT-CURR-CYC-DEBIT + DALYTRAN-AMT`, where the account fields are
`S9(10)V99`. `COMPUTE` has no `ON SIZE ERROR`, so the high-order digit is cut off and the
truncated value is compared with the credit limit (lines 187, 403-407).

Reproduced (`scripts/probe_overflow.py`):

| Cycle credit | Amount | True projection | Credit limit | Correct outcome | COBOL does |
|---|---|---|---|---|---|
| 8,999,999,000.00 | 999,999,999.99 | 9,999,998,999.99 | 9,000,000,000.00 | reject (102) | **posts** |
| 1,000,000,000.00 | 5.00 | 1,000,000,005.00 | 100.00 | reject (102) | **posts** |
| 999,999,990.00 | 20.00 | 1,000,000,010.00 | 999,999,999.00 | reject (102) | **posts** |

Why it matters for modernization: a Java rewrite using `BigDecimal` would *reject* these
transactions, so legacy and rewrite disagree. A dual-run would flag it as a rewrite bug, when in fact
the rewrite is the correct one. Unlikely on consumer cards; plausible on large corporate or
aggregated accounts. Decision needed: preserve (document) or fix (approved behaviour change).

## F4. A category balance silently loses a billion when it passes 999,999,999.99

Found by the **rewrite check** (`bash mutiny.sh rewrite-check`), not by hand. `TRAN-CAT-BAL` is
`PIC S9(09)V99`; `ADD DALYTRAN-AMT TO TRAN-CAT-BAL` (lines 508 / 527) has no `ON SIZE ERROR`.
Scenario `R4-max-positive`: category balance 50.00 + transaction 999,999,999.99 -> COBOL stores
**49.99**. The Python rewrite refuses to write a value that does not fit the record layout and stops.
Same decision as F1: preserve the wrap-around, reject the transaction, or widen the field. Either
way, the rewrite and the legacy program disagree on this input today.

## F7. The account balance itself wraps around past 9,999,999,999.99 (found by Gemini)

Found by **`bash mutiny.sh hunt`**: one Gemini request, given the COBOL and the Python rewrite, proposed
three scenarios where they disagree. All three were confirmed by execution: F1, F4 and this new one.
`ACCT-CURR-BAL` is `PIC S9(10)V99`; `ADD DALYTRAN-AMT TO ACCT-CURR-BAL` (line 547) has no `ON SIZE ERROR`.
Scenario `H-r1-3`: balance 9,999,999,990.00 + a valid 50.00 transaction -> COBOL stores **40.00**.
Gemini's written explanation predicted this exact result before the run confirmed it.

Attribution note: F1 was first noticed by the team while building; Gemini's role-1 summary also listed it
unprompted as a risky spot (together with F5 and the duplicate-id path F6), and the hunt reproduced it.

## F5. Copy-paste slip in an error path

Line 649: when closing the daily rejects file fails, the program displays `XREFFILE-STATUS` (the
cross-reference file's status) instead of `DALYREJS-STATUS`. Operators would see the wrong file
status in the job log. Found by reading the never-executed lines that Mutiny's execution trace lists.

## F6. A reachable error path that no test exercises

The execution trace shows lines 569-577 ("ERROR WRITING TO TRANSACTION FILE" -> abend) are never run
by the sample data or the rule suite. They are reachable without fault injection: two transactions with
the same transaction id make the second WRITE fail. A rewrite's behaviour on duplicate ids is
therefore untested today.

## F2. (from the V2-Digital harness) CBACT04C never writes back the last account's interest

Documented and evidenced in `vendor/aisdlc-carddemo/legacy/README.md`: the main loop's
`ELSE PERFORM 1050-UPDATE-ACCOUNT` can never run after end-of-file, so the final account's
accumulated interest is never rewritten. Invisible on the stock data, where all interest is zero.
Credit: V2-Digital. Not yet reproduced by Mutiny itself.

## F3. Compiler settings decide the answer

Without `-fsign=EBCDIC`, GnuCOBOL misreads the sample data's mainframe-style signs and almost every
transaction is rejected. One public harness (kliraai/coboling) worked around this by patching
CBTRN02C. Mutiny uses the unpatched source with the correct flag and reproduces the published golden
outputs exactly. Lesson: the reference environment is part of the test, and it must be pinned.
