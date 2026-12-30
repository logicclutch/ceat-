// What the model saw in a recorded video, second by second. Two parts:
//   - a chart under the video, one line for each thing counted, with a line
//     that moves with the video. A click on it jumps there.
//   - "right now" numbers in the card beside the video (not on the fire page,
//     which has its own cards).
// Everything is worked out from the same looks the boxes are drawn from.

import { el, kindColour } from "./dom.js";

const SVG = "http://www.w3.org/2000/svg";
const CHART = { width: 640, height: 190, left: 34, right: 12, top: 12, bottom: 26 };
const PLOT_WIDTH = CHART.width - CHART.left - CHART.right;
const PLOT_HEIGHT = CHART.height - CHART.top - CHART.bottom;
// People are CEAT blue and smoke is grey. Kinds of alert use kindColour, as everywhere else.
const PEOPLE = "#1f6fd1";
const SMOKE = "#8a95a5";
// Colours for exit zones, one after another.
const ZONE_COLOURS = ["#c23a7c", "#1f6fd1", "#0e8fa3", "#e3a008", "#7b5cd6"];

// The open timeline of each replay holder, so updateTimeline can find it.
const timelines = new WeakMap();

// What each page counts. `value(look)` gives a number, or null when unknown.
// `problem` lines are the ones that matter: their "right now" number turns red.
function linesFor(check, found) {
  const count = (test) => (look) => look.boxes.filter(test).length;
  const best = (label) => (look) => Math.max(0, ...look.boxes
    .filter((box) => box.label === label).map((box) => box.score));
  if (check === "fire") {
    return { percent: true, unit: "How sure the model is", lines: [
      { name: "Fire", colour: kindColour("fire"), value: best("fire"), problem: true },
      { name: "Smoke", colour: SMOKE, value: best("smoke"), problem: true },
    ] };
  }
  if (check === "ppe") {
    return { percent: false, unit: "People", lines: [
      { name: "People in view", colour: PEOPLE, value: count(isPerson) },
      { name: "Missing PPE", colour: kindColour("ppe"), problem: true,
        value: count((box) => Array.isArray(box.missing) && box.missing.length > 0) },
      { name: "In a restricted area", colour: kindColour("zone"), problem: true,
        value: count((box) => Array.isArray(box.zones) && box.zones.length > 0) },
    ] };
  }
  if (check === "forklift") {
    return { percent: false, unit: "Count", lines: [
      { name: "Forklifts", colour: kindColour("forklift"),
        value: count((box) => box.label === "forklift") },
      { name: "People on foot", colour: PEOPLE,
        value: count((box) => isPerson(box) && !box.driver) },
      { name: "Near a forklift", colour: kindColour("fire"), problem: true,
        value: count((box) => isPerson(box) && box.near) },
    ] };
  }
  // Exit: how much of each zone changed from the clear photo. null while people hide it.
  const zones = (found.looks.find((look) => look.zones) || { zones: [] }).zones;
  return { percent: true, unit: "Part of the zone changed", lines: zones.map((zone, i) => ({
    name: zone.name, colour: ZONE_COLOURS[i % ZONE_COLOURS.length], problem: true,
    value: (look) => partOf(look, zone.name),
  })) };
}

function isPerson(box) {
  return box.label === "person";
}

function partOf(look, name) {
  const zone = (look.zones || []).find((each) => each.name === name);
  return zone ? zone.part : null;
}

// Show the chart and the numbers for this video, or hide them when there is nothing to show.
// `live` is true for a live camera: it has numbers but no timeline.
export function showTimeline(holder, check, found, live) {
  const card = holder.querySelector(".timeline-card");
  const tiles = holder.querySelector(".now-tiles");
  timelines.delete(holder);
  if (!found || found.problem || found.looks.length === 0) {
    card.hidden = true;
    tiles.replaceChildren();
    showSummary(holder, [], [], 0, false);
    return;
  }
  const { percent, unit, lines } = linesFor(check, found);
  const seconds = found.seconds || found.looks.at(-1).time || 1;
  const points = lines.map((line) => found.looks.map((look) => ({
    time: look.time, value: line.value(look),
  })));
  const top = percent ? 1 : Math.max(2, ...points.flat().map((point) => point.value || 0));

  const nowTiles = check === "fire" ? [] : lines.map((line) => makeTile(line));
  tiles.replaceChildren(...nowTiles.map((tile) => tile.element));
  showSummary(holder, check === "fire" || live ? [] : lines, points, seconds, percent);

  card.hidden = live;
  const chart = drawChart(lines, points, seconds, top, percent);
  chart.addEventListener("click", (event) => jump(holder, chart, event, seconds));
  card.querySelector(".timeline-unit").textContent = unit;
  card.querySelector(".timeline-legend").replaceChildren(...lines.map(legendItem));
  card.querySelector(".timeline-chart").replaceChildren(chart);
  timelines.set(holder, { points, seconds, percent, nowTiles, chart });
}

// Move the line on the chart and set the numbers for this moment of the video.
export function updateTimeline(holder, time) {
  const open = timelines.get(holder);
  if (!open) return;
  const x = String(timeX(time, open.seconds));
  const nowLine = open.chart.querySelector(".now-line");
  nowLine.setAttribute("x1", x);
  nowLine.setAttribute("x2", x);
  open.nowTiles.forEach((tile, i) => {
    const point = open.points[i].findLast((each) => each.time <= time) || open.points[i][0];
    tile.number.textContent = numberText(point.value, open.percent);
    tile.element.classList.toggle("is-bad", tile.problem && point.value > 0);
  });
}

