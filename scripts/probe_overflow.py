"""Does the ORIGINAL program truncate its limit projection (WS-TEMP-BAL PIC S9(09)V99)?"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from decimal import Decimal
from mutiny import runner, loop
from mutiny.scenario import Scenario
def sc(cyc_credit, amount, limit):
    return Scenario(id="probe", accounts=[{"acct_id": 1, "credit_limit": limit, "expiration_date": "2025-12-31",
        "cyc_credit": cyc_credit}], xrefs=[{"card_num": "4000000000000001", "acct_id": 1}],
        transactions=[{"tran_id": "P1", "card_num": "4000000000000001", "amount": amount,
        "orig_ts": "2022-07-01 10:00:00.000000"}])
for cyc, amt, lim in [("8999999000.00", "999999999.99", "9000000000.00"),
                      ("1000000000.00", "5.00", "100.00"),
                      ("999999990.00", "20.00", "999999999.00")]:
    proj = Decimal(cyc) + Decimal(amt)
    o = runner.execute(runner.original_source(), sc(cyc, amt, lim))
    verdict = "POSTED" if o.files["TRANFILE"] else "REJECTED"
    print(f"cyc_credit={cyc} + amount={amt} = {proj} vs limit {lim}: true answer {'REJECT' if proj > Decimal(lim) else 'POST'}; COBOL {verdict}")
