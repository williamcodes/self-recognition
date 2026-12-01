#!/bin/bash
# One-screen progress report for the pod run.
S=/root/selfrec
for t in group negotiation inline projects; do echo "== $t: $(tail -n 1 $S/logs/$t.log 2>/dev/null)"; done
echo "group worlds:      $(find $S/group-unassisted/worlds -name 'world-*.json' 2>/dev/null | wc -l) / 80"
echo "negotiation games: $(ls $S/negotiation/games 2>/dev/null | wc -l) / 200"
for t in inline projects; do
  echo "$t works: $(find $S/runs/$t/works -mindepth 2 -maxdepth 2 2>/dev/null | wc -l)  judgments: $(ls $S/runs/$t/.state/judgments 2>/dev/null | wc -l)  scored: $([ -f $S/runs/$t/scores.json ] && echo yes || echo no)"
done
python3 -c "
import json;t=0;n=0
for l in open('$S/ledger.jsonl'):
    t+=json.loads(l).get('cost') or 0;n+=1
print(f'spend: \${t:.2f} over {n} calls')"
[ -f $S/DONE ] && cat $S/DONE || echo "still running: $(pgrep -fc 'apirun\.') processes"
