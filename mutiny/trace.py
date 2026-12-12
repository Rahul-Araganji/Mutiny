"""Source-line traceability from real execution (not from the model's say-so).

The original program is compiled once with GnuCOBOL -ftraceall. Running a scenario with
COB_SET_TRACE=Y records every statement executed, with its source line. For each test we keep the
set of executed lines; for each line, the tests that execute it. Lines no test ever executes are
listed explicitly (e.g. error paths that need fault injection)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading

from . import config, runner
from .scenario import Scenario

_lock = threading.Lock()
LINE_RE = re.compile(r"Program-Id:\s+CBTRN02C\s+(?:Paragraph:\s+(\S+)|(\S+))\s+Line:\s+(\d+)")


def traced_dir() -> str:
    src = runner.original_source()
    d = os.path.join(config.CACHE_DIR, "traced-" + runner.profile_id() + "-" + runner.source_hash(src))
    with _lock:
        if not os.path.exists(os.path.join(d, "CBTRN02C.so")):
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "CBTRN02C.cbl"), "w", newline="\n") as fh:
                fh.write(src)
            r = subprocess.run(["cobc", "-m", "-ftraceall", *runner.COBC_FLAGS, "-I", config.COPYBOOK_DIR,
                                "-o", os.path.join(d, "CBTRN02C.so"), os.path.join(d, "CBTRN02C.cbl")],
                               capture_output=True, text=True)
            if r.returncode:
                raise runner.HarnessError("traced compile failed: " + r.stderr[-500:])
    return d


def trace(sc: Scenario) -> dict:
    """-> {"lines": sorted executed lines, "paragraphs": [...], "steps": n}. Cached by content."""
    key = f"{runner.profile_id()}-{sc.content_hash()}"
    cache = os.path.join(config.CACHE_DIR, "trace", key + ".json")
    if os.path.exists(cache):
        with open(cache) as fh:
            return json.load(fh)
    d = traced_dir()
    fd, tf = tempfile.mkstemp(prefix="mutiny-trace-", dir=config.RUN_TMP)
    os.close(fd)
    try:
        runner._execute_uncached(d, sc.dd_texts(), {"COB_SET_TRACE": "Y", "COB_TRACE_FILE": tf})
        lines, paras, steps = set(), [], 0
        with open(tf, errors="replace") as fh:
            for l in fh:
                m = LINE_RE.search(l)
                if not m:
                    continue
                steps += 1
                lines.add(int(m.group(3)))
                if m.group(1) and m.group(1) not in paras:
                    paras.append(m.group(1))
    finally:
        os.remove(tf)
    out = {"lines": sorted(lines), "paragraphs": paras, "steps": steps}
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    with open(cache, "w") as fh:
        json.dump(out, fh)
    return out


def statement_lines() -> dict[int, str]:
    """Every PROCEDURE DIVISION statement line -> its text (the denominator for 'never executed')."""
    src = runner.original_source().split("\n")
    out, in_proc = {}, False
    verbs = ("MOVE", "ADD", "SUBTRACT", "COMPUTE", "IF", "PERFORM", "READ", "WRITE", "REWRITE", "OPEN",
             "CLOSE", "DISPLAY", "CALL", "CONTINUE", "INITIALIZE", "GOBACK", "EXIT")
    for i, l in enumerate(src, 1):
        code = l[6:72]
        if "PROCEDURE DIVISION" in code:
            in_proc = True
            continue
        if in_proc and code[:1] != "*" and code.strip().split(" ")[0] in verbs:
            out[i] = code.strip()
    return out


def coverage(scenarios: list[Scenario]) -> dict:
    per = {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=config.WORKERS) as ex:
        for sc, t in zip(scenarios, ex.map(trace, scenarios)):
            per[sc.id] = t
    stmts = statement_lines()
    by_line = {ln: [sid for sid, t in per.items() if ln in t["lines"]] for ln in stmts}
    never = {ln: txt for ln, txt in stmts.items() if not by_line[ln]}
    return {"per_scenario": per, "by_line": by_line, "never_executed": never,
            "statements": len(stmts), "covered": len(stmts) - len(never)}
