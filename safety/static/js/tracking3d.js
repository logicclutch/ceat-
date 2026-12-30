// The 3D tracking page: the simulated hall in 3D, its 3 camera videos, the people
// tracked across cameras, and the alerts and trends from them.
//
// Everything comes from /api/sim3d (tracks.json from videos/tools/sim3d/render.py).
// One clock runs the minute-long story; the videos and the 3D view follow it.

import { KIND_NAMES, countTo, el, getJson, kindColour } from "./dom.js";
import { makeView } from "./view3d.js";

const VIDEO_DRIFT_SECONDS = 0.35; // put a video back in step when it is this far off
const ALERT_RING_SECONDS = 4; // a person stays red this long after their alert
const TREND_BIN_SECONDS = 10;

const byId = (id) => document.getElementById(id);

let story = null; // the tracks.json data
let view = null;
let clock = { second: 0, playing: true, from: 0 }; // `from`: performance.now() when `second` was set
let frameId = 0;
let lastListSecond = -1;

function now() {
  if (!clock.playing) return clock.second;
  const second = clock.second + (performance.now() - clock.from) / 1000;
  return second % story.length_seconds;
}

function seek(second) {
  clock = { ...clock, second: Math.max(0, Math.min(second, story.length_seconds - 0.01)), from: performance.now() };
  lastListSecond = -1;
  for (const video of document.querySelectorAll("#sim3d-videos video")) video.currentTime = clock.second;
}

function setPlaying(playing) {
  clock = { second: now(), playing, from: performance.now() };
  byId("sim3d-play").textContent = playing ? "Pause" : "Play";
  byId("sim3d-play").setAttribute("aria-pressed", String(!playing));
  for (const video of document.querySelectorAll("#sim3d-videos video")) {
    if (playing) video.play().catch(() => {});
    else video.pause();
  }
}

// Where every actor is at `second`, between the two nearest steps.
function actorsAt(second) {
  const { steps, steps_per_second: perSecond } = story;
  const exact = Math.min(second * perSecond, steps.length - 1);
  const index = Math.floor(exact);
  const next = Math.min(index + 1, steps.length - 1);
  const part = exact - index;
  const earlier = steps[Math.max(index - 1, 0)];
  return steps[index].actors.map((actor, i) => {
    const after = steps[next].actors[i];
    const before = earlier.actors[i];
    const spot = [0, 1].map((k) => actor.spot[k] + (after.spot[k] - actor.spot[k]) * part);
    const move = [after.spot[0] - before.spot[0], after.spot[1] - before.spot[1]];
    const stepsApart = Math.max(next - Math.max(index - 1, 0), 1);
    const speed = (Math.hypot(...move) * perSecond) / stepsApart;
    return { ...actor, spot, speed, heading: headingOf(actor.name, move) };
  });
}

// A standing forklift keeps the way it last faced.
const lastHeading = {};
function headingOf(name, move) {
  if (Math.hypot(...move) > 0.01) lastHeading[name] = Math.atan2(move[1], move[0]);
  return lastHeading[name] ?? 0;
}

function trailsAt(second) {
  const { steps, steps_per_second: perSecond } = story;
  const last = Math.min(Math.floor(second * perSecond), steps.length - 1);
  const first = Math.max(0, last - view.trailSeconds * perSecond);
  const trails = {};
  for (let index = first; index <= last; index += 1) {
    for (const actor of steps[index].actors) {
      if (actor.kind !== "person") continue;
      (trails[actor.name] ??= []).push(actor.spot);
    }
  }
  return trails;
}

function recentAlerts(second) {
  return story.alerts.filter((alert) => alert.second <= second && second - alert.second < ALERT_RING_SECONDS);
}

function frame() {
  const second = now();
  const recent = recentAlerts(second);
  const inTrouble = new Set(recent.map((alert) => alert.who));
  const actors = actorsAt(second).map((actor) => ({ ...actor, problem: inTrouble.has(actor.name) }));
  view.draw({ second, actors, trails: trailsAt(second), alerts: story.alerts });
  keepVideosInStep(second);
  byId("sim3d-time").textContent = `${second.toFixed(1)} s / ${story.length_seconds} s`;
  byId("sim3d-seek").value = String(second);
  // The lists change slowly, so redraw them 5 times a second, not every frame.
  const listSecond = Math.floor(second * 5);
  if (listSecond !== lastListSecond) {
    lastListSecond = listSecond;
    drawPeople(actors);
    drawAlerts(second);
    drawTiles(second, actors);
    markCameras(actors);
  }
  frameId = requestAnimationFrame(frame);
}

