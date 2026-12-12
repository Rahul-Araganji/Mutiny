import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mutiny import baseline, engine, mutants
sc = baseline.build()
t = time.time(); m = engine.kill_matrix(sc); print(f"{len(sc)} scenarios in {time.time()-t:.1f}s")
for sid, row in m.items():
    print(f"{sid:32s} ref={row.get('ref_status')}/{row.get('ref_rc')} rej={row.get('ref_counts',{}).get('DALYREJS')} posted={row.get('ref_counts',{}).get('TRANFILE')} kills={[k for k,v in row['verdicts'].items() if v['verdict'].startswith('killed')]}")
kb = engine.killed_by(m)
split = mutants.load_split()["split"]
print("SURVIVORS:", [(i, split[i]) for i in engine.eligible_ids() if i not in kb])
