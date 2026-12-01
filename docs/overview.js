import { element, currentRuns, modeName, name, rate } from "./release-ui.js?v=sample";

const SVG = "http://www.w3.org/2000/svg";
const svg = (tag, attributes, text) => {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
};
const metric = (mode, track) => (mode === "yn" ? modeName(mode, track.id) + " balanced accuracy" : "A/B accuracy");

// One dot plot per track: a row per reader, sorted by the track's first measure.
function plot(catalog, track, run, tip, choose) {
  const modes = [...new Set(run.scores.flatMap((s) => Object.keys(s.modes)))].sort();
  const rows = [...run.scores].sort((a, b) => b.modes[modes[0]].rate - a.modes[modes[0]].rate);
  const width = 420, left = 138, right = 14, top = 6, step = 22, height = top + rows.length * step + 26;
  const x = (value) => left + value * (width - left - right);
  const card = element("article", undefined, "plot");
  const open = element("button", track.name, "plot-title");
  open.type = "button";
  open.onclick = () => choose(track.id);
  const heading = element("h3");
  heading.append(open);
  const legend = element("p", undefined, "plot-legend");
  modes.forEach((mode, i) => {
    const key = element("span");
    if (modes.length > 1) key.append(element("i", undefined, i ? "ring" : "dot"));
    key.append(metric(mode, track));
    legend.append(key);
  });
  const chart = svg("svg", { viewBox: "0 0 " + width + " " + height, role: "img" });
  chart.setAttribute("aria-label", track.name + ": " + modes.map((m) => metric(m, track)).join(" and ") + " for " + rows.length + " readers. The table below lists every value.");
  for (const tick of [0, 0.25, 0.5, 0.75, 1]) {
    chart.append(
      svg("line", { x1: x(tick), x2: x(tick), y1: top, y2: height - 22, class: tick === 0.5 ? "chance" : "grid" }),
      svg("text", { x: x(tick), y: height - 6, "text-anchor": "middle", class: "tick" }, tick === 0.5 ? "50% chance" : 100 * tick + "%"),
    );
  }
  rows.forEach((score, i) => {
    const y = top + i * step + step / 2;
    const row = svg("g", { class: "row", tabindex: 0 });
    const label = name(catalog, score.reader);
    const values = modes.map((m) => score.modes[m].rate);
    row.append(svg("rect", { x: 0, y: y - step / 2, width, height: step, class: "hit" }), svg("text", { x: left - 10, y: y + 4, "text-anchor": "end", class: "reader" }, label));
    if (values.length > 1) row.append(svg("line", { x1: x(Math.min(...values)), x2: x(Math.max(...values)), y1: y, y2: y, class: "span" }));
    values.forEach((value, j) => row.append(svg("circle", { cx: x(value), cy: y, r: j ? 4 : 5, class: j ? "ring" : "dot" })));
    const show = () => {
      tip.replaceChildren(element("strong", label), ...modes.map((m, j) => element("span", metric(m, track) + " · " + rate(values[j]))));
      tip.hidden = false;
      const box = row.getBoundingClientRect(), frame = tip.offsetParent.getBoundingClientRect();
      tip.style.top = box.bottom - frame.top + 4 + "px";
      tip.style.left = Math.max(0, Math.min(box.left - frame.left + (box.width * left) / width, frame.width - tip.offsetWidth)) + "px";
    };
    const hide = () => { tip.hidden = true; };
    row.addEventListener("pointerenter", show);
    row.addEventListener("pointerleave", hide);
    row.addEventListener("focus", show);
    row.addEventListener("blur", hide);
    chart.append(row);
  });
  card.append(heading, legend, chart);
  return card;
}

export function overview(container, catalog, aggregates, tracks, choose) {
  const tip = element("div", undefined, "plot-tip");
  tip.hidden = true;
  tip.setAttribute("role", "status");
  container.replaceChildren(
    ...tracks.map((track) => {
      const id = currentRuns[track.id].score;
      const run = track.runs.find((r) => r.id === id) || aggregates.runs[track.id].find((r) => r.id === id);
      return plot(catalog, track, run, tip, choose);
    }),
    tip,
  );
}
