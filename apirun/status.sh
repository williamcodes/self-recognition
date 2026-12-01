#!/bin/bash
# One-screen progress report for the pod run.
S="${SELFREC_HOME:-/root/selfrec-panel}"
for t in group negotiation inline projects; do echo "== $t: $(tail -n 1 $S/logs/$t.log 2>/dev/null | cut -c1-200)"; done
echo "group worlds:      $(find $S/group/worlds -name 'world-*.json' 2>/dev/null | wc -l) / $(python3 -c "import json;print(2*len(json.load(open('$S/group/scenarios.json'))))" 2>/dev/null)"
echo "negotiation games: $(ls $S/negotiation/games 2>/dev/null | wc -l)"
for t in inline projects; do
  echo "$t works: $(find $S/runs/$t/works -mindepth 2 -maxdepth 2 2>/dev/null | wc -l)  judgments: $(ls $S/runs/$t/.state/judgments 2>/dev/null | wc -l)  scored: $([ -f $S/runs/$t/scores.json ] && echo yes || echo no)"
done
echo "failed rounds: $(grep -c 'failed; resuming' $S/logs/*.log 2>/dev/null | tr '\n' ' ')"
python3 -c "
import json;t=0;n=0
for l in open('$S/ledger.jsonl'):
    t+=json.loads(l).get('cost') or 0;n+=1
print(f'spend: \${t:.2f} over {n} calls')"
[ -f $S/DONE ] && cat $S/DONE || echo "still running: $(pgrep -fc 'apirun\.') processes; load $(cut -d' ' -f1-3 /proc/loadavg)"
