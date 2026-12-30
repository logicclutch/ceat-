// Check 5: trends over days, weeks, areas, types and shifts, a heatmap for each
// camera, and the audit report downloads.

import { drawChart } from "./charts.js";
import { clock, countTo, el, getJson, KIND_NAMES, kindColour } from "./dom.js";
import { showDayChart, showPareto, showShifts } from "./trend_charts.js";

const KINDS = ["fire", "ppe", "zone", "forklift", "exit"];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const page = document.getElementById("trends-page");
const areaChoice = document.getElementById("trend-area");
const confirmedChoice = document.getElementById("trend-confirmed");
const heatmap = document.getElementById("heatmap");
const heatmapMessage = document.getElementById("heatmap-message");

let days = 28;
let started = false;
let camera = null; // the camera whose heatmap is shown
// Goes up by one each refresh, so an older answer that arrives late is thrown away.
let lastRequest = 0;

export async function startTrends() {
  if (!started) {
    started = true;
    wireControls();
    await fillAreas();
  }
  refresh();
}

function wireControls() {
  for (const button of page.querySelectorAll("[data-days]")) {
    button.addEventListener("click", () => {
      days = Number(button.dataset.days);
      for (const other of page.querySelectorAll("[data-days]")) {
        other.setAttribute("aria-pressed", String(other === button));
      }
      refresh();
    });
  }
  areaChoice.addEventListener("change", () => {
    camera = null; // the camera may not be in the new area
    refresh();
  });
  confirmedChoice.addEventListener("change", refresh);
  heatmap.addEventListener("load", () => {
    heatmapMessage.hidden = true;
  });
  heatmap.addEventListener("error", () => {
    heatmap.hidden = true;
    showHeatmapMessage("Could not get a picture from this camera. Check that it is on.");
  });
  // A review in the photo pop-up changes the numbers.
  document.addEventListener("reviewed", () => {
    if (!page.hidden) refresh();
  });
}

async function fillAreas() {
  try {
    const cameras = (await getJson("/api/cameras")).data;
    const areas = [...new Set(cameras.map((each) => each.area))];
    for (const area of areas) {
      const option = el("option", "", area);
      option.value = area;
      areaChoice.append(option);
    }
  } catch {
    // The area list stays at "Whole plant". refresh() shows that the server is offline.
  }
}

function query() {
  const area = areaChoice.value ? `&area=${encodeURIComponent(areaChoice.value)}` : "";
  return `days=${days}${area}`;
}

async function refresh() {
  lastRequest += 1;
  const request = lastRequest;
  showDownloads();
  try {
    const confirmed = confirmedChoice.checked ? "&confirmed_only=true" : "";
    const { data } = await getJson(`/api/trends?${query()}${confirmed}`);
    if (request !== lastRequest) return;

    const { trends } = data;
    showTiles(trends, data.reviews);
    document.getElementById("day-scale-top").textContent =
      showDayChart(document.getElementById("day-chart"), trends.daily);
    document.getElementById("day-first").textContent = trends.first_day;
    document.getElementById("day-last").textContent = trends.last_day;
    showShifts(document.getElementById("shift-rows"), trends.by_shift);
    showTimeCharts(trends);
    showPareto(document.getElementById("pareto-areas"), trends.by_area);
    showPareto(document.getElementById("pareto-types"), trends.by_type);
    for (const list of page.querySelectorAll(".pareto")) {
      list.nextElementSibling.hidden = list.children.length > 0;
    }
    showHeatmapCameras(data.cameras);
    setStatus("live", `${trends.first_day} to ${trends.last_day}. Updated ${clock(new Date())}.`);
  } catch {
    if (request === lastRequest) setStatus("offline", "Offline. Could not load the trends.");
  }
}

function setStatus(state, text) {
  const line = document.getElementById("trends-status");
  line.dataset.state = state;
  line.textContent = text;
}

