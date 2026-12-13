# Mutiny evaluation - CBTRN02C

Generated 2026-12-13 12:17 · runtime profile `18e3574bbf10` (GnuCOBOL 3.2, frozen clock) · model `gemini-4-hydrogen` · baseline `rules-v1` · split seed 2026

Scores are raw: every eligible mutant stays in the denominator, including unresolved ones. Dev mutants are the ones Gemini was allowed to target; hidden mutants were never shown to it.

| Arm | Dev killed | Dev score | Hidden killed | Hidden score | New vs baseline B (dev / hidden) | Scenarios | Transactions | COBOL statements executed |
|---|---|---|---|---|---|---|---|---|
| A. sample data only | 45/65 | 69% | 21/26 | 81% | - / - | 1 | 300 | 203/315 |
| A2. rules only | 50/65 | 77% | 25/26 | 96% | - / - | 19 | 38 | 210/315 |
| B. sample + strong rules (baseline) | 53/65 | 82% | 26/26 | 100% | - / - | 20 | 338 | 210/315 |
| C. baseline + Gemini (no mutant info) | 54/65 | 83% | 26/26 | 100% | M17 / - | 26 | 361 | 210/315 |
| D. baseline + Gemini (mutant-guided) | 54/65 | 83% | 26/26 | 100% | M17 / - | 21 | 339 | 210/315 |

## Per mutant

