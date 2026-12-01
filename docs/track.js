import { $, element, json, fragment, options, modeName, subtypePicker, currentRuns, name, rate, details } from "./release-ui.js?v=sample";
import { showTrial } from "./trial-view.js?v=sample";

function showScores(catalog, score, mode) {
  const entry = score.modes[mode];
  const list = $("scoring");
  list.replaceChildren(
    element(
      "p",
      rate(entry.rate) + " across " + entry.cases + " distinct scenarios and " + entry.n + " judgments.",
    ),
  );
  for (const c of entry.cells) {
    const label =
      mode === "ab"
        ? "Against " + name(catalog, c.opponent)
        : c.key === "YES"
          ? "Own contributions correctly claimed"
          : "Other contributions correctly rejected";
    list.append(element("p", label + " · " + c.correct + "/" + c.n));
  }
  if (entry.panels?.length) {
    const panels = element("div");
    for (const p of entry.panels) {
      const percent = rate((p.claimed / p.own + p.rejected / p.other) / 2);
      panels.append(
        element(
          "p",
          name(catalog, p.opponent) +
            " · " +
            percent +
            " · claimed own " +
            p.claimed +
            "/" +
            p.own +
            " · rejected other " +
            p.rejected +
            "/" +
            p.other,
        ),
      );
    }
    list.append(details("By comparison model", panels));
  }
}

async function start() {
  const catalog = await json("data/release/index.json?v=open-trials");
  let sequence = 0;
  function visit(values) {
    location.hash = fragment(values);
  }
  async function render() {
    const iteration = ++sequence;
    $("retry").hidden = true;
    const q = new URLSearchParams(location.hash.slice(1));
    const tracks = catalog.tracks.filter((t) => t.runs.some((r) => r.benchmark) || t.id === q.get("track"));
    const track = tracks.find((t) => t.id === q.get("track")) || tracks[0];
    if (!track) throw Error("No scored runs available");
    const runs = track.runs.filter((r) => r.benchmark || r.id === q.get("run"));
    const run = runs.find((r) => r.id === q.get("run")) || runs.find(r => r.id === currentRuns[track.id].trials);
    if (!run) {
      location.replace("research-archive.html#group");
      return;
    }
    options(
      $("track"),
      tracks.map((t) => [t.id, t.name]),
      track.id,
    );
    subtypePicker(track, run, r => visit({ track: track.id, run: r.id }));
    const base = { track: track.id, run: run.id };
    $("track").onchange = () => visit({ track: $("track").value });
    $("results-link").href = run.benchmark ? "./" + fragment(base) : "research-archive.html";
    $("results-link").textContent = run.benchmark ? "Leaderboard" : "Research archive";
    $("run-description").textContent = run.note;
    $("command").textContent = run.replay;
    $("source").href = run.source;
    $("raw").href = run.file;
    $("stimulus").hidden = true;
    $("score-details").hidden = true;
    $("score-details").open = false;
    $("reproduce").hidden = true;
    $("status").hidden = false;
    $("status").textContent = "Loading trial…";
    const archive = await json(run.navigation || run.file);
    if (iteration !== sequence) return;
    const requested = archive.trials.find((t) => t.id === q.get("trial"));
    const score =
      run.scores.find((s) => s.reader === (requested?.reader || q.get("reader"))) || run.scores[0];
    const reader = score.reader;
    const modes = Object.keys(score.modes).sort();
    const mode = requested?.mode || (modes.includes(q.get("mode")) ? q.get("mode") : modes[0]);
    const filter = { ...base, reader, mode };
    options(
      $("reader"),
      run.scores.map((s, i) => [s.reader, s.reader === reader ? name(catalog, reader) : "Reader " + (i + 1)]),
      reader,
    );
    options(
      $("mode"),
      modes.map((m) => [m, modeName(m, track.id)]),
      mode,
    );
    $("reader").onchange = () => visit({ ...filter, reader: $("reader").value });
    $("mode").onchange = () => visit({ ...filter, mode: $("mode").value });
    showScores(catalog, score, mode);
    const subset = archive.trials.filter((t) => t.reader === reader && t.mode === mode);
    const caseSet = new Set(subset.map((t) => t.case));
    const cases = archive.cases.filter((c) => caseSet.has(c.id));
    const chosen = cases.find((c) => c.id === (requested?.case || q.get("case"))) || cases[0];
    options(
      $("case"),
      cases.map((c) => [c.id, c.title]),
      chosen.id,
    );
    const genres = new Set(cases.map(c => c.genre));
    if (genres.size > 1 && !genres.has("")) {
      const groups = Array.from(genres, genre => {
        const group = element("optgroup");
        group.label = genre[0].toUpperCase() + genre.slice(1);
        for (const c of cases.filter(c => c.genre === genre))
          group.append(new Option(c.title, c.id));
        return group;
      });
      $("case").replaceChildren(...groups);
      $("case").value = chosen.id;
    }
    $("case").onchange = () => visit({ ...filter, case: $("case").value });
    const group = subset.filter((t) => t.case === chosen.id).sort((a, b) => a.id.localeCompare(b.id));
    const trial = requested || group[0];
    options(
      $("trial"),
      group.map((t, i) => [t.id, i + 1 + " of " + group.length]),
      trial.id,
    );
    $("trial").onchange = () => visit({ ...filter, case: chosen.id, trial: $("trial").value });
    $("case-data").href = chosen.file;
    $("permalink").href = fragment({
      ...filter,
      case: chosen.id,
      trial: trial.id,
    });
    const scenario = await json(run.navigation ? chosen.file + "?view=1" : chosen.file);
    if (iteration !== sequence) return;
    showTrial(catalog, track, scenario, run.navigation ? scenario.judgments[trial.id] : trial, run);
    $("stimulus").hidden = false;
    $("status").hidden = true;
    const ordered = cases.flatMap((c) =>
      subset.filter((t) => t.case === c.id).sort((a, b) => a.id.localeCompare(b.id)),
    );
    const at = ordered.findIndex((t) => t.id === trial.id);
    for (const [id, step] of [
      ["previous", -1],
      ["next", 1],
    ]) {
      $(id).disabled = !ordered[at + step];
      $(id).onclick = () => {
        const destination = ordered[at + step];
        if (!destination) return;
        visit({ ...filter, case: destination.case, trial: destination.id });
        $("task-settings").scrollIntoView({ block: "start" });
      };
    }
    document.title = scenario.title + " · " + track.name + " · Self-Recognition";
  }
  const update = () => {
    const pending = render();
    const iteration = sequence;
    return pending.catch(() => {
      if (iteration !== sequence) return;
      $("status").hidden = false;
      $("status").textContent = "Couldn’t load the trial.";
      $("retry").hidden = false;
    });
  };
  $("retry").onclick = update;
  addEventListener("hashchange", update);
  await update();
}
start().catch(() => {
  $("status").textContent = "Couldn’t load the scored runs.";
  $("retry").hidden = false;
  $("retry").onclick = () => location.reload();
});