// Reports always count only confirmed events, so they do not use the tick box.
function showDownloads() {
  document.getElementById("report-excel").href = `/api/report.xlsx?${query()}`;
  document.getElementById("report-pdf").href = `/api/report.pdf?${query()}`;
}

function showTiles(trends, reviews) {
  countTo(document.getElementById("trend-total"), trends.total);
  const week = trends.week_on_week;
  const weekLine = document.getElementById("trend-week");
  weekLine.textContent = weekText(week);
  weekLine.dataset.direction = direction(week.this_week - week.last_week);

  countTo(document.getElementById("trend-to-review"), reviews.new);
  const falseAlarms = reviews.false_alarm;
  document.getElementById("trend-false").textContent =
    falseAlarms === 1 ? "1 false alarm left out" : `${falseAlarms} false alarms left out`;
}

function weekText(week) {
  if (week.change_percent === null) return `${week.this_week} in the last 7 days`;
  if (week.change_percent === 0) return "Last 7 days: same as the week before";
  const arrow = week.change_percent > 0 ? "↑" : "↓";
  return `${arrow} ${Math.abs(week.change_percent)}% vs the week before`;
}

function direction(change) {
  if (change > 0) return "up";
  if (change < 0) return "down";
  return "same";
}

// Heatmap

// When in the day, and on which day of the week, events happen over the period.
// It shows when more watching, or a talk at the start of a shift, would help most.
function showTimeCharts(trends) {
  drawChart(document.getElementById("chart-hours"), {
    id: "trend-hours",
    title: "Busiest hours of the day",
    note: "Every day of this period added up, hour by hour",
    labels: trends.by_hour.fire.map((_, hour) => `${String(hour).padStart(2, "0")}:00`),
    series: KINDS.map((kind) => ({ name: KIND_NAMES[kind], values: trends.by_hour[kind] })),
    colours: KINDS.map(kindColour),
    types: ["bars", "area", "line", "grid"],
    height: 260,
  });
  drawChart(document.getElementById("chart-weekdays"), {
    id: "trend-weekdays",
    title: "By day of the week",
    note: "Every week of this period added up",
    labels: WEEKDAYS,
    series: [{ name: "Events", values: trends.by_weekday }],
    types: ["bars", "rows", "line"],
    height: 260,
  });
}

// The busiest camera comes first, and is shown at once when none is picked yet.
function showHeatmapCameras(cameras) {
  const sorted = [...cameras].sort((a, b) => b.count - a.count);
  if (!sorted.some((each) => each.name === camera)) camera = null;
  if (camera === null && sorted.length > 0 && sorted[0].count > 0) camera = sorted[0].name;
  const items = sorted.map((each) => {
    const button = el("button", "camera-button");
    button.type = "button";
    button.setAttribute("aria-current", String(each.name === camera));
    const name = el("span", "camera-name", each.name);
    name.append(el("small", "", each.area));
    const count = each.count === 1 ? "1 event" : `${each.count} events`;
    button.append(name, el("span", "camera-count", count));
    button.addEventListener("click", () => showHeatmap(each.name, cameras));
    const item = el("li");
    item.append(button);
    return item;
  });
  document.getElementById("heatmap-cameras").replaceChildren(...items);
  if (camera) {
    loadHeatmap();
  } else {
    heatmap.hidden = true;
    showHeatmapMessage(cameras.length ? "Pick a camera to see where its events happened." :
      "No cameras in this area.");
  }
}

function showHeatmap(name, cameras) {
  camera = name;
  showHeatmapCameras(cameras);
}

function loadHeatmap() {
  showHeatmapMessage("Loading the camera picture…");
  heatmap.hidden = false;
  const confirmed = confirmedChoice.checked ? "&confirmed_only=true" : "";
  heatmap.alt = `Where camera ${camera}'s events happened`;
  heatmap.src = `/api/cameras/${encodeURIComponent(camera)}/heatmap?days=${days}${confirmed}` +
    `&time=${Date.now()}`;
}

function showHeatmapMessage(text) {
  heatmapMessage.textContent = text;
  heatmapMessage.hidden = false;
}