| Mutant | Split | Fault it stands for | A | A2 | B | C | D |
|---|---|---|---|---|---|---|---|
| M01 | hidden | Over-limit check rejects a transaction that lands exactly on the limit | · | ✔ R1-at-limit-before-expiry | ✔ R1-at-limit-before-expiry | ✔ R1-at-limit-before-expiry | ✔ R1-at-limit-before-expiry |
| M02 | hidden | Rewrite checks the cash credit limit instead of the credit limit | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| M03 | dev | Cycle debits (stored negative) added instead of subtracted in the limit projection | ✔ sample | · | ✔ sample | ✔ sample | ✔ sample |
| M04 | dev | Limit projection ignores the new transaction's own amount | ✔ sample | ✔ R1-above-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| M05 | dev | Transaction made ON the expiry date is wrongly rejected | · | ✔ R1-below-limit-on-expiry | ✔ R1-below-limit-on-expiry | ✔ R1-below-limit-on-expiry | ✔ R1-below-limit-on-expiry |
| M06 | dev | Expiry compared with the processing timestamp instead of the original one | · | ✔ R1-below-limit-after-expiry | ✔ R1-below-limit-after-expiry | ✔ R1-below-limit-after-expiry | ✔ R1-below-limit-after-expiry |
| M07 | dev | When a card is both over limit and expired, the rewrite reports over-limit (102) instead of expired (103) | · | ✔ R1-above-limit-after-expiry | ✔ R1-above-limit-after-expiry | ✔ R1-above-limit-after-expiry | ✔ R1-above-limit-after-expiry |
| M08 | dev | Zero-amount transactions routed to the debit bucket | · | · | · | · | · |
| M09 | dev | Credits posted into the cycle-debit bucket | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| M10 | dev | Account balance never updated by a posted transaction | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| M11 | hidden | Existing category balance moves the wrong way | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| M12 | dev | A newly created category balance starts at zero instead of the amount | ✔ sample | ✔ R5-new-category | ✔ sample | ✔ sample | ✔ sample |
| M13 | dev | Category balance looked up with a hard-coded category code | · | ✔ R5-new-category | ✔ R5-new-category | ✔ R5-new-category | ✔ R5-new-category |
| M14 | hidden | Job return code stays 0 when exactly one transaction is rejected | · | ✔ R1-unknown-card | ✔ R1-unknown-card | ✔ R1-unknown-card | ✔ R1-unknown-card |
| M15 | dev | Reject reason not cleared between records: one reject poisons the rest | ✔ sample | ✔ R6-random-batch | ✔ sample | ✔ sample | ✔ sample |
| M16 | hidden | 'Create category' flag not cleared between records | ✔ sample | · | ✔ sample | ✔ sample | ✔ sample |
| M17 | dev | Working balance field two digits too small: large projections truncate | · | · | · | ✔ B-1-3 | ✔ G-M17-r1-1 |
| M18 | dev | Working balance loses its sign: refunds look like spending | ✔ sample | · | ✔ sample | ✔ sample | ✔ sample |
| M19 | dev | Working balance keeps one decimal place: cents truncated in the limit check | · | ✔ R1-above-limit-before-expiry | ✔ R1-above-limit-before-expiry | ✔ R1-above-limit-before-expiry | ✔ R1-above-limit-before-expiry |
| M20 | dev | Unknown card reported as 'account not found' | · | ✔ R1-unknown-card | ✔ R1-unknown-card | ✔ R1-unknown-card | ✔ R1-unknown-card |
| M21 | hidden | Missing account reported as 'invalid card' | · | ✔ R1-missing-account | ✔ R1-missing-account | ✔ R1-missing-account | ✔ R1-missing-account |
| M22 | dev | Category balance looked up with a hard-coded transaction type | ✔ sample | · | ✔ sample | ✔ sample | ✔ sample |
| S002 | dev | line 203: comparison '=' changed to 'NOT =' | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S003 | hidden | line 204: statement 'PERFORM 1000-DALYTRAN-GET-NEXT' deleted | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S004 | hidden | line 205: comparison '=' changed to 'NOT =' | ✔ sample | ✔ R6-random-batch | ✔ sample | ✔ sample | ✔ sample |
| S005 | dev | line 206: ADD turned into SUBTRACT | · | · | · | · | · |
| S006 | dev | line 206: statement 'ADD 1 TO WS-TRANSACTION-COUNT' deleted | · | · | · | · | · |
| S008 | dev | line 209: statement 'MOVE SPACES TO WS-VALIDATION-FAIL-REASON' deleted | · | · | · | · | · |
| S009 | hidden | line 210: statement 'PERFORM 1500-VALIDATE-TRAN' deleted | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S010 | hidden | line 211: comparison '=' changed to 'NOT =' | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S011 | dev | line 212: statement 'PERFORM 2000-POST-TRANSACTION' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S012 | dev | line 214: ADD turned into SUBTRACT | ✔ sample | ✔ R6-random-batch | ✔ sample | ✔ sample | ✔ sample |
| S013 | dev | line 214: statement 'ADD 1 TO WS-REJECT-COUNT' deleted | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S014 | dev | line 215: statement 'PERFORM 2500-WRITE-REJECT-REC' deleted | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S015 | dev | line 221: statement 'PERFORM 9000-DALYTRAN-CLOSE.' deleted | · | · | · | · | · |
| S016 | dev | line 222: statement 'PERFORM 9100-TRANFILE-CLOSE.' deleted | · | · | · | · | · |
| S017 | dev | line 223: statement 'PERFORM 9200-XREFFILE-CLOSE.' deleted | · | · | · | · | · |
| S018 | dev | line 224: statement 'PERFORM 9300-DALYREJS-CLOSE.' deleted | · | · | · | · | · |
| S019 | dev | line 225: statement 'PERFORM 9400-ACCTFILE-CLOSE.' deleted | · | · | · | · | · |
| S020 | dev | line 226: statement 'PERFORM 9500-TCATBALF-CLOSE.' deleted | · | · | · | · | · |
| S021 | hidden | line 229: comparison '>' changed to '>=' | · | ✔ R1-below-limit-before-expiry | ✔ R1-below-limit-before-expiry | ✔ R1-below-limit-before-expiry | ✔ R1-below-limit-before-expiry |
| S022 | hidden | line 229: comparison '>' changed to '<=' | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S023 | dev | line 230: statement 'MOVE 4 TO RETURN-CODE' deleted | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S024 | hidden | line 371: statement 'PERFORM 1500-A-LOOKUP-XREF.' deleted | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S025 | dev | line 372: comparison '=' changed to 'NOT =' | ✔ sample | ✔ R1-unknown-card | ✔ sample | ✔ sample | ✔ sample |
| S026 | dev | line 373: statement 'PERFORM 1500-B-LOOKUP-ACCT' deleted | ✔ sample | ✔ R1-missing-account | ✔ sample | ✔ sample | ✔ sample |
| S027 | dev | line 382: statement 'MOVE DALYTRAN-CARD-NUM TO FD-XREF-CARD-N' deleted | ✔ sample | ✔ R1-missing-account | ✔ sample | ✔ sample | ✔ sample |
| S028 | dev | line 385: statement 'MOVE 100 TO WS-VALIDATION-FAIL-REASON' deleted | · | ✔ R1-unknown-card | ✔ R1-unknown-card | ✔ R1-unknown-card | ✔ R1-unknown-card |
| S029 | dev | line 394: statement 'MOVE XREF-ACCT-ID TO FD-ACCT-ID' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S030 | hidden | line 397: statement 'MOVE 101 TO WS-VALIDATION-FAIL-REASON' deleted | · | ✔ R1-missing-account | ✔ R1-missing-account | ✔ R1-missing-account | ✔ R1-missing-account |
| S032 | dev | line 405: '+' changed to '-' in an expression | ✔ sample | ✔ R1-above-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S034 | hidden | line 407: comparison '>=' changed to '<' | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S035 | dev | line 410: statement 'MOVE 102 TO WS-VALIDATION-FAIL-REASON' deleted | ✔ sample | ✔ R1-above-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S037 | dev | line 414: comparison '>=' changed to '<' | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S038 | dev | line 417: statement 'MOVE 103 TO WS-VALIDATION-FAIL-REASON' deleted | · | ✔ R1-below-limit-after-expiry | ✔ R1-below-limit-after-expiry | ✔ R1-below-limit-after-expiry | ✔ R1-below-limit-after-expiry |
| S039 | hidden | line 425: statement 'MOVE  DALYTRAN-ID            TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S040 | dev | line 426: statement 'MOVE  DALYTRAN-TYPE-CD       TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S041 | dev | line 427: statement 'MOVE  DALYTRAN-CAT-CD        TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S042 | dev | line 428: statement 'MOVE  DALYTRAN-SOURCE        TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S043 | dev | line 429: statement 'MOVE  DALYTRAN-DESC          TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S044 | dev | line 430: statement 'MOVE  DALYTRAN-AMT           TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S045 | dev | line 431: statement 'MOVE  DALYTRAN-MERCHANT-ID   TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S046 | hidden | line 432: statement 'MOVE  DALYTRAN-MERCHANT-NAME TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S047 | hidden | line 433: statement 'MOVE  DALYTRAN-MERCHANT-CITY TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S048 | hidden | line 434: statement 'MOVE  DALYTRAN-MERCHANT-ZIP  TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S049 | dev | line 435: statement 'MOVE  DALYTRAN-CARD-NUM      TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S050 | hidden | line 436: statement 'MOVE  DALYTRAN-ORIG-TS       TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S051 | dev | line 437: statement 'PERFORM Z-GET-DB2-FORMAT-TIMESTAMP' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S052 | hidden | line 438: statement 'MOVE  DB2-FORMAT-TS          TO    TRAN-' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S053 | dev | line 440: statement 'PERFORM 2700-UPDATE-TCATBAL' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S054 | dev | line 441: statement 'PERFORM 2800-UPDATE-ACCOUNT-REC' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S055 | dev | line 442: statement 'PERFORM 2900-WRITE-TRANSACTION-FILE' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S056 | dev | line 469: statement 'MOVE XREF-ACCT-ID TO FD-TRANCAT-ACCT-ID' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S057 | dev | line 470: statement 'MOVE DALYTRAN-TYPE-CD TO FD-TRANCAT-TYPE' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S058 | dev | line 471: statement 'MOVE DALYTRAN-CAT-CD TO FD-TRANCAT-CD' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S060 | hidden | line 473: flag value N changed to Y | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S061 | dev | line 478: statement 'MOVE 'Y' TO WS-CREATE-TRANCAT-REC' deleted | ✔ sample | ✔ R5-new-category | ✔ sample | ✔ sample | ✔ sample |
| S062 | dev | line 478: flag value Y changed to N | ✔ sample | ✔ R5-new-category | ✔ sample | ✔ sample | ✔ sample |
| S063 | dev | line 495: comparison '=' changed to 'NOT =' | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S064 | dev | line 505: statement 'MOVE XREF-ACCT-ID TO TRANCAT-ACCT-ID' deleted | ✔ sample | ✔ R5-new-category | ✔ sample | ✔ sample | ✔ sample |
| S065 | dev | line 506: statement 'MOVE DALYTRAN-TYPE-CD TO TRANCAT-TYPE-CD' deleted | ✔ sample | ✔ R5-new-category | ✔ sample | ✔ sample | ✔ sample |
| S066 | hidden | line 507: statement 'MOVE DALYTRAN-CAT-CD TO TRANCAT-CD' deleted | ✔ sample | ✔ R5-new-category | ✔ sample | ✔ sample | ✔ sample |
| S067 | dev | line 508: ADD turned into SUBTRACT | ✔ sample | ✔ R5-new-category | ✔ sample | ✔ sample | ✔ sample |
| S070 | hidden | line 527: statement 'ADD DALYTRAN-AMT TO TRAN-CAT-BAL' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S071 | dev | line 547: ADD turned into SUBTRACT | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S074 | dev | line 548: comparison '>=' changed to '<' | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S075 | dev | line 549: ADD turned into SUBTRACT | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S076 | dev | line 549: statement 'ADD DALYTRAN-AMT TO ACCT-CURR-CYC-CREDIT' deleted | ✔ sample | ✔ R1-below-limit-before-expiry | ✔ sample | ✔ sample | ✔ sample |
| S077 | hidden | line 551: ADD turned into SUBTRACT | ✔ sample | ✔ R3-negative-amount | ✔ sample | ✔ sample | ✔ sample |
| S078 | hidden | line 551: statement 'ADD DALYTRAN-AMT TO ACCT-CURR-CYC-DEBIT' deleted | ✔ sample | ✔ R3-negative-amount | ✔ sample | ✔ sample | ✔ sample |
| S079 | dev | line 556: statement 'MOVE 109 TO WS-VALIDATION-FAIL-REASON' deleted | · | · | · | · | · |

