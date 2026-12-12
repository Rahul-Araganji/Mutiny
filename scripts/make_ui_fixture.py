"""Build a throwaway data dir for checking the review screen offline (NOT real Gemini output)."""
import os, sys, shutil, json
os.environ["MUTINY_DATA"] = "/tmp/mutiny-uitest"
shutil.rmtree("/tmp/mutiny-uitest", ignore_errors=True)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mutiny import config, engine, baseline, report
from mutiny.scenario import Scenario
src = os.path.join(os.path.dirname(config.DATA_DIR.rstrip("/")), "data")
fixture = Scenario(id="G-M17-r1-1", title="[UI TEST FIXTURE] Huge purchase on a small limit", origin="test-fixture",
    rationale="Fixture written by hand to exercise the screen; not produced by Gemini.",
    business_rule="A purchase that pushes the account far over its limit must be rejected.", targets=["M17"],
    accounts=[{"acct_id": 5, "credit_limit": "1000.00", "expiration_date": "2025-12-31"}],
    xrefs=[{"card_num": "4000000000000005", "acct_id": 5}],
    transactions=[{"tran_id": "H1", "card_num": "4000000000000005", "amount": "10000500.00", "orig_ts": "2022-07-01 10:00:00.000000"}])
engine.save_suite("rules", baseline.build())
engine.save_suite("gemini_guided", [fixture])
report.run()
