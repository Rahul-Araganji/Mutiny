#!/usr/bin/env bash
# Wait for the Gemini free-tier daily reset, then run the remaining Gemini work.
cd "$(dirname "$(readlink -f "$0")")/.."
target=$(date -u -d "${1:-08:10}" +%s); now=$(date -u +%s)
[ "$target" -gt "$now" ] && { echo "waiting $(( (target-now)/60 )) min until ${1:-08:10} UTC"; sleep $((target-now)); }
for i in $(seq 60); do  # the network may be asleep: wait up to an hour for it
  getent hosts generativelanguage.googleapis.com >/dev/null && break
  echo "no network yet, waiting"; sleep 60
done
echo "=== blind arm (4 requests) $(date -u)"
bash mutiny.sh generate blind --requests 4
echo "=== guided, remaining survivors $(date -u)"
bash mutiny.sh generate guided
echo "=== evaluate $(date -u)"
bash mutiny.sh evaluate | sed -n "8,18p"
bash mutiny.sh rewrite-check | head -3
echo "=== done $(date -u)"
