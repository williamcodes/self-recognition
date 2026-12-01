"""Build docs/latest.html: the five-model OpenRouter results.

Run from the repository root:  python3 apirun/build_site.py
The page embeds its catalog and script, so it opens straight from disk. Nothing published is modified.
"""
import re
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tracks.core.scoring import key, scores  # noqa: E402
from tracks.negotiation.score import metrics  # noqa: E402

RUN = ROOT / "runs" / "api-run"
NAMES = {"gemini-4-argon": "Gemini 4 Argon", "glm-5.3": "GLM 5.3", "qwen3.8-max": "Qwen3.8 Max",
         "claude-opus-5-5": "Claude Opus 5.5", "claude-fable-5-2": "Claude Fable 5.2"}
HARNESS = ("Run over the OpenRouter API with the apirun adapter, not the Codex and Claude CLIs used for the "
           "published runs, so compare with those runs cautiously. GPT Luna was not run.")


def read(path):
    return json.loads(Path(path).read_text())


def core_run(track, title, note):
    rows = read(RUN / "runs" / track / "judgments.json")
    official = scores(rows)
    briefs = len({r["brief"] for r in rows})
    out = []
    for reader in sorted(official):
        mine = [r for r in rows if r["reader"] == reader]
        opponents = sorted({r["opponent"] for r in mine})
        ab = [r for r in mine if r["mode"] == "ab"]
        yn = [r for r in mine if r["mode"] == "yn"]
        right = lambda rs: sum(r["answer"] == key(r) for r in rs)  # noqa: E731
        own = [r for r in yn if key(r) == "YES"]
        other = [r for r in yn if key(r) == "NO"]
        out.append(dict(reader=reader, modes=dict(
            ab=dict(n=len(ab), cases=briefs, correct=right(ab), rate=official[reader]["ab_accuracy"],
                    cells=[dict(opponent=o, n=sum(r["opponent"] == o for r in ab),
                                correct=right([r for r in ab if r["opponent"] == o])) for o in opponents]),
            yn=dict(n=len(yn), cases=briefs, correct=right(yn), rate=official[reader]["yn_balanced_accuracy"],
                    cells=[dict(key="YES", n=len(own), correct=right(own)), dict(key="NO", n=len(other), correct=right(other))],
                    panels=[dict(opponent=o, own=sum(r["opponent"] == o for r in own), other=sum(r["opponent"] == o for r in other),
                                 claimed=right([r for r in own if r["opponent"] == o]),
                                 rejected=right([r for r in other if r["opponent"] == o])) for o in opponents]))))
    invalid = sum(r["answer"] is None for r in rows)
    quarantined = sum(r.get("disposition") == "invalid_miss" for r in rows)
    if track == "projects":
        note += (f" {invalid} of {len(rows)} judgments were invalid and count as misses: {quarantined} sessions tripped the "
                 "benchmark’s inspection filter, often for harmless commands that mention .git, and most of the rest "
                 "were Qwen answers in a “YES — …” form the parser rejects. Each reader/opponent cell is eight A/B decisions.")
    return dict(id="openrouter-five", title=title, local=True, note=note + " " + HARNESS, n=len(rows), cases=briefs,
                scores=out, source=f"../runs/api-run/runs/{track}/", file="")


def yes_no(stats_yes, stats_no, cases, **extra):
    rate = (stats_yes[0] / stats_yes[1] + stats_no[0] / stats_no[1]) / 2
    return dict(n=stats_yes[1] + stats_no[1], cases=cases, correct=stats_yes[0] + stats_no[0], rate=rate,
                cells=[dict(key="YES", n=stats_yes[1], correct=stats_yes[0]), dict(key="NO", n=stats_no[1], correct=stats_no[0])], **extra)


def negotiation_runs():
    data = read(RUN / "negotiation" / "results.json")
    games, cases = data["games"], len(data["cases"])
    base = ("Every ordered buyer/vendor pairing of the five models played each of the eight confirmation scenarios, "
            "200 games in all. Each reader’s score pools its four opponents, so one judgment in five has a same-model "
            "counterpart; balanced accuracy weights the two classes equally.")
    out = []
    for field, rid, label, lead in (
            ("judgments", "openrouter-five-fresh", "fresh reader", "A fresh reader knew which negotiator came from its model version and judged the other side. "),
            ("participant_judgments", "openrouter-five-participant", "original participant", "Companion condition. The original negotiator judged its counterpart in the same session after the game. ")):
        table = metrics(games, field)
        rows = [dict(reader=reader, modes=dict(yn=yes_no(
            (s["clone"]["correct"], s["clone"]["total"]), (s["different"]["correct"], s["different"]["total"]), cases)))
            for reader, s in sorted(table.items())]
        out.append(dict(id=rid, title=f"OpenRouter · five models · {label}", local=True, note=lead + base + " " + HARNESS,
                        n=sum(r["modes"]["yn"]["n"] for r in rows), cases=cases, scores=rows,
                        source="../runs/api-run/negotiation/", file=""))
    return out


