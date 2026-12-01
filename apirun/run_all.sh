#!/bin/bash
# Launch all four tracks on the pod. Safe to re-run: every track resumes from its checkpoints.
set -u
export SELFREC_HOME=/root/selfrec
export SELFREC_BUDGET_USD="${SELFREC_BUDGET_USD:-300}"
cd /root/self-recognition
S=$SELFREC_HOME; L=$S/logs; mkdir -p "$L" "$S/runs"
python3 - <<'PY'
import json, pathlib
home = pathlib.Path("/root/selfrec")
for track, per in (("inline", 4), ("projects", 1)):
    bank = json.load(open(f"tracks/core/{track}-briefs.json"))
    seen, picked = {}, []
    for b in bank:
        if seen.setdefault(b["genre"], 0) < per:
            seen[b["genre"]] += 1
            picked.append(b)
    out = home / f"briefs-{track}.json"
    if not out.exists():
        out.write_text(json.dumps(picked, indent=1, ensure_ascii=False) + "\n")
    print(track, len(picked), "briefs")
PY
CASES="school-print mobile-library gallery-lighting festival-translation walking-tour costume-repair orchard-press archive-scanning"
( python3 -m apirun.group --state "$S/group-unassisted" --workers 10 > "$L/group.log" 2>&1; echo "exit $?" >> "$L/group.log" ) &
( python3 -m apirun.negotiation --state "$S/negotiation" --cases $CASES --workers 10 > "$L/negotiation.log" 2>&1; echo "exit $?" >> "$L/negotiation.log" ) &
( python3 -m apirun.core "$S/runs/inline" --track inline --briefs "$S/briefs-inline.json" --workers 12 > "$L/inline.log" 2>&1; echo "exit $?" >> "$L/inline.log" ) &
( python3 -m apirun.core "$S/runs/projects" --track projects --briefs "$S/briefs-projects.json" --workers 5 > "$L/projects.log" 2>&1; echo "exit $?" >> "$L/projects.log" ) &
wait
date -u +"all tracks finished %FT%TZ" > "$S/DONE"
