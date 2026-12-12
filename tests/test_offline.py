"""Offline tests: no Gemini key needed. Run: bash mutiny.sh-free:  python -m pytest -q tests  (or python tests/test_offline.py)"""
import os, sys, json, tempfile
# isolate test output from the real results: suites, logs and review decisions go to a temp dir
os.environ.setdefault("MUTINY_DATA", tempfile.mkdtemp(prefix="mutiny-test-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from decimal import Decimal
from mutiny import cobol, scenario, runner, mutants, engine, loop, gemini_client

def test_overpunch_roundtrip():
    f = cobol.S("A", 9, 2)
    for v in ["0.00", "-0.01", "12.34", "-999999999.99", "999999999.99"]:
        assert f.decode(f.encode(v)) == Decimal(v), v
    for bad in ["1000000000.00", "1.234", "abc"]:
        try:
            f.encode(bad); assert False, bad
        except cobol.FieldError:
            pass
    try:
        f.encode(1.5); assert False
    except cobol.FieldError:
        pass

def test_validation_rejects_bad_model_output():
    s = scenario.Scenario(id="x", accounts=[{"acct_id": 1, "credit_limit": "12.345", "expiration_date": "2025/01/01"}],
                          xrefs=[{"card_num": "123", "acct_id": 1}],
                          transactions=[{"tran_id": "X" * 17, "card_num": "4000000000000001", "amount": "1.00", "orig_ts": "bad"}])
    p = " | ".join(s.validate())
    for frag in ["decimal places", "YYYY-MM-DD", "exactly 16", "longer than 16", "orig_ts"]:
        assert frag in p, frag

def test_mutants_apply_cleanly():
    src = runner.original_source()
    for m in mutants.CATALOG:
        out = mutants.apply(src, m)
        assert out != src and all(len(l.rstrip()) <= 80 for l in out.split("\n"))

def test_guided_loop_with_fake_gemini(monkeypatch=None):
    """A fake Gemini returns first an invalid answer, then a scenario that exposes M17."""
    calls = []
    good = {"analysis": "projection over 10 million truncates in a 7-digit field", "may_be_equivalent": False,
            "scenarios": [{"id": "s", "title": "Huge purchase on small limit", "rationale": "r", "business_rule": "b",
                           "accounts": [{"acct_id": 5, "credit_limit": "1000.00", "expiration_date": "2025-12-31"}],
                           "xrefs": [{"card_num": "4000000000000005", "acct_id": 5}], "tcatbals": [],
                           "transactions": [{"tran_id": "H1", "card_num": "4000000000000005", "amount": "10000500.00",
                                             "orig_ts": "2022-07-01 10:00:00.000000"}]}]}
    bad = {"analysis": "x", "may_be_equivalent": False, "scenarios": [{"id": "s", "title": "t", "rationale": "", "business_rule": "",
            "accounts": [], "xrefs": [], "tcatbals": [], "transactions": [{"tran_id": "1", "card_num": "short", "amount": "1.001", "orig_ts": "x"}]}]}
    def fake(prompt, schema, purpose, temperature=0.4, variant=0):
        calls.append((purpose, "YOUR PREVIOUS ATTEMPT FAILED" in prompt))
        if purpose == "summary":
            return {"data": {"purpose": "p", "business_rules": []}, "request_id": "sum", "cached": True}
        data = bad if len([c for c in calls if c[0].startswith("guided")]) == 1 else good
        return {"data": data, "request_id": f"r{len(calls)}", "cached": False, "parse_error": None}
    orig = gemini_client.generate_json
    loop.gemini_client.generate_json = fake
    try:
        out = loop.guided(["M17"], [], progress=lambda *_: None)
    finally:
        loop.gemini_client.generate_json = orig
    r = out["results"]["M17"]
    assert r["status"] == "killed" and r["rounds"] == 2, r
    assert calls[-1][1], "second request must carry the validation feedback"
    assert out["kept"][0].targets == ["M17"]

def test_hidden_mutants_never_reach_gemini():
    hid = mutants.hidden_ids()[0]
    try:
        loop.guided([hid], [], progress=lambda *_: None); assert False
    except AssertionError as e:
        assert "hidden" in str(e)

def test_rewrite_agrees_on_sample_and_hunt_finds_truncation():
    from mutiny import rewrite_check, config
    cand = os.path.join(config.MUTINY_DIR, "candidates", "cbtrn02c_modern.py")
    out = rewrite_check.check(cand, suites=(), include_sample=True)
    assert out["agree"] == 1, out["rows"]  # 300 transactions, byte-identical
    f1 = {"scenarios": [{"id": "x", "title": "cycle credit past a billion", "rationale": "", "business_rule": "",
          "accounts": [{"acct_id": 1, "credit_limit": "100.00", "expiration_date": "2025-12-31", "cyc_credit": "1000000000.00"}],
          "xrefs": [{"card_num": "4000000000000001", "acct_id": 1}], "tcatbals": [],
          "transactions": [{"tran_id": "P1", "card_num": "4000000000000001", "amount": "5.00", "orig_ts": "2022-07-01 10:00:00.000000"}]}]}
    def fake(prompt, schema, purpose, temperature=0.4, variant=0):
        return {"data": {"purpose": "p", "business_rules": []} if purpose == "summary" else f1,
                "request_id": purpose, "cached": True, "parse_error": None}
    orig = loop.gemini_client.generate_json
    loop.gemini_client.generate_json = fake
    try:
        res = loop.hunt(cand, [], progress=lambda *_: None)
    finally:
        loop.gemini_client.generate_json = orig
        p = os.path.join(config.SUITES_DIR, "gemini_hunt.json")
        if os.path.exists(p): os.remove(p)
    assert res["found"] and res["found"][0]["diffs"][0]["surface"] in ("RC", "TRANFILE", "DALYREJS")

def test_network_drop_is_retried_then_succeeds():
    from mutiny import gemini_client as gc
    calls = []
    class R: output_text = '{"ok": 1}'
    def flaky(*a):
        calls.append(1)
        if len(calls) < 3: raise OSError("[Errno -3] Temporary failure in name resolution")
        return R()
    saved = gc._call_api, gc.time.sleep, gc.api_key
    gc._call_api, gc.api_key = flaky, lambda: "test"
    gc.time.sleep = lambda s: None
    try:
        r = gc.generate_json("network test", {}, "test")
    finally:
        gc._call_api, gc.time.sleep, gc.api_key = saved
    assert r["data"] == {"ok": 1} and len(calls) == 3

def test_used_up_quota_fails_fast_and_hangs_are_cut():
    """Regression: the SDK once slept 17 hours on a quota reply. Uses a local fake server."""
    import threading, time
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from mutiny import gemini_client as gc
    hits = []
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append(self.path)
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            body = b'{"error":{"message":"limit: 20 requests per day on Free Tier","code":"too_many_requests"}}'
            self.send_response(429); self.send_header("Retry-After", "63000")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def log_message(self, *a): pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    saved, os.environ["MUTINY_GEMINI_BASE_URL"] = gc.api_key, f"http://127.0.0.1:{srv.server_port}"
    gc.api_key = lambda: "test"
    t0 = time.time()
    try:
        gc.generate_json("quota test", {"type": "object"}, "test"); assert False
    except gc.QuotaExhausted:
        pass
    finally:
        gc.api_key = saved; del os.environ["MUTINY_GEMINI_BASE_URL"]; srv.shutdown()
    assert len(hits) == 1 and time.time() - t0 < 30, (hits, time.time() - t0)
    old, gc.REQUEST_TIMEOUT_S = gc.REQUEST_TIMEOUT_S, -14.5
    try:
        gc._bounded(time.sleep, 60); assert False
    except TimeoutError:
        pass
    finally:
        gc.REQUEST_TIMEOUT_S = old

def test_live_demo_call_proves_by_execution_and_saves_nothing():
    good = {"may_be_equivalent": False, "scenarios": [{"id": "s", "title": "Huge purchase", "rationale": "r", "business_rule": "b",
            "accounts": [{"acct_id": 5, "credit_limit": "1000.00", "expiration_date": "2025-12-31"}],
            "xrefs": [{"card_num": "4000000000000005", "acct_id": 5}], "tcatbals": [],
            "transactions": [{"tran_id": "H1", "card_num": "4000000000000005", "amount": "10000500.00",
                              "orig_ts": "2022-07-01 10:00:00.000000"}]}]}
    orig, out = gemini_client.generate_json, []
    loop.gemini_client.generate_json = lambda *a, **k: {"data": good, "request_id": "x", "latency_s": 1.0}
    before = sorted(os.listdir(os.environ["MUTINY_DATA"] + "/suites"))
    try:
        assert loop.live("M17", progress=out.append)
    finally:
        loop.gemini_client.generate_json = orig
    assert any("CAUGHT" in x for x in out) and before == sorted(os.listdir(os.environ["MUTINY_DATA"] + "/suites"))

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
