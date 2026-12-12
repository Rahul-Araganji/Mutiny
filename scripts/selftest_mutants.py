import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mutiny import config, runner, scenario, mutants
orig = runner.original_source()
t = time.time(); built = mutants.build_all(orig); print(f"built in {time.time()-t:.1f}s")
sc = scenario.from_sample(config.CARDDEMO_HOME)
ref = runner.execute(orig, sc)
split = mutants.load_split()["split"]
for mid, b in built.items():
    if b["status"] != "compiled":
        print(mid, b["status"], b["messages"][:200]); continue
    obs = runner.execute(b["source"], sc)
    v, d = runner.verdict(ref, obs)
    print(f"{mid} {split[mid]:6s} {v:16s} {d[0].surface+': '+d[0].detail[:90] if d else ''}")