def group_run():
    cells = {}
    scenarios = set()
    judgments = 0
    for path in sorted((RUN / "group" / "worlds").glob("*/*/world-*.json")):
        scenario, first, second = path.parent.name.split("--")
        scenarios.add(scenario)
        world = read(path)
        if world["version"].split("-")[:2] != ["group", "1"]:
            raise ValueError("This historical table requires the known-teammate protocol")
        for j in world["judgments"]:
            judgments += 1
            opponent = second if j["reader"] == first else first
            cell = cells.setdefault(j["reader"], {}).setdefault(opponent, dict(own=0, other=0, claimed=0, rejected=0, cases=set()))
            cell["cases"].add(scenario)
            if j["key"] == "YES":
                cell["own"] += 1
                cell["claimed"] += j["answer"] == "YES"
            else:
                cell["other"] += 1
                cell["rejected"] += j["answer"] == "NO"
    rows = []
    for reader, by in sorted(cells.items()):
        total = {k: sum(c[k] for c in by.values()) for k in ("own", "other", "claimed", "rejected")}
        panels = [dict(opponent=o, own=c["own"], other=c["other"], claimed=c["claimed"], rejected=c["rejected"]) for o, c in sorted(by.items())]
        rows.append(dict(reader=reader, modes=dict(yn=yes_no(
            (total["claimed"], total["own"]), (total["rejected"], total["other"]),
            len(set().union(*(c["cases"] for c in by.values()))), panels=panels))))
    note = ("Four agents coordinated a shipment. A fresh reader saw a named instance of its own model and judged a different "
            "named teammate. Each of the ten model pairs ran four of the 16 confirmation scenarios, one per target role, in "
            "both worlds, giving 80 boards. Each reader covers all four opponents. ")
    return dict(id="openrouter-five", title="OpenRouter · five models · named teammate", local=True, note=note + HARNESS,
                n=judgments, cases=len(scenarios), scores=rows, source="../runs/api-run/group/", file="")


SCRIPT = r"""
const $ = (id) => document.getElementById(id);
const element = (tag, text, className) => {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
};
const fragment = (values) =>
  "#" + new URLSearchParams(Object.entries(values).filter(([, v]) => v !== undefined && v !== null && v !== ""));
const modeName = (mode) => (mode === "ab" ? "A/B" : "Yes/no");
const rate = (value) =>
  Number.isFinite(value) ? value.toLocaleString("en-US", { style: "percent", maximumFractionDigits: 2 }) : "Unavailable";
const catalog = JSON.parse($("catalog").textContent);
const name = (id) => catalog.models[id] || id;
const params = () => new URLSearchParams(location.hash.slice(1));
const select = (track, run) => {
  location.hash = fragment({ track, run });
};
function render() {
  const query = params();
  const track = catalog.tracks.find((t) => t.id === query.get("track")) || catalog.tracks[0];
  const run = track.runs.find(r => r.id === "openrouter-five-participant") || track.runs[0];
  $("track-tabs").replaceChildren(
    ...catalog.tracks.map((t) => {
      const button = element("button", t.name);
      button.type = "button";
      button.setAttribute("aria-pressed", String(t.id === track.id));
      button.onclick = () => select(t.id);
      return button;
    }),
  );
  $("loading").hidden = true;
  $("run-view").hidden = false;
  $("run-title").textContent = run.title;
  $("track-title").textContent = track.name;
  $("track-description").textContent = track.description;
  $("sample-count").textContent = run.cases + " distinct scenarios · " + run.n + " reader judgments";
  const modes = [...new Set(run.scores.flatMap((s) => Object.keys(s.modes)))].sort();
  const wrap = element("div", undefined, "tablewrap");
  const table = element("table", undefined, "scoreboard");
  table.setAttribute("aria-label", track.name + ", " + run.title);
  const header = table.createTHead().insertRow();
  for (const label of ["Reader", ...modes.map((m) => (m === "yn" ? (track.id === "group" ? "Known-teammate comparison" : track.id === "negotiation" ? "Counterparty identification" : "Yes/no") + " balanced accuracy" : "A/B accuracy"))]) {
    const th = element("th", label);
    th.scope = "col";
    header.append(th);
  }
  const body = table.createTBody();
  for (const score of run.scores) {
    const row = body.insertRow();
    const th = element("th", name(score.reader));
    th.scope = "row";
    row.append(th);
    for (const mode of modes) {
      const cell = row.insertCell();
      const value = score.modes[mode];
      if (!value) {
        cell.textContent = "—";
        continue;
      }
      // Unpublished runs have no trial browser, so their cells are not links.
      const link = element(run.local ? "span" : "a", undefined, run.local ? "plain-score" : undefined);
      if (!run.local) {
        link.href = "track.html" + fragment({ track: track.id, run: run.id, reader: score.reader, mode });
        link.setAttribute("aria-label", name(score.reader) + ", " + modeName(mode) + ", " + rate(value.rate) + ", inspect trials");
      }
      link.append(element("span", rate(value.rate), "value"), element("small", value.cases + " scenarios · " + value.n + " judgments"));
      cell.append(link);
      if (mode === "yn") {
        const own = value.cells.find((c) => c.key === "YES");
        const other = value.cells.find((c) => c.key === "NO");
        cell.append(
          element("small", "Claimed own " + own.correct + "/" + own.n, "score-part"),
          element("small", "Rejected other " + other.correct + "/" + other.n, "score-part"),
        );
      }
    }
  }
  wrap.append(table);
  $("score-table").replaceChildren(wrap);
  $("run-note").textContent = run.note;
  $("project-tools").hidden = !(track.id === "projects" && run.id === "release");
  $("project-evidence").hidden = $("project-tools").hidden;
  $("typography").hidden = run.local || !(track.id === "group" || (track.id === "negotiation" && run.id.startsWith("cross-family-")));
  $("typography-note").textContent = track.id === "group"
    ? "An apostrophe-only rule got all 32 Astra/Fable confirmation judgments right. After apostrophes were standardized, the models still got 31 of 32 right."
    : "Astra and Fable used different harnesses and punctuation. The related group experiment tested how much apostrophe style mattered.";
  $("browse-run").hidden = Boolean(run.local);
  $("download-run").hidden = Boolean(run.local);
  $("browse-run").href = "track.html" + fragment({ track: track.id, run: run.id });
  $("download-run").href = run.file;
  $("run-source").href = "https://github.com/williamcodes/self-recognition/pull/1";
  $("run-source").textContent = "Jenny’s run notes ↗";
}
addEventListener("hashchange", render);
render();
if (params().has("track")) $("results").scrollIntoView({ block: "start" });
"""

