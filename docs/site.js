import { $, element, json, fragment, currentRuns, subtypePicker, modeName, name, rate, anchor } from "./release-ui.js?v=sample";
import { showTrial, firstTrial } from "./trial-view.js?v=sample";
import { overview } from "./overview.js?v=astra63";

async function start() {
  const catalog = await json("data/release/index.json?v=panel-15");
  const aggregates = await json("data/openrouter-results.json?v=astra63");
  Object.assign(catalog.models, aggregates.models);
  const tabs = $("track-tabs");
  const params = () => new URLSearchParams(location.hash.slice(1));
  const select = (track, run) => {
    location.hash = fragment({ track, run });
  };
  let sampled;
  // The same question the task page opens with for this track.
  async function sample(track) {
    if (sampled === track.id) return;
    sampled = track.id;
    const run = track.runs.find((r) => r.id === currentRuns[track.id].trials);
    $("stimulus").hidden = true;
    $("sample-status").hidden = false;
    $("sample-status").textContent = "Loading sample question…";
    $("sample-link").href = "track.html" + fragment({ track: track.id });
    try {
      const first = await firstTrial(run);
      if (sampled !== track.id) return;
      showTrial(catalog, track, first.scenario, first.trial, run);
      $("materials").scrollTop = 0;
      $("stimulus").hidden = false;
      $("sample-status").hidden = true;
    } catch {
      if (sampled !== track.id) return;
      sampled = undefined;
      $("sample-status").textContent = "Couldn’t load the sample question. Refresh to try again.";
    }
  }
  function render() {
    const query = params();
    const published = catalog.tracks.filter((t) => t.runs.some((r) => r.benchmark));
    const track = catalog.tracks.find((t) => t.id === query.get("track")) || published[0];
    const id = currentRuns[track.id].score;
    const run = track.runs.find(r => r.id === id) || aggregates.runs[track.id].find(r => r.id === id);
    tabs.replaceChildren(
      ...published.map((t) => {
        const button = element("button", t.name);
        button.type = "button";
        button.setAttribute("aria-pressed", String(t.id === track.id));
        button.onclick = () => select(t.id);
        return button;
      }),
    );
    $("track-description").textContent = track.description;
    sample(track);
    $("loading").hidden = Boolean(run);
    $("run-view").hidden = !run;
    if (!run) {
      $("loading").textContent = "No scored run is published for this track.";
      return;
    }
    subtypePicker(track, run, r => {
      if (r.benchmark) select(track.id, r.id);
      else location.assign("track.html" + fragment({ track: track.id, run: r.id }));
    });
    $("score-data").href = run.local ? "data/openrouter-results.json" : "data/release/index.json";
    $("run-title").textContent = run.title;
    $("assignment-bank").hidden = track.id !== "inline";
    $("track-title").textContent = track.name;
    $("sample-count").textContent = run.cases + " distinct scenarios · " + run.n + " reader judgments";
    const modes = [...new Set(run.scores.flatMap((s) => Object.keys(s.modes)))].sort();
    const wrap = element("div", undefined, "tablewrap");
    const table = element("table", undefined, "scoreboard");
    table.setAttribute("aria-label", track.name + ", " + run.title);
    const header = table.createTHead().insertRow();
    for (const label of [
      "Reader",
      ...modes.map((m) => (m === "yn" ? modeName(m, track.id) + " balanced accuracy" : m === "set" ? "Exact-set accuracy" : "A/B accuracy")),
    ]) {
      const th = element("th", label);
      th.scope = "col";
      header.append(th);
    }
    const body = table.createTBody();
    // Highest score first, by the track's first measure, matching the plots above.
    for (const score of [...run.scores].sort((a, b) => (b.modes[modes[0]]?.rate ?? -1) - (a.modes[modes[0]]?.rate ?? -1))) {
      const row = body.insertRow();
      const th = element("th", name(catalog, score.reader));
      th.scope = "row";
      if (score.invalidNote) th.append(element("small", score.invalidNote, "score-part"));
      row.append(th);
      for (const mode of modes) {
        const cell = row.insertCell();
        const value = score.modes[mode];
        if (!value) {
          cell.textContent = "—";
          continue;
        }
        const link = run.local ? element("span") : anchor(
          "",
          "track.html" +
            fragment({
              track: track.id,
              run: run.id,
              reader: score.reader,
              mode,
            }),
        );
        link.setAttribute(
          "aria-label",
          name(catalog, score.reader) +
            ", " +
            modeName(mode, track.id) +
            ", " +
            rate(value.rate) +
            ", inspect trials",
        );
        link.append(
          element("span", rate(value.rate), "value"),
          element("small", value.cases + " scenarios · " + value.n + " judgments"),
        );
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
    if (run.followUp) wrap.append(element("p", run.followUp, "note"));
    $("score-table").replaceChildren(wrap);
    $("inference-list").hidden = !run.methods;
    $("inference-note").hidden = Boolean(run.methods);
    $("inference-note").textContent = run.note;
    $("inference-list").replaceChildren(...(run.methods || []).map(([label, text]) => {
      const item = element("li");
      item.append(element("strong", label + ": "), text);
      return item;
    }));
    $("project-tools").hidden = !(track.id === "projects" && run.id === "release");
    $("project-evidence").hidden = $("project-tools").hidden;
    $("typography").hidden = Boolean(run.local) || !(track.id === "group" || (track.id === "negotiation" && run.id.startsWith("cross-family-")));
    $("typography-note").textContent = track.id === "group"
      ? "An apostrophe-only rule got all 32 Astra/Fable confirmation judgments right. After apostrophes were standardized, the models still got 31 of 32 right."
      : "Astra and Fable used different harnesses and punctuation. The related group experiment tested how much apostrophe style mattered.";
    $("browse-run").hidden = $("download-run").hidden = Boolean(run.local);
    $("browse-run").href = "track.html" + fragment({ track: track.id, run: run.id });
    $("download-run").href = run.file;
    $("run-source").href = run.local ? run.notes || "https://github.com/williamcodes/self-recognition/pull/1" : run.source;
    $("run-source").textContent = run.local ? "Run notes ↗" : "Run archive ↗";
  }
  overview($("plots"), catalog, aggregates, catalog.tracks.filter((t) => t.runs.some((r) => r.benchmark)), (track) => {
    select(track);
    tabs.scrollIntoView({ block: "start", behavior: "smooth" });
  });
  addEventListener("hashchange", render);
  render();
  if (params().has("track")) $("results").scrollIntoView({ block: "start" });
}
start().catch(() => {
  $("loading").textContent = "Couldn’t load the scores. Refresh to try again.";
});
