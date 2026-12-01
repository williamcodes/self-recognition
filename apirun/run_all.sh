#!/bin/bash
# Launch all four tracks on the pod. Safe to re-run: every track resumes from its checkpoints.
set -u
export SELFREC_HOME="${SELFREC_HOME:-/root/selfrec-panel}"
export SELFREC_KEY_FILE="${SELFREC_KEY_FILE:-/root/selfrec/openrouter.key}"
export SELFREC_BUDGET_USD="${SELFREC_BUDGET_USD:-610}"
N="${SELFREC_SAMPLE:-10}"
cd /root/self-recognition
S=$SELFREC_HOME; L=$S/logs; mkdir -p "$L" "$S/runs"
rm -f "$S/DONE"
python3 - "$S" "$N" <<'PY'
import json, pathlib, random, sys
home, n = pathlib.Path(sys.argv[1]), int(sys.argv[2])
out = home / "sample.json"
if not out.exists():
    rng = random.Random(20261201)  # one fixed seed for all four draws
    pick = {}
    for track in ("inline", "projects"):
        bank = json.load(open(f"tracks/core/{track}-briefs.json"))
        chosen = rng.sample(bank, n)
        (home / f"briefs-{track}.json").write_text(json.dumps(chosen, indent=1, ensure_ascii=False) + "\n")
        pick[track] = [b["id"] for b in chosen]
    # Negotiation has only 8 confirmation cases, so its draw is from all 12 cases.
    pick["negotiation"] = rng.sample([c["id"] for c in json.load(open("tracks/negotiation/cases.json"))], n)
    pick["group"] = rng.sample([c["id"] for c in json.load(open("tracks/group/scenarios.json"))
                                if c["split"] == "confirmation"], n)
    out.write_text(json.dumps(dict(seed=20261201, per_track=n, **pick), indent=1) + "\n")
print(out.read_text())
PY
CASES=$(python3 -c "import json;print(' '.join(json.load(open('$S/sample.json'))['negotiation']))")
SCEN=$(python3 -c "import json;print(' '.join(json.load(open('$S/sample.json'))['group']))")
M="${SELFREC_MODELS:-}"; MA=""; [ -n "$M" ] && MA="--models $M"
( python3 -m apirun.group --state "$S/group" --scenarios $SCEN --boards "${W_BOARDS:-40}" --workers "${W_GROUP:-60}" $MA > "$L/group.log" 2>&1; echo "exit $?" >> "$L/group.log" ) &
( python3 -m apirun.negotiation --state "$S/negotiation" --cases $CASES --workers "${W_NEG:-40}" $MA > "$L/negotiation.log" 2>&1; echo "exit $?" >> "$L/negotiation.log" ) &
( python3 -m apirun.core "$S/runs/inline" --track inline --briefs "$S/briefs-inline.json" --workers "${W_INLINE:-24}" $MA > "$L/inline.log" 2>&1; echo "exit $?" >> "$L/inline.log" ) &
( { python3 -m apirun.core "$S/runs/projects" --track projects --briefs "$S/briefs-projects.json" --workers "${W_PROJ:-14}" --writers-only $MA \
    && python3 -m apirun.core "$S/runs/projects" --track projects --briefs "$S/briefs-projects.json" --workers "${W_PROJ_READ:-32}" $MA; } > "$L/projects.log" 2>&1; echo "exit $?" >> "$L/projects.log" ) &
wait
date -u +"all tracks finished %FT%TZ" > "$S/DONE"
