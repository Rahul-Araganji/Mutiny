"""Demo: produce results for every pack scenario with the Python rewrite, as an outside team would."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mutiny import config, rewrite_check
pack = sys.argv[1] if len(sys.argv) > 1 else os.path.join(config.DATA_DIR, "pack")
out = sys.argv[2] if len(sys.argv) > 2 else "/tmp/mutiny-rewrite-results"
run = rewrite_check.load_candidate(os.path.join(config.MUTINY_DIR, "candidates", "cbtrn02c_modern.py"))
for sid in sorted(os.listdir(pack)):
    inp = os.path.join(pack, sid, "input")
    if not os.path.isdir(inp):
        continue
    texts = {f[:-4]: open(os.path.join(inp, f)).read() for f in os.listdir(inp)}
    obs = run(texts)
    d = os.path.join(out, sid); os.makedirs(d, exist_ok=True)
    for dd, lines in obs.files.items():
        open(os.path.join(d, dd + ".txt"), "w", encoding="latin-1").write("".join(l + "\n" for l in lines or []))
    open(os.path.join(d, "RC.txt"), "w").write(f"{obs.rc}\n")
print(out)