// For each line: the most at one time, and for how long it was above zero.
function showSummary(holder, lines, points, seconds, percent) {
  const summary = holder.querySelector(".video-summary");
  summary.hidden = lines.length === 0;
  const rows = lines.flatMap((line, i) => {
    const values = points[i].map((point) => point.value || 0);
    const most = numberText(Math.max(0, ...values), percent);
    const shown = secondsAboveZero(points[i], seconds).toFixed(1);
    return [el("dt", "", line.name), el("dd", "", `most ${most} · seen ${shown} s`)];
  });
  summary.querySelector("dl").replaceChildren(...rows);
}

// How long the value was above zero. Each look lasts until the next one.
function secondsAboveZero(points, seconds) {
  let total = 0;
  points.forEach((point, i) => {
    const next = i + 1 < points.length ? points[i + 1].time : seconds;
    if (point.value > 0) total += next - point.time;
  });
  return total;
}

function makeTile(line) {
  const number = el("strong", "now-number", "0");
  const element = el("div", "now-tile");
  element.style.setProperty("--colour", line.colour);
  element.append(number, el("span", "now-name", line.name));
  return { element, number, problem: Boolean(line.problem) };
}

function numberText(value, percent) {
  if (value === null) return "–";
  return percent ? `${Math.round(value * 100)}%` : String(value);
}

function legendItem(line) {
  const item = el("li", "", line.name);
  item.style.setProperty("--colour", line.colour);
  return item;
}

// One line for each thing counted, the first one shaded under. Gaps where a
// value is unknown, e.g. an exit zone hidden by people.
function drawChart(lines, points, seconds, top, percent) {
  const chart = svg("svg", { class: "timeline-svg", viewBox: `0 0 ${CHART.width} ${CHART.height}`,
    role: "img", "aria-label": "What the model saw over the video" });
  const valueY = (value) => CHART.top + (1 - Math.min(value, top) / top) * PLOT_HEIGHT;
  const bottom = CHART.top + PLOT_HEIGHT;
  const right = CHART.width - CHART.right;

  for (const part of [0.5, 1]) {
    const y = CHART.top + (1 - part) * PLOT_HEIGHT;
    chart.append(svg("line", { class: "grid", x1: CHART.left, x2: right, y1: y, y2: y }));
  }
  chart.append(svg("line", { class: "axis", x1: CHART.left, x2: right, y1: bottom, y2: bottom }));
  if (lines.length > 0) {
    chart.append(svg("path", { class: "shade", fill: lines[0].colour,
      d: shadePath(points[0], seconds, valueY, bottom) }));
  }
  lines.forEach((line, i) => {
    chart.append(svg("path", { class: "line", stroke: line.colour,
      d: linePath(points[i], seconds, valueY) }));
  });
  const topText = percent ? "100%" : String(top);
  chart.append(
    svg("line", { class: "now-line", x1: CHART.left, x2: CHART.left, y1: CHART.top, y2: bottom }),
    text(CHART.left - 6, CHART.top + 4, topText, "end"),
    text(CHART.left - 6, bottom + 3, "0", "end"),
    text(CHART.left, CHART.height - 6, "0 s", "start"),
    text(right, CHART.height - 6, `${seconds.toFixed(1)} s`, "end"),
  );
  return chart;
}

// A step line: each value holds until the next look. Unknown values leave a gap.
function linePath(points, seconds, valueY) {
  let path = "";
  let drawing = false;
  points.forEach((point, i) => {
    const next = i + 1 < points.length ? points[i + 1].time : seconds;
    if (point.value === null) {
      drawing = false;
      return;
    }
    const y = valueY(point.value);
    path += drawing ? ` V ${y}` : ` M ${timeX(point.time, seconds)} ${y}`;
    path += ` H ${timeX(next, seconds)}`;
    drawing = true;
  });
  return path.trim() || "M 0 0";
}

function shadePath(points, seconds, valueY, bottom) {
  let path = `M ${timeX(0, seconds)} ${bottom}`;
  points.forEach((point, i) => {
    const next = i + 1 < points.length ? points[i + 1].time : seconds;
    const y = point.value === null ? bottom : valueY(point.value);
    path += ` L ${timeX(point.time, seconds)} ${y} H ${timeX(next, seconds)}`;
  });
  return `${path} V ${bottom} Z`;
}

function timeX(time, seconds) {
  return CHART.left + (Math.min(time, seconds) / seconds) * PLOT_WIDTH;
}

function jump(holder, chart, event, seconds) {
  const box = chart.getBoundingClientRect();
  const x = ((event.clientX - box.left) / box.width) * CHART.width;
  const part = Math.min(1, Math.max(0, (x - CHART.left) / PLOT_WIDTH));
  holder.querySelector("video").currentTime = part * seconds;
}

function svg(tag, attributes) {
  const element = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  return element;
}

function text(x, y, words, anchor) {
  const element = svg("text", { x, y, "text-anchor": anchor });
  element.textContent = words;
  return element;
}
