// A check page: today's numbers, alerts by hour, the check's cameras and its recent alerts.
// The check pages have the same parts, so this one file fills in whichever is open.
// The page's data-check is the check's name in the settings, data-kinds its alert groups.

import { clock, el, getJson } from "./dom.js";
import { showCheckCharts } from "./check_charts.js";
import { eventKey, makeRow, showTile } from "./parts.js";

const REFRESH_EVERY_MS = 10000;
const LIST_LENGTH = 50;

let page = null; // the open check page, or null when none is open
let timer = null;
// Goes up by one each refresh, so an older answer that arrives late is thrown away.
let lastRequest = 0;
// Alerts already in the list. Empty until the first load, so nothing flashes on page open.
let knownKeys = null;

// A review in the photo pop-up changes the list, so show it now.
document.addEventListener("reviewed", () => {
  if (page) refresh();
});

export function startCheck(section) {
  if (section === page) return;
  stopCheck();
  page = section;
  refresh();
  timer = setInterval(refresh, REFRESH_EVERY_MS);
}

export function stopCheck() {
  clearInterval(timer);
  timer = null;
  page = null;
  knownKeys = null;
  lastRequest += 1; // an answer still on its way is for a page that is no longer open
}

async function refresh() {
  lastRequest += 1;
  const request = lastRequest;
  const section = page;
  const kinds = section.dataset.kinds.split(" ");
  const kindQuery = kinds.map((kind) => `&kind=${kind}`).join("");

  try {
    const [summary, list, cameras] = await Promise.all([
      getJson("/api/summary"),
      getJson(`/api/events?limit=${LIST_LENGTH}${kindQuery}`),
      getJson("/api/cameras"),
    ]);
    if (request !== lastRequest) return;

    const { today, yesterday } = summary.data;
    for (const tile of section.querySelectorAll(".tile")) {
      const kind = tile.dataset.kind;
      showTile(tile, today[kind], yesterday[kind]);
    }
    showCheckCharts(section, summary.data, kinds);
    showCameras(section, cameras.data);
    showList(section, list.data);
    setStatus(section, "live", `Whole plant. Updated ${clock(new Date())}.`);
  } catch {
    if (request === lastRequest) {
      setStatus(section, "offline", "Offline. Trying again every 10 seconds.");
    }
  }
}

function setStatus(section, state, text) {
  const line = section.querySelector(".check-status");
  line.dataset.state = state;
  line.textContent = text;
}

// Only the cameras this check watches, each with what it still needs.
function showCameras(section, cameras) {
  const check = section.dataset.check;
  const items = cameras
    .filter((camera) => camera.checks.includes(check))
    .map((camera) => {
      const [text, state] = cameraStatus(check, camera);
      const name = el("span", "camera-name", camera.name);
      name.append(el("small", "", camera.area));
      const badge = el("span", "badge", text);
      badge.dataset.state = state;

      const item = el("li");
      item.append(name, badge);
      return item;
    });

  if (items.length === 0) items.push(el("li", "muted", "No cameras use this check yet."));
  section.querySelector(".camera-status").replaceChildren(...items);
}

// Returns the words to show and the badge state: "saved" means ready, "todo" means not yet.
function cameraStatus(check, camera) {
  if (check === "ppe") {
    // Zones are optional: without them the camera still checks PPE.
    const count = camera.zones.length;
    if (count === 0) return ["PPE only, no restricted areas", "saved"];
    return [count === 1 ? "1 restricted area" : `${count} restricted areas`, "saved"];
  }
  if (check === "forklift") {
    // Without a floor map, Check 3 cannot measure gaps, so it skips the camera.
    if (camera.floor_error === null) return ["Needs a floor map", "todo"];
    return ["Floor map ready", "saved"];
  }
  if (check === "exit") {
    // Check 4 skips a camera until it has a clear photo to compare with, and exits to watch.
    if (camera.clear_photo_time === null) return ["Needs a clear photo", "todo"];
    const count = camera.exit_zones.length;
    if (count === 0) return ["Needs exit zones", "todo"];
    return [count === 1 ? "1 exit zone" : `${count} exit zones`, "saved"];
  }
  return ["No set-up needed", "saved"];
}

function showList(section, events) {
  const rows = events.map((event) => makeRow(event, knownKeys && !knownKeys.has(eventKey(event))));
  section.querySelector(".event-list").replaceChildren(...rows);
  section.querySelector(".empty").hidden = events.length > 0;
  knownKeys = new Set(events.map(eventKey));
}