function keepVideosInStep(second) {
  for (const video of document.querySelectorAll("#sim3d-videos video")) {
    if (video.readyState < 2) continue;
    if (Math.abs(video.currentTime - second) > VIDEO_DRIFT_SECONDS) video.currentTime = second;
    if (clock.playing && video.paused) video.play().catch(() => {});
  }
}

function drawTiles(second, actors) {
  const sofar = story.alerts.filter((alert) => alert.second <= second);
  countTo(byId("sim3d-people"), actors.filter((a) => a.kind === "person").length);
  countTo(byId("sim3d-alert-count"), sofar.length);
  countTo(byId("sim3d-near"), sofar.filter((a) => a.kind === "forklift").length);
  countTo(byId("sim3d-zone"), sofar.filter((a) => a.kind === "zone").length);
}

// The people list is built once; each tick only changes its text, so clicks are never lost.
const personRows = {};

function buildPeople() {
  const rows = story.steps[0].actors.map((actor) => {
    const row = el("li", "sim3d-person");
    const button = el("button", "sim3d-person-button");
    button.type = "button";
    const where = el("span", "sim3d-numbers");
    const seen = el("span", "muted");
    button.append(
      el("strong", "", actor.name),
      el("span", "muted", actor.kind === "forklift" ? "Forklift" : `ID ${actorId(actor.name)}`),
      where,
      seen,
    );
    button.addEventListener("click", () => view.pick(actor.name === view.picked() ? null : actor.name));
    row.append(button);
    personRows[actor.name] = { row, where, seen };
    return row;
  });
  byId("sim3d-people-list").replaceChildren(...rows);
}

function drawPeople(actors) {
  for (const actor of actors) {
    const { row, where, seen } = personRows[actor.name];
    row.dataset.picked = String(actor.name === view.picked());
    row.dataset.problem = String(actor.problem);
    where.textContent = `x ${actor.spot[0].toFixed(1)} m · y ${actor.spot[1].toFixed(1)} m · ${actor.speed.toFixed(1)} m/s`;
    seen.textContent = `Seen by ${actor.cameras.length} of ${story.layout.cameras.length} cameras`;
  }
}

// A short, steady ID for each actor: its place in the list, from 1.
function actorId(name) {
  return story.steps[0].actors.findIndex((actor) => actor.name === name) + 1;
}

let alertsShown = -1;

function drawAlerts(second) {
  const shown = story.alerts.filter((alert) => alert.second <= second).reverse();
  if (shown.length === alertsShown) return; // only rebuild when an alert comes or goes
  alertsShown = shown.length;
  if (shown.length === 0) {
    byId("sim3d-alerts").replaceChildren(el("li", "muted", "No alerts yet in this run."));
    return;
  }
  byId("sim3d-alerts").replaceChildren(...shown.map((alert) => {
    const row = el("li", "sim3d-alert");
    row.style.setProperty("--kind", kindColour(alert.kind));
    const button = el("button", "sim3d-alert-button");
    button.type = "button";
    button.append(
      el("span", "sim3d-alert-kind", KIND_NAMES[alert.kind] ?? alert.kind),
      el("strong", "", alert.message),
      el("span", "muted", `At ${alert.second.toFixed(1)} s · seen by ${alert.cameras.join(", ")}`),
    );
    // Jump to just before it, and follow the person it is about.
    button.addEventListener("click", () => {
      seek(alert.second - 2);
      view.pick(alert.who);
    });
    row.append(button);
    return row;
  }));
}

// Show which camera tiles can see the picked person.
function markCameras(actors) {
  const picked = actors.find((actor) => actor.name === view.picked());
  for (const tile of document.querySelectorAll("#sim3d-videos .sim3d-video")) {
    tile.dataset.sees = String(Boolean(picked?.cameras.includes(tile.dataset.camera)));
  }
  byId("sim3d-picked").textContent = picked
    ? `Following ${picked.name}. Lines show the cameras that see them; their tiles are outlined.`
    : "Click a person in the 3D view or the list to follow them across cameras.";
}

