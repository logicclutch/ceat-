// The right side of a replay: one card for fire and one for smoke.
// Each card has a big number, a chart over the video's time and the alert rule.
// The numbers follow the fire check's own rules, sent in fire.json.

import { el } from "./dom.js";

const ALERT_LABELS = ["fire", "smoke"];
const NAMES = { fire: "Fire", smoke: "Smoke" };
const SVG = "http://www.w3.org/2000/svg";
// The chart's drawing area, in its own units. The page stretches it to fit.
const CHART = { width: 300, height: 110, left: 22, right: 8, top: 8, bottom: 22 };
const PLOT_WIDTH = CHART.width - CHART.left - CHART.right;
const PLOT_HEIGHT = CHART.height - CHART.top - CHART.bottom;

// The cards on each open panel, so updatePanel can find them.
const panels = new WeakMap();

// found is fire.json. Without it, the panel shows only the note.
export function showPanel(holder, found, note = "") {
  const cards = holder.querySelector(".panel-cards");
  holder.querySelector(".panel-help").hidden = !found;
  if (!found) {
    panels.delete(holder);
    cards.replaceChildren(el("p", "panel-note", note));
    return;
  }
  const moments = checkMoments(found.looks, found.rules.checks_per_second);
  const shown = ALERT_LABELS.map((label) => {
    const points = labelPoints(moments, label, found.rules);
    return { points, ...makeCard(holder, label, points, found) };
  });
  panels.set(holder, shown);
  cards.replaceChildren(...shown.map((each) => each.card));
}

// Show the numbers at this moment of the video.
export function updatePanel(holder, time, seconds) {
  for (const { card, points, number, state, nowLine } of panels.get(holder) || []) {
    const point = points.findLast((each) => each.time <= time) || points[0];
    number.textContent = point.hits;
    state.textContent = point.met ? `${card.dataset.name} alert` : "Clear";
    card.classList.toggle("is-alert", point.met);
    const x = String(timeX(time, seconds));
    nowLine.setAttribute("x1", x);
    nowLine.setAttribute("x2", x);
  }
}

// The moments the check looks: the first look at or after each 1 / checks_per_second.
// These are the same steps as find_alerts in replay.py.
function checkMoments(looks, perSecond) {
  const gap = 1 / perSecond;
  const moments = [];
  let nextCheck = 0;
  for (const look of looks) {
    if (look.time + 1e-6 < nextCheck) continue;
    nextCheck += gap;
    moments.push(look);
  }
  return moments;
}

// For each moment: how many of the recent checks saw the label, and whether
// the rule is met (seen often enough, and seen now). These are rules 1 and 2
// in fire_rules.py. Rules 3 and 4 only decide if an alert is sent.
function labelPoints(moments, label, rules) {
  const seen = moments.map((look) => look.boxes.some((box) => box.label === label));
  return moments.map((look, i) => {
    const recent = seen.slice(Math.max(0, i - rules.window + 1), i + 1);
    const hits = recent.filter(Boolean).length;
    return { time: look.time, hits, met: seen[i] && hits >= rules.needed_hits };
  });
}

function makeCard(holder, label, points, found) {
  const { rules, seconds } = found;
  const card = el("article", "label-card");
  card.dataset.label = label;
  card.dataset.name = NAMES[label];

  const number = el("span", "big-number", "0");
  const state = el("strong", "big-state", "Clear");
  const words = el("span", "big-words");
  words.append(el("span", "", `of the last ${rules.window} checks saw ${label}`), state);
  const big = el("div", "big");
  big.append(number, words);

  const chart = drawChart(points, seconds, rules);
  chart.addEventListener("click", (event) => jump(holder, chart, event, seconds));

  const alertTime = timeOnAlert(points, rules.checks_per_second);
  chart.setAttribute("aria-label",
    `${NAMES[label]} was seen often enough to alert for ${alertTime} of ${seconds} seconds.`);

  const rows = el("dl", "card-rows");
  addRow(rows, "Alert rule", ruleText(label, rules));
  addRow(rows, "Alerts sent", alertsText(found.alerts, label));
  addRow(rows, "Time on alert", `${alertTime} s`);

  card.append(el("h3", "", NAMES[label]), big, chart, rows);
  return { card, number, state, nowLine: chart.querySelector(".now-line") };
}

function ruleText(label, rules) {
  const seen = `Seen in ${rules.needed_hits} of ${rules.window} checks`;
  return label === "smoke" ? `${seen}, not shrinking` : seen;
}

function alertsText(alerts, label) {
  const times = alerts.filter((alert) => alert.label === label).map((alert) => alert.time);
  if (times.length === 0) return "None";
  return `${times.length}, first at ${times[0]} s`;
}

function timeOnAlert(points, perSecond) {
  return (points.filter((point) => point.met).length / perSecond).toFixed(1);
}

function addRow(list, name, value) {
  list.append(el("dt", "", name), el("dd", "", value));
}

// A step line of the hits over time. Shaded where the rule is met, a dashed
// line at the hits needed, and a line that moves with the video.
function drawChart(points, seconds, rules) {
  const chart = svg("svg", { class: "time-chart", viewBox: `0 0 ${CHART.width} ${CHART.height}`,
    role: "img" });
  const hitsY = (hits) => CHART.top + (1 - hits / rules.window) * PLOT_HEIGHT;
  const bottom = CHART.top + PLOT_HEIGHT;

  // Each shaded part reaches the next moment, so a run of them has no gaps.
  points.forEach((point, i) => {
    if (!point.met) return;
    const next = i + 1 < points.length ? points[i + 1].time : seconds;
    const x = timeX(point.time, seconds);
    chart.append(svg("rect", { class: "met", x, y: CHART.top, width: timeX(next, seconds) - x,
      height: PLOT_HEIGHT }));
  });
  const needed = hitsY(rules.needed_hits);
  chart.append(
    svg("line", { class: "axis", x1: CHART.left, x2: CHART.width - CHART.right, y1: bottom,
      y2: bottom }),
    svg("line", { class: "needed", x1: CHART.left, x2: CHART.width - CHART.right, y1: needed,
      y2: needed }),
    svg("path", { class: "hits", d: stepPath(points, seconds, hitsY) }),
    svg("line", { class: "now-line", x1: CHART.left, x2: CHART.left, y1: CHART.top, y2: bottom }),
    text(CHART.left - 6, bottom + 3, "0", "end"),
    text(CHART.left - 6, needed + 3, String(rules.needed_hits), "end"),
    text(CHART.left, CHART.height - 4, "0 s", "start"),
    text(CHART.width - CHART.right, CHART.height - 4, `${seconds.toFixed(1)} s`, "end"),
  );
  return chart;
}

function stepPath(points, seconds, hitsY) {
  let path = `M ${timeX(0, seconds)} ${hitsY(points[0].hits)}`;
  for (const point of points) {
    path += ` H ${timeX(point.time, seconds)} V ${hitsY(point.hits)}`;
  }
  return `${path} H ${timeX(seconds, seconds)}`;
}

function timeX(time, seconds) {
  return CHART.left + (Math.min(time, seconds) / seconds) * PLOT_WIDTH;
}

// A click on a chart moves the video to that moment.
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
