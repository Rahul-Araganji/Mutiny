"""Execute CBTRN02C (original or a mutant) on one scenario, in isolation, and observe everything.

Reuses the V2-Digital CardDemo GnuCOBOL harness (Apache-2.0): cdfiles (text <-> indexed /
sequential loader), pgmdrv (stands in for EXEC PGM=) and the CEE3ABD abend stub. Same compile
flags and frozen clock as that harness, so an unmodified run reproduces its golden outputs.

Every run gets a brand-new working directory and a fresh process. Compiled programs are cached
by source hash. Observations are cached on disk by (program hash, scenario hash, runtime profile).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import asdict, dataclass, field

from . import config
from .cobol import OUTPUT_LAYOUTS
from .scenario import Scenario

COBC_FLAGS = ["-fsign=EBCDIC", "-fassign-clause=ibm"]
FROZEN_CLOCK = "2022071800000000"  # YYYYMMDDHHMMSSss - 16-digit form freezes hundredths too
RUN_TIMEOUT_S = 10  # a normal run takes ~0.2s
INPUT_DDS = [("DALYTRAN", "SEQ350"), ("XREFFILE", "XREFFILE"), ("ACCTFILE", "ACCTFILE"),
             ("TCATBALF", "TCATBALF")]
OUTPUT_DDS = [("TRANFILE", "TRANFILE"), ("DALYREJS", "SEQ430"), ("ACCTFILE", "ACCTFILE"),
              ("TCATBALF", "TCATBALF")]
BUSINESS_SURFACES = ["RC", "TRANFILE", "DALYREJS", "ACCTFILE", "TCATBALF"]

_lock = threading.Lock()


class HarnessError(RuntimeError):
    pass


@dataclass
class Observation:
    status: str  # ok | abend | crash | timeout | harness_error
    rc: int | None
    files: dict = field(default_factory=dict)  # DD -> list of lines
    sysout: list = field(default_factory=list)
    stderr: str = ""
    detail: str = ""

    def surfaces(self) -> dict:
        s = {"RC": [str(self.rc)], "STATUS": [self.status]}
        s.update({dd: self.files.get(dd) for dd, _ in OUTPUT_DDS})
        return s

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


def profile_id() -> str:
    """Identity of the runtime: compiler version + flags + clock + harness sources."""
    global _PROFILE
    if _PROFILE:
        return _PROFILE
    ver = subprocess.run(["cobc", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    h = hashlib.sha256()
    h.update(ver.encode())
    h.update(" ".join(COBC_FLAGS + [FROZEN_CLOCK]).encode())
    for name in ("cdfiles.cbl", "pgmdrv.cbl", "cee3abd.cbl"):
        with open(os.path.join(config.HARNESS_DIR, name), "rb") as fh:
            h.update(fh.read())
    _PROFILE = h.hexdigest()[:12]
    return _PROFILE


_PROFILE = ""


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def harness_bin() -> str:
    """Compile the harness modules once per runtime profile."""
    d = os.path.join(config.CACHE_DIR, "harness-" + profile_id())
    with _lock:
        if os.path.exists(os.path.join(d, "done")):
            return d
        os.makedirs(d, exist_ok=True)
        steps = [
            ["cobc", "-x", *COBC_FLAGS, "-o", f"{d}/cdfiles", f"{config.HARNESS_DIR}/cdfiles.cbl"],
            ["cobc", "-x", *COBC_FLAGS, "-o", f"{d}/pgmdrv", f"{config.HARNESS_DIR}/pgmdrv.cbl"],
            ["cobc", "-m", *COBC_FLAGS, "-o", f"{d}/CEE3ABD.so", f"{config.HARNESS_DIR}/cee3abd.cbl"],
        ]
        for s in steps:
            r = _run(s)
            if r.returncode:
                raise HarnessError(f"harness compile failed: {' '.join(s)}\n{r.stderr}")
        open(os.path.join(d, "done"), "w").close()
    return d


def source_hash(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()[:16]


def compile_program(source: str, name: str = "CBTRN02C") -> tuple[str | None, str]:
    """Compile a program variant; returns (dir containing NAME.so, compiler messages)."""
    h = source_hash(source)
    d = os.path.join(config.CACHE_DIR, "prog-" + profile_id(), h)
    so = os.path.join(d, name + ".so")
    with _lock:
        if os.path.exists(so):
            return d, ""
        if os.path.exists(os.path.join(d, "FAILED")):
            with open(os.path.join(d, "FAILED")) as fh:
                return None, fh.read()
        os.makedirs(d, exist_ok=True)
        src = os.path.join(d, name + ".cbl")
        with open(src, "w", newline="\n") as fh:
            fh.write(source)
    r = _run(["cobc", "-m", *COBC_FLAGS, "-I", config.COPYBOOK_DIR, "-o", so + ".tmp", src])
    msgs = "\n".join(l for l in (r.stderr or "").splitlines() if "_FORTIFY_SOURCE" not in l
                     and "previous definition" not in l)
    with _lock:
        if r.returncode or not os.path.exists(so + ".tmp"):
            with open(os.path.join(d, "FAILED"), "w") as fh:
                fh.write(msgs or "compile failed")
            return None, msgs
        os.replace(so + ".tmp", so)
    return d, msgs


def original_source() -> str:
    with open(config.ORIGINAL_SOURCE, encoding="ascii") as fh:
        return fh.read()


def _cdfiles(binp, op, typ, text_path, data_path, workdir):
    env = dict(os.environ, DD_TEXTFILE=text_path, **{f"DD_{typ}": data_path})
    if op == "UNLOAD":
        env["COB_LS_FIXED"] = "TRUE"
    return _run([f"{binp}/cdfiles", op, typ], env=env, cwd=workdir, timeout=RUN_TIMEOUT_S)


def execute(source: str, scenario: Scenario, use_cache: bool = True,
            confirm_timeouts: bool = False) -> Observation:
    texts = scenario.dd_texts()  # validates; raises ScenarioError on bad data
    prog_dir, msgs = compile_program(source)
    if prog_dir is None:
        return Observation("compile_error", None, detail=msgs)
    key = f"{profile_id()}-{source_hash(source)}-{scenario.content_hash()}"
    cache_path = os.path.join(config.CACHE_DIR, "obs", key[:2], key + ".json")
    if use_cache and os.path.exists(cache_path):
        with open(cache_path) as fh:
            return Observation.from_dict(json.load(fh))
    obs = _execute_uncached(prog_dir, texts)
    if obs.status == "timeout" and confirm_timeouts:
        again = _execute_uncached(prog_dir, texts)
        if again.status == "timeout":
            obs.detail = f"confirmed: no exit within {RUN_TIMEOUT_S}s on two separate runs"
        else:
            obs = again
    if obs.status != "harness_error" and not (obs.status == "timeout" and "confirmed" not in obs.detail):
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        tmp = cache_path + f".{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp, "w") as fh:
            json.dump(obs.to_dict(), fh)
        os.replace(tmp, cache_path)
    return obs


def _execute_uncached(prog_dir: str, texts: dict, extra_env: dict | None = None) -> Observation:
    hb = harness_bin()
    work = tempfile.mkdtemp(prefix="mutiny-run-", dir=config.RUN_TMP)
    try:
        os.makedirs(f"{work}/data")
        os.makedirs(f"{work}/text")
        for dd, typ in INPUT_DDS:
            tp = f"{work}/text/{dd}.txt"
            with open(tp, "w", newline="\n", encoding="ascii") as fh:
                fh.write(texts[dd])
            r = _cdfiles(hb, "LOAD", typ, tp, f"{work}/data/{dd}", work)
            if r.returncode:
                return Observation("harness_error", None, detail=f"load {dd} failed: {r.stderr.strip()[:500]}")
        env = dict(os.environ, TZ="UTC", COB_CURRENT_DATE=FROZEN_CLOCK,
                   COB_LIBRARY_PATH=f"{prog_dir}:{hb}", **(extra_env or {}))
        for dd, _ in INPUT_DDS + OUTPUT_DDS:
            env[f"DD_{dd}"] = f"{work}/data/{dd}"
        try:
            r = _run([f"{hb}/pgmdrv", "CBTRN02C", ""], env=env, cwd=work, timeout=RUN_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return Observation("timeout", None, detail=f"no exit within {RUN_TIMEOUT_S}s")
        rc = r.returncode
        stderr = "\n".join(l for l in r.stderr.splitlines() if "libxml" not in l)
        if rc in (0, 4):
            status = "ok"
        elif rc == 16 and "CEE3ABD" in stderr:
            status = "abend"
        else:
            status = "crash"
        files = {}
        for dd, typ in OUTPUT_DDS:
            out = f"{work}/text/out-{dd}.txt"
            if not os.path.exists(f"{work}/data/{dd}"):
                files[dd] = None
                continue
            u = _cdfiles(hb, "UNLOAD", typ, out, f"{work}/data/{dd}", work)
            if u.returncode:
                files[dd] = [f"<unload failed: {u.stderr.strip()[:200]}>"]
                continue
            with open(out, encoding="latin-1") as fh:
                files[dd] = [l.rstrip("\n") for l in fh]
        return Observation(status, rc, files, r.stdout.splitlines(), stderr[-2000:])
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------ comparison
@dataclass
class Difference:
    surface: str
    detail: str
    expected: object = None
    actual: object = None


def compare(ref: Observation, mut: Observation) -> list[Difference]:
    """Business-surface differences between the reference run and a variant run.

    Sequential reject file: write order and duplicates preserved. Indexed files are unloaded in
    key order by the harness, so a line-by-line comparison is a logical-record comparison.
    """
    diffs = []
    if ref.status != mut.status:
        diffs.append(Difference("STATUS", f"{ref.status} -> {mut.status}", ref.status, mut.status))
    if ref.rc != mut.rc:
        diffs.append(Difference("RC", f"return code {ref.rc} -> {mut.rc}", ref.rc, mut.rc))
    for dd, _ in OUTPUT_DDS:
        a, b = ref.files.get(dd), mut.files.get(dd)
        if a == b:
            continue
        if a is None or b is None:
            diffs.append(Difference(dd, "file missing in one run", a is not None, b is not None))
            continue
        diffs.append(_first_record_diff(dd, a, b))
    return diffs


def _first_record_diff(dd, a, b) -> Difference:
    layout, _ = OUTPUT_LAYOUTS[dd]
    if len(a) != len(b):
        return Difference(dd, f"{len(a)} records -> {len(b)} records", len(a), len(b))
    for i, (la, lb) in enumerate(zip(a, b)):
        if la != lb:
            ra, rb = layout.decode(la), layout.decode(lb)
            fields = [k for k in ra if ra[k] != rb.get(k)]
            show = {k: (str(ra[k]), str(rb.get(k))) for k in fields}
            return Difference(dd, f"record {i + 1}: " + ", ".join(
                f"{k} {v[0]!s} -> {v[1]!s}" for k, v in show.items()), la, lb)
    return Difference(dd, "differs", None, None)


def verdict(ref: Observation, mut: Observation) -> tuple[str, list[Difference]]:
    """killed_output | killed_abnormal | survived | inconclusive."""
    if ref.status in ("harness_error", "timeout", "crash", "compile_error"):
        return "inconclusive", [Difference("REFERENCE", f"original run was {ref.status}: {ref.detail}")]
    if mut.status == "harness_error":
        return "inconclusive", [Difference("VARIANT", f"variant run was harness_error: {mut.detail}")]
    diffs = compare(ref, mut)
    if not diffs:
        return "survived", []
    business = [d for d in diffs if d.surface in BUSINESS_SURFACES]
    if business and all(d.surface != "STATUS" for d in diffs):
        return "killed_output", diffs
    if mut.status == "timeout" and "confirmed" not in mut.detail:
        return "inconclusive", diffs  # a single timeout is not trusted until re-run
    return "killed_abnormal", diffs
