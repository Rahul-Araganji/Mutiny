#!/usr/bin/env bash
# Round 2 demo, safe mode: every Gemini answer comes from the cache (no network, no quota).
# Usage (inside WSL): bash demo.sh        Then open the review screen: bash review.sh
cd "$(dirname "$(readlink -f "$0")")"
export MUTINY_REPLAY=1
pause() { read -r -p $'\n[press Enter] ' _; }
echo "== 1. The base is real: unmodified AWS CardDemo program vs its published outputs"
bash mutiny.sh selftest 2>/dev/null | tail -6; pause
echo "== 2. Do the tests catch planted mistakes? (sample data, rules, Gemini)"
bash mutiny.sh evaluate 2>/dev/null | sed -n "8,16p"; pause
echo "== 3. Gemini closes the gap the rules missed (replayed from cache)"
bash mutiny.sh generate guided --only M17 2>/dev/null | tail -2; pause
echo "== 4. A Python rewrite checked against the COBOL"
bash mutiny.sh rewrite-check 2>/dev/null | head -12; pause
echo "== 5. What Mutiny found in the original program"
grep "^## F" FINDINGS.md
echo; echo "AI proposes, the machine proves, a human decides.  ->  bash review.sh  (http://localhost:8501)"