## Gemini loop (dev survivors of the rule baseline)

- **M17**: killed · 1 Gemini answer(s)
- **M08**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: The only input value for which DALYTRAN-AMT >= 0 and DALYTRAN-AMT > 0 take different branches is DALYTRAN-AMT = 0. In both branches, the statement adds DALYTRAN
- **S006**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: WS-TRANSACTION-COUNT is only used in a SYSOUT DISPLAY statement at line 227 and is never written to any output file (TRANFILE, DALYREJS, ACCTFILE, TCATBALF), ne
- **S005**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: WS-TRANSACTION-COUNT only flows to a SYSOUT DISPLAY statement at line 227 and never influences any observed output (TRANFILE, DALYREJS, ACCTFILE, TCATBALF, or R
- **S008**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: No input can produce different observable output because WS-VALIDATION-FAIL-REASON-DESC is dead before line 209: whenever WS-VALIDATION-FAIL-REASON becomes non-
- **S015**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: DALYTRAN-FILE is opened INPUT and never reopened or written to; 9000-DALYTRAN-CLOSE only sets DALYTRAN-STATUS (unused afterwards) and APPL-RESULT (immediately o
- **S016**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: No input dataset (accounts, xrefs, tcatbals, or transactions) can cause CLOSE TRANSACT-FILE in 9100-TRANFILE-CLOSE to fail with a non-'00' status after OPEN OUT
- **S017**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: XREF-FILE is opened INPUT and never written to, and 9200-XREFFILE-CLOSE only checks XREFFILE-STATUS after CLOSE without modifying RETURN-CODE, counters, or any 
- **S018**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: Skipping 9300-DALYREJS-CLOSE only omits an explicit CLOSE on the sequential output file DALYREJS-FILE and its error check; on GOBACK the COBOL runtime automatic
- **S019**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: Under normal file I/O (where OPEN I-O succeeds and CLOSE returns status '00'), skipping 9400-ACCTFILE-CLOSE has no effect on any observed output because the COB
- **S020**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: No input record values in accounts, xrefs, tcatbals, or transactions can cause CLOSE TCATBAL-FILE to fail with a non-00 file status once the file was opened and
- **S079**: unresolved · 2 Gemini answer(s) · Gemini's equivalence hypothesis: Equivalent for two independent reasons: (1) Unreachable: 2000-POST-TRANSACTION only executes after 1500-B-LOOKUP-ACCT successfully reads the account record with

## Gemini usage (all calls logged, including failures and cache hits)

- summary: calls_cache_hit=13.0, calls_ok=1.0, initial_input_tokens=12055.0, latency_s=207.3, total_cached_tokens=0.0, total_input_tokens=12055.0, total_output_tokens=2790.0, total_thought_tokens=4487.0, total_tokens=19332.0, total_tool_use_tokens=0.0
- guided: calls_cache_hit=10.0, calls_error=8.0, calls_ok=23.0, initial_input_tokens=366992.0, latency_s=1170.6, total_cached_tokens=0.0, total_input_tokens=366992.0, total_output_tokens=21789.0, total_thought_tokens=50398.0, total_tokens=439179.0, total_tool_use_tokens=0.0
- hunt: calls_ok=1.0, initial_input_tokens=16511.0, latency_s=131.0, total_cached_tokens=0.0, total_input_tokens=16511.0, total_output_tokens=2455.0, total_thought_tokens=6749.0, total_tokens=25715.0, total_tool_use_tokens=0.0
- blind: calls_error=1.0, calls_ok=4.0, initial_input_tokens=62949.0, latency_s=309.8, total_cached_tokens=0.0, total_input_tokens=62949.0, total_output_tokens=10751.0, total_thought_tokens=74691.0, total_tokens=148391.0, total_tool_use_tokens=0.0
- live: calls_error=1.0, calls_ok=1.0, initial_input_tokens=15756.0, latency_s=23.9, total_cached_tokens=0.0, total_input_tokens=15756.0, total_output_tokens=1531.0, total_thought_tokens=3414.0, total_tokens=20701.0, total_tool_use_tokens=0.0

Excluded before scoring: S001 (compile_invalid), S007 (duplicate), S031 (duplicate), S033 (duplicate), S036 (duplicate), S059 (duplicate), S068 (duplicate), S069 (duplicate), S072 (duplicate), S073 (duplicate)

Evaluation wall time: 8.4s. Results hold for GnuCOBOL 3.2 under the V2-Digital harness configuration; they are not a claim about IBM Enterprise COBOL.
