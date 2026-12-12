"""Gate check: sample scenario round-trips byte-exactly and the original reproduces golden."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mutiny import config, runner, scenario

sc = scenario.from_sample(config.CARDDEMO_HOME)
texts = sc.dd_texts()
data = os.path.join(config.CARDDEMO_HOME, "app", "data", "ASCII")
for dd, fn in [("ACCTFILE", "acctdata.txt"), ("XREFFILE", "cardxref.txt"), ("TCATBALF", "tcatbal.txt"), ("DALYTRAN", "dailytran.txt")]:
    want = [l.rstrip("\r\n") for l in open(os.path.join(data, fn), encoding="ascii") if l.strip()]
    got = texts[dd].splitlines()
    width = len(got[0])
    same = all(g == w.ljust(width) for g, w in zip(got, want)) and len(got) == len(want)
    print(f"roundtrip {dd:9s} {len(got)} records: {'EXACT' if same else 'MISMATCH'}")
t = time.time()
obs = runner.execute(runner.original_source(), sc, use_cache=False)
print("run:", obs.status, "rc", obs.rc, f"{time.time()-t:.2f}s")
gold = os.path.join(config.CARDDEMO_HOME, "legacy", "golden", "CBTRN02C")
ok = True
for dd in ["TRANFILE", "DALYREJS", "ACCTFILE", "TCATBALF"]:
    g = [l.rstrip("\r\n") for l in open(os.path.join(gold, dd + ".txt"), encoding="latin-1")]
    m = g == obs.files[dd]
    ok &= m
    print(f"golden {dd:9s} {'MATCH' if m else 'DIFF'} ({len(obs.files[dd])} records)")
print("SELFTEST", "PASS" if ok else "FAIL")
