#!/usr/bin/env python3
"""Standalone checker for a Mutiny golden-master pack (no COBOL, no Mutiny install needed).

  python check_pack.py PACK_DIR RESULTS_DIR

RESULTS_DIR/<scenario id>/ must contain what your rewrite produced from PACK_DIR/<id>/input/:
TRANFILE.txt, DALYREJS.txt, ACCTFILE.txt, TCATBALF.txt (fixed-width records, one per line,
indexed files in key order) and RC.txt. Exit code 0 only if every scenario matches."""
import json, os, sys

pack, results = sys.argv[1], sys.argv[2]
man = json.load(open(os.path.join(pack, "manifest.json")))
bad = 0
for s in man["scenarios"]:
    exp_dir, got_dir = os.path.join(pack, s["id"], "expected"), os.path.join(results, s["id"])
    problems = []
    for f in sorted(os.listdir(exp_dir)):
        exp = open(os.path.join(exp_dir, f), encoding="latin-1").read().splitlines()
        p = os.path.join(got_dir, f)
        if not os.path.exists(p):
            problems.append(f"{f}: missing"); continue
        got = open(p, encoding="latin-1").read().splitlines()
        if exp != got:
            n = next((i for i, (a, b) in enumerate(zip(exp, got)) if a != b), min(len(exp), len(got)))
            problems.append(f"{f}: differs at record {n + 1} ({len(exp)} expected, {len(got)} produced)")
    bad += bool(problems)
    print(("PASS " if not problems else "FAIL ") + s["id"] + ("" if not problems else "  " + "; ".join(problems)))
print(f"{len(man['scenarios']) - bad}/{len(man['scenarios'])} scenarios match the COBOL reference")
sys.exit(1 if bad else 0)
