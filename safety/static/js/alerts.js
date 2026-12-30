// The dashboard, laid out like the Airport one: the greeting and today's tiles, the charts,
// what needs attention, then one card per camera.

import { clock, el, getJson } from "./dom.js";
import { showTile } from "./parts.js";
import { showAttention } from "./attention.js";
import { showCameraPanels } from "./camera_cards.js";
import { showDashboardCharts } from "./dashboard_charts.js";

const REFRESH_EVERY_MS = 10000;
const KINDS = ["fire", "ppe", "zone", "forklift", "exit"];
const ALL_AREAS = "";

const page = document.getElementById("alerts-page");

let area = ALL_AREAS;
// Goes up by one each refresh, so an older answer that arrives late is thrown away.
let lastRequest = 0;

export function startAlerts() {
  refresh();
  setInterval(refresh, REFRESH_EVERY_MS);
  // A review in the photo pop-up changes what needs attention.
  document.addEventListener("reviewed", refresh);
}

async function refresh() {
  lastRequest += 1;
  const request = lastRequest;
  const query = area === ALL_AREAS ? "" : `&area=${encodeURIComponent(area)}`;
  try {
    const [summary, list] = await Promise.all([
      getJson(`/api/summary?${query}`),
      getJson(`/api/events?limit=100${query}`),
    ]);
    if (request !== lastRequest) return;

    showAreas(summary.data.areas);
    showSummary(summary.data);
    showDashboardCharts(summary.data);
    showAttention(list.data);
    showCameraPanels(summary.data.cameras);
    const place = area === ALL_AREAS ? "Your plant" : area;
    setStatus("live", `${place} at a glance. Updated ${clock(new Date())}.`);
  } catch {
    if (request === lastRequest) setStatus("offline", "Offline. Trying again every 10 seconds.");
  }
}

function setStatus(state, text) {
  const line = document.getElementById("hero-line");
  line.dataset.state = state;
  line.textContent = text;
}

// The area buttons: "All areas", then one for each area, each with its number
// of cameras. Alerts are counted in the tiles, not here.
function showAreas(areas) {
  const container = document.getElementById("area-buttons");
  if (container.children.length === 0) {
    container.append(makeAreaButton(ALL_AREAS, "All areas"));
    for (const each of areas) container.append(makeAreaButton(each.name, each.name));
  }

  const counts = new Map(areas.map((each) => [each.name, each.cameras]));
  const total = areas.reduce((sum, each) => sum + each.cameras, 0);
  for (const button of container.children) {
    const name = button.dataset.area;
    const cameras = name === ALL_AREAS ? total : counts.get(name);
    button.querySelector(".count").textContent = cameras;
    button.title = cameras === 1 ? "1 camera" : `${cameras} cameras`;
  }
  markChosenArea();
}

function makeAreaButton(name, text) {
  const button = el("button", "", text);
  button.type = "button";
  button.dataset.area = name;
  button.append(el("span", "count", "0"));
  button.addEventListener("click", () => {
    area = name;
    markChosenArea();
    refresh();
  });
  return button;
}

function markChosenArea() {
  for (const button of document.getElementById("area-buttons").children) {
    button.setAttribute("aria-pressed", String(button.dataset.area === area));
  }
}

function showSummary({ today, yesterday }) {
  for (const kind of [...KINDS, "all"]) {
    const tile = page.querySelector(`.tile[data-kind="${kind}"]`);
    showTile(tile, today[kind], yesterday[kind]);
  }
  page.querySelector(".tile.total").classList.toggle("has-alerts", today.all > 0);
}