function drawVideos() {
  const tiles = story.layout.cameras.map((camera) => {
    const file = story.videos[camera.name];
    const tile = el("figure", "sim3d-video");
    tile.dataset.camera = camera.name;
    if (story.ready[camera.name]) {
      const video = document.createElement("video");
      video.src = `/api/sim3d/videos/${encodeURIComponent(file)}`;
      video.muted = true;
      video.playsInline = true;
      video.preload = "auto";
      tile.append(video);
    } else {
      tile.append(el("p", "sim3d-missing muted", "This video is still being made."));
    }
    tile.append(el("figcaption", "", camera.name));
    return tile;
  });
  byId("sim3d-videos").replaceChildren(...tiles);
}

// Alert markers on the time bar, so you can see when things happen.
function drawMarkers() {
  const marks = story.alerts.map((alert) => {
    const mark = el("button", "sim3d-mark");
    mark.type = "button";
    mark.style.left = `${(alert.second / story.length_seconds) * 100}%`;
    mark.style.background = kindColour(alert.kind);
    mark.title = `${alert.second.toFixed(1)} s: ${alert.message}`;
    mark.setAttribute("aria-label", mark.title);
    mark.addEventListener("click", () => { seek(alert.second - 2); view.pick(alert.who); });
    return mark;
  });
  byId("sim3d-marks").replaceChildren(...marks);
}

// Trends for the whole run: alerts by kind, and alerts in each 10 seconds.
function drawTrends() {
  const kinds = {};
  for (const alert of story.alerts) kinds[alert.kind] = (kinds[alert.kind] ?? 0) + 1;
  const most = Math.max(1, ...Object.values(kinds));
  byId("sim3d-by-kind").replaceChildren(...Object.entries(kinds).map(([kind, count]) => {
    const row = el("li", "sim3d-bar-row");
    const bar = el("span", "sim3d-bar");
    bar.style.width = `${(count / most) * 100}%`;
    bar.style.background = kindColour(kind);
    row.append(el("span", "", KIND_NAMES[kind] ?? kind), bar, el("strong", "", String(count)));
    return row;
  }));

  const bins = Array(Math.ceil(story.length_seconds / TREND_BIN_SECONDS)).fill(0);
  for (const alert of story.alerts) bins[Math.floor(alert.second / TREND_BIN_SECONDS)] += 1;
  const tallest = Math.max(1, ...bins);
  byId("sim3d-by-time").replaceChildren(...bins.map((count, index) => {
    const column = el("li", "sim3d-column");
    const bar = el("span", "sim3d-column-bar");
    bar.style.height = `${(count / tallest) * 100}%`;
    const from = index * TREND_BIN_SECONDS;
    column.title = `${from} to ${from + TREND_BIN_SECONDS} s: ${count} alerts`;
    column.append(el("strong", "", String(count)), bar, el("span", "muted", `${from}s`));
    return column;
  }));
}

function wireControls() {
  byId("sim3d-play").onclick = () => setPlaying(!clock.playing);
  byId("sim3d-restart").onclick = () => seek(0);
  byId("sim3d-seek").max = String(story.length_seconds);
  byId("sim3d-seek").oninput = (event) => seek(Number(event.target.value));
  for (const button of document.querySelectorAll("[data-sim3d-view]")) {
    button.onclick = () => view.useView(button.dataset.sim3dView);
  }
}

export async function startTracking3d() {
  stopTracking3d();
  const status = byId("sim3d-status");
  try {
    story = (await getJson("/api/sim3d")).data;
  } catch (error) {
    status.textContent = error.message;
    return;
  }
  const waiting = Object.values(story.ready).filter((ready) => !ready).length;
  status.textContent = waiting
    ? `Simulated hall. ${waiting} of 3 videos are still being made; the 3D view works already.`
    : "Simulated hall, 3 cameras, one shared floor map in metres. Fake people, real maths.";
  view = makeView(byId("sim3d-canvas"), story.layout);
  view.whenPicked(() => { lastListSecond = -1; });
  alertsShown = -1;
  buildPeople();
  drawVideos();
  drawMarkers();
  drawTrends();
  wireControls();
  seek(0);
  setPlaying(true);
  frameId = requestAnimationFrame(frame);
}

export function stopTracking3d() {
  cancelAnimationFrame(frameId);
  frameId = 0;
  for (const video of document.querySelectorAll("#sim3d-videos video")) video.pause();
}
