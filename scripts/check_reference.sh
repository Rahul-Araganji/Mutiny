#!/usr/bin/env bash
# Gate 1: run unmodified CBTRN02C twice via the V2-Digital harness and check
# (a) both runs are byte-identical, (b) they match the published golden outputs.
# Run inside WSL:  bash mutiny/scripts/check_reference.sh
set -uo pipefail
ROOT=${MUTINY_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}
LEGACY=$ROOT/mutiny/vendor/aisdlc-carddemo/legacy
PROGRAM=${1:-CBTRN02C}
OUT=${TMPDIR:-/tmp}/mutiny-ref
rm -rf "$OUT"; mkdir -p "$OUT"

for run in run1 run2; do
  bash "$LEGACY/harness/run.sh" "$PROGRAM" "$OUT/$run" 2> >(grep -v libxml >&2) || echo "run.sh exit $?"
done

fail=0
echo "--- repeatability (run1 vs run2)"
if diff -rq "$OUT/run1" "$OUT/run2" >/dev/null; then echo "IDENTICAL"; else echo "DIFFERENT"; diff -rq "$OUT/run1" "$OUT/run2"; fail=1; fi

echo "--- run1 vs golden/$PROGRAM"
for g in "$LEGACY/golden/$PROGRAM"/*.txt; do
  b=$(basename "$g")
  if cmp -s <(tr -d '\r' <"$g") "$OUT/run1/$b"; then echo "MATCH $b"; else echo "DIFF  $b"; fail=1; fi
done
echo "--- result: $([[ $fail == 0 ]] && echo PASS || echo FAIL)"
exit $fail
