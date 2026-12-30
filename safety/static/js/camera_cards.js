// The dashboard's camera cards, like the Airport dashboard: one wide card per camera,
// with a block for each check it runs. Each block lists today's alerts by label.
import { clock, el, labelText } from "./dom.js";

const CHECKS = {
  fire: { name: "Fire & smoke", kinds: ["fire"], clear: "No fire or smoke today." },
  ppe: {
    name: "PPE & restricted areas",
    kinds: ["ppe", "zone"],
    clear: "No PPE or restricted area alerts today.",
  },
  forklift: { name: "Forklift near-misses", kinds: ["forklift"], clear: "No near-misses today." },
  exit: { name: "Blocked exits", kinds: ["exit"], clear: "No blocked exits today." },
};
const TYPE_NAMES = { file: "Recorded", rtsp: "Live" };

export function showCameraPanels(cameras) {
  document.getElementById("camera-panels-empty").hidden = cameras.length > 0;
  // Cameras with alerts waiting for a review come first.
  const sorted = [...cameras].sort((a, b) => (b.waiting > 0) - (a.waiting > 0));
  document.getElementById("camera-panels").replaceChildren(...sorted.map(makePanel));
}

function makePanel(camera) {
  const panel = el("article", "camera-panel");
  panel.classList.toggle("has-alert", camera.waiting > 0);

  const top = el("div", "panel-top");
  top.append(el("h2", "", camera.name));
  top.append(el("span", `kind ${camera.type}`, TYPE_NAMES[camera.type]));
  top.append(el("span", "kind", camera.area));
  panel.append(top);
  panel.append(el("p", "muted", aboutText(camera)));

  const blocks = el("div", "blocks");
  for (const check of camera.checks) {
    blocks.append(makeBlock(check, camera.labels));
  }
  panel.append(blocks);
  return panel;
}

// "3 alerts today, 1 waiting for a review. Numbers cover today, from midnight."
function aboutText(camera) {
  const total = camera.today.all;
  if (total === 0) return "No alerts today. Numbers cover today, from midnight.";
  const waiting = camera.waiting === 0 ? "all reviewed" : `${camera.waiting} waiting for a review`;
  return `${alertsText(total)} today, ${waiting}. Numbers cover today, from midnight.`;
}

function makeBlock(check, labels) {
  const block = el("section", "block");
  const top = el("div", "block-top");
  const link = el("a", "", "Open");
  link.href = `#${check}`;
  top.append(el("h3", "", CHECKS[check].name), link);

  const list = el("ul", "zone-rows");
  list.append(...rowsFor(check, labels.filter((row) => CHECKS[check].kinds.includes(row.kind))));
  block.append(top, list);
  return block;
}

// The rows of one block. Fire always shows its two labels. Near-misses are one row, because
// every distance is its own label. The others show one row for each label seen today.
function rowsFor(check, labels) {
  if (check === "fire") {
    const rowsOf = (name) => labels.filter((row) => row.label === name);
    return ["fire", "smoke"].map((name) => labelRow(name, rowsOf(name)));
  }
  if (check === "forklift") {
    return [labelRow("near-misses", labels)];
  }
  if (labels.length === 0) {
    return [makeRow("All clear", "0 alerts", CHECKS[check].clear, false)];
  }
  return labels.map((row) => labelRow(row.label, [row]));
}

// One row for some of today's labels added up, e.g. every "smoke" alert.
function labelRow(name, rows) {
  const count = rows.reduce((sum, row) => sum + row.count, 0);
  if (count === 0) return makeRow(labelText(name), "0 alerts", "None today.", false);
  const last = rows.reduce((newest, row) => (row.latest > newest.latest ? row : newest));
  const lastText = rows.length > 1 ? `${labelText(last.label)}, at` : "at";
  const when = `Last one ${lastText} ${timeOf(last.latest)}.`;
  return makeRow(labelText(name), alertsText(count), when, true);
}

// A name and a big value on one line, a short explanation under them.
function makeRow(name, value, detail, alert) {
  const row = el("li", alert ? "alert" : "");
  row.append(el("span", "", name), el("b", "", value), el("small", "", detail));
  return row;
}

function timeOf(isoTime) {
  return clock(new Date(isoTime));
}

function alertsText(count) {
  return count === 1 ? "1 alert" : `${count} alerts`;
}