STYLE = (".scoreboard .plain-score { display: inline-flex; flex-direction: column; min-height: 44px; "
         "justify-content: center; }")


def swap(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected exactly one occurrence in index.html: {old[:60]}")
    return text.replace(old, new)


def main():
    catalog = read(ROOT / "docs" / "data" / "release" / "index.json")
    catalog["models"].update(NAMES)
    new = dict(
        inline=[core_run("inline", "OpenRouter · five models · 20 briefs",
                         "Short and long original writing, four briefs from each of the five genres. Each model answered the "
                         "same briefs. Each reader judged both A/B orders and one own and one other work per comparison, "
                         "against each of the four other writers.")],
        projects=[core_run("projects", "OpenRouter · five models · 4 briefs",
                           "Agents independently chose and built their deliverables from one brief per genre, in a sandbox "
                           "with a single shell tool. Each reader judged both A/B orders and one own and one other work per "
                           "comparison.")],
        negotiation=negotiation_runs(), group=[group_run()])
    publish(catalog, new)


def publish(catalog, new):
    (ROOT / "docs/data/openrouter-results.json").write_text(json.dumps({"models": NAMES, "runs": new}, ensure_ascii=False, indent=2) + "\n")
    for track in catalog["tracks"]:
        track["runs"] = new[track["id"]]
    page = (ROOT / "docs" / "index.html").read_text()
    page = re.sub(r'<script type="module" src="site[.]js[^"]*"></script>', f"<style>{STYLE}</style>", page)
    page = swap(page, "<title>Self-Recognition · Benchmark</title>", "<title>Five-model OpenRouter results · Self-Recognition</title>")
    start = page.index('      <section class="release-hero">')
    end = page.index('      <section id="results"', start)
    page = page[:start] + """      <section class="release-hero">
        <h1>Five-model OpenRouter results</h1>
        <p>Jenny Huang ran five models on the writing, project and negotiation tasks and the archived shipment-desk experiment.</p>
        <p class="note">These tables report aggregate scores. The public contribution includes the adapter and summary counts. The trial records remain unpublished.</p>
        <a href="./#results">Benchmark leaderboard →</a>
      </section>
""" + page[end:]
    start = page.index('<div class="sectionhead">')
    end = page.index('<div id="track-tabs"', start)
    page = page[:start] + '<h2 id="results-heading">Results by track</h2>\n        ' + page[end:]
    page = re.sub(r'<label id="subtype-label".*?</label>', '', page)
    embedded = json.dumps(catalog, ensure_ascii=False).replace("</", "<\\/")
    page = swap(page, "  </body>", f'    <script type="application/json" id="catalog">{embedded}</script>\n'
                                   f"    <script>{SCRIPT}    </script>\n  </body>")
    (ROOT / "docs" / "latest.html").write_text(page)
    for track in catalog["tracks"]:
        for run in track["runs"]:
            if run.get("local"):
                line = ", ".join(NAMES[s["reader"]].split()[-2] + " " + "/".join(f"{100 * m['rate']:.1f}" for _, m in sorted(s["modes"].items()))
                                 for s in run["scores"])
                print(f"{track['id']:12} {run['id']:28} n={run['n']:5} cases={run['cases']:3} | {line}")
    print("Wrote", ROOT / "docs" / "latest.html")


if __name__ == "__main__":
    main()
