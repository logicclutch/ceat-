// The video at the top of each check page. A recorded camera video is played
// again with the boxes the model saw. A live camera shows its newest picture,
// asked for twice a second, with the boxes the model sees now.
// The fire, PPE and forklift pages have boxes. The exit page has its zones.

import { getJson } from "./dom.js";
import {
  EXIT_LIVE_NOTE, EXIT_NOTE, drawZones, exitWarningText, exitZoneStyle,
} from "./exit_boxes.js";
import { FORKLIFT_NOTE, forkliftPersonStyle, nearWarningText } from "./forklift_boxes.js";
import { noGoStyle, personStyle, ppeNote, warningText, WARNING_COLOURS } from "./ppe_boxes.js";
import { showPanel, updatePanel } from "./replay_panel.js";
import { showTimeline, updateTimeline } from "./video_timeline.js";

const ASK_AGAIN_MS = 2000;
const LIVE_EVERY_MS = 500;
// The checks whose page draws boxes. BOX_CHECKS on the server, and the exit zones.
const BOX_CHECKS = ["fire", "ppe", "forklift", "exit"];
const BOX_COLOURS = {
  fire: "#e2452c", smoke: "#e1e7ef", steam: "#8fd3ff",
  person: "#f5a623", helmet: "#2fb36d", "safety-vest": "#2fb36d", forklift: "#f5a623",
};
const BOX_TEXT = {
  fire: "#ffffff", smoke: "#0f1b2d", steam: "#0f1b2d",
  person: "#0f1b2d", helmet: "#ffffff", "safety-vest": "#ffffff", forklift: "#0f1b2d",
};
const NO_CAMERA = "No camera has this check ticked. Add one on the Cameras page.";
const CONNECTING = "Connecting to the camera…";
// What the panel says when it has no cards.
const NOTES = {
  waiting: "The boxes fill in when the replay is ready.",
  none: "There is no video for this camera, so there are no cards.",
  noModel: "The model for this check is not added yet, so the video plays without boxes.",
};

// The open replay: { section, holder, camera, found, live, timer }.
// live is true for a live camera. null when no check page is open.
let open = null;

export function startReplay(section) {
  stopReplay();
  const holder = section.querySelector(".replay");
  if (holder.children.length === 0) build(holder, section);
  const replay = { section, holder, camera: null, found: null, live: false, timer: null };
  open = replay;
  clearScreen(replay);
  loadCameras(replay).catch((error) => showMessage(replay, error.message));
}

export function stopReplay() {
  if (!open) return;
  clearTimeout(open.timer);
  open.holder.querySelector("video").pause();
  open = null;
}

// Make the replay's parts from the template, once for each check page.
function build(holder, section) {
  holder.append(document.getElementById("replay-template").content.cloneNode(true));
  holder.querySelector(".panel-title").textContent = section.dataset.replayTitle;
  const draw = holder.querySelector(".stage-draw");
  draw.hidden = !section.dataset.draw;
  if (section.dataset.draw) draw.href = section.dataset.draw;

  const video = holder.querySelector("video");
  const pause = holder.querySelector(".stage-pause");
  pause.addEventListener("click", () => {
    if (video.paused) video.play().catch(() => {});
    else video.pause();
  });
  video.addEventListener("play", () => (pause.textContent = "Pause"));
  video.addEventListener("pause", () => (pause.textContent = "Play"));
  video.addEventListener("seeked", () => redraw(holder));
  followFrames(video, () => redraw(holder));
  new ResizeObserver(() => redraw(holder)).observe(holder.querySelector(".screen"));

  holder.querySelector("select").addEventListener("change", (event) => {
    localStorage.setItem(storeKey(section), event.target.value);
    startReplay(section);
  });
}

// Redraw on every new picture. Browsers without requestVideoFrameCallback redraw 4 times a second.
function followFrames(video, draw) {
  if (!("requestVideoFrameCallback" in video)) {
    video.addEventListener("timeupdate", draw);
    return;
  }
  const onFrame = () => {
    draw();
    video.requestVideoFrameCallback(onFrame);
  };
  video.requestVideoFrameCallback(onFrame);
}

function storeKey(section) {
  return `replay:${section.dataset.check}`;
}

async function loadCameras(replay) {
  const { data } = await getJson("/api/cameras");
  if (replay !== open) return;

  const check = replay.section.dataset.check;
  const cameras = data.filter((camera) => camera.checks.includes(check));
  const select = replay.holder.querySelector("select");
  select.replaceChildren(...cameras.map((camera) => new Option(camera.name, camera.name)));
  select.disabled = cameras.length === 0;
  if (cameras.length === 0) {
    showMessage(replay, NO_CAMERA);
    showNote(replay, NOTES.none);
    return;
  }

  const saved = localStorage.getItem(storeKey(replay.section));
  replay.camera = cameras.some((camera) => camera.name === saved) ? saved : cameras[0].name;
  select.value = replay.camera;
  askState(replay);
}

// Ask until the replay is ready. Making one takes a while for a long video.
async function askState(replay) {
  let state;
  try {
    state = (await getJson(replayUrl(replay))).data;
  } catch (error) {
    if (replay !== open) return;
    showMessage(replay, error.message);
    replay.timer = setTimeout(() => askState(replay), ASK_AGAIN_MS);
    return;
  }
  if (replay !== open) return;

  if (state.state === "ready") {
    await play(replay, state).catch((error) => showMessage(replay, error.message));
  } else if (state.state === "live") {
    replay.live = true;
    showMessage(replay, CONNECTING);
    askLive(replay);
  } else if (state.state === "failed") {
    showMessage(replay, state.text);
    showNote(replay, NOTES.none);
  } else {
    showMessage(replay, progressText(state));
    replay.timer = setTimeout(() => askState(replay), ASK_AGAIN_MS);
  }
}

// Ask for the newest picture of a live camera, again and again while the page is open.
async function askLive(replay) {
  let shown;
  try {
    shown = (await getJson(`/api/live/${encodeURIComponent(replay.camera)}`)).data;
  } catch (error) {
    if (replay !== open) return;
    showMessage(replay, error.message);
    replay.timer = setTimeout(() => askLive(replay), ASK_AGAIN_MS);
    return;
  }
  if (replay !== open) return;

  if (shown.state === "failed") {
    showMessage(replay, shown.text); // the server stops trying; choose the camera again to retry
    showNote(replay, NOTES.none);
    return;
  }
  if (shown.state === "live") showLive(replay, shown);
  else showMessage(replay, shown.text || CONNECTING);
  replay.timer = setTimeout(() => askLive(replay), LIVE_EVERY_MS);
}

function showLive(replay, shown) {
  const holder = replay.holder;
  const picture = holder.querySelector(".screen-live");
  picture.src = shown.picture;
  picture.hidden = false;
  holder.querySelector("video").hidden = true;
  holder.querySelector(".stage-pause").hidden = true;
  showMessage(replay, "");

  const check = boxCheck(replay);
  const found = check && shown.found ? shown.found[check] || null : null;
  replay.found = found;
  holder.querySelector(".stage-note").textContent = found
    ? "Live camera with the model's boxes"
    : "Live camera";
  showFound(replay, found, shown.problems);
  if (found && check === "fire") {
    holder.querySelector(".panel-help").hidden = true; // nothing to jump to in a live view
  }
  redraw(holder);
}

function progressText(state) {
  if (state.state === "making" && state.total > 0) {
    return `Making the replay: ${state.done} of ${state.total} frames checked.`;
  }
  return "Getting the replay ready…";
}

function replayUrl(replay) {
  return `/api/replays/${encodeURIComponent(replay.camera)}`;
}

async function play(replay, state) {
  const check = boxCheck(replay);
  const withBoxes = check && state.boxes.includes(check);
  // The version changes with the video, so the browser never mixes in an old copy.
  const version = `?v=${encodeURIComponent(state.version)}`;
  const found = withBoxes ? await getJson(`${replayUrl(replay)}/${check}.json${version}`) : null;
  if (replay !== open) return;

  replay.found = found;
  showMessage(replay, "");
  replay.holder.querySelector(".stage-note").textContent = found
    ? "Recorded video with the model's boxes"
    : "Recorded video";
  showFound(replay, found, state.problems);

  const video = replay.holder.querySelector("video");
  video.src = `${replayUrl(replay)}/video.mp4${version}`;
  video.play().catch(() => {}); // e.g. the browser blocks autoplay; the Play button still works
}

function clearScreen(replay) {
  const video = replay.holder.querySelector("video");
  video.removeAttribute("src");
  video.load();
  video.hidden = false;
  const picture = replay.holder.querySelector(".screen-live");
  picture.removeAttribute("src");
  picture.hidden = true;
  replay.holder.querySelector(".stage-pause").hidden = false;
  replay.holder.querySelector(".stage-note").textContent = "";
  showTimeline(replay.holder, null, null, false);
  redraw(replay.holder);
  showMessage(replay, progressText({ state: "waiting" }));
  showNote(replay, NOTES.waiting);
}

// The check whose boxes this page draws, or null when its model is not added yet.
function boxCheck(replay) {
  const check = replay.section.dataset.check;
  return BOX_CHECKS.includes(check) ? check : null;
}

// The right side of the page. Only the fire page has cards; the PPE and forklift
// pages have a note about their boxes. `problems` says why a model did not load.
function showFound(replay, found, problems) {
  const check = boxCheck(replay);
  showTimeline(replay.holder, check, found, replay.live);
  if (check === "exit" && replay.live) showNote(replay, EXIT_LIVE_NOTE);
  else if (found && found.problem) showNote(replay, found.problem);
  else if (found && check === "fire") showPanel(replay.holder, found);
  else if (found && check === "ppe") showNote(replay, ppeNote(found));
  else if (found && check === "exit") showNote(replay, EXIT_NOTE);
  else if (found) showNote(replay, FORKLIFT_NOTE);
  else showNote(replay, (problems || {})[check] || NOTES.noModel);
}

// The panel without cards. Pages without boxes always say their model is not added yet.
function showNote(replay, text) {
  if (replay !== open) return;
  showPanel(replay.holder, null, boxCheck(replay) ? text : NOTES.noModel);
}

function showMessage(replay, text) {
  if (replay !== open) return;
  const message = replay.holder.querySelector(".screen-message");
  message.textContent = text;
  message.hidden = !text;
}

function redraw(holder) {
  const mine = open && open.holder === holder ? open : null;
  const found = mine ? mine.found : null;
  // A live view always shows its newest look.
  const time = mine && mine.live ? Infinity : holder.querySelector("video").currentTime;
  drawBoxes(holder.querySelector("canvas"), found, time);
  if (found) {
    updatePanel(holder, time, found.seconds);
    updateTimeline(holder, time);
  }
}

// Draw the boxes of the look at this moment. The video is fitted inside the
// screen without cropping, so first work out where the picture sits.
function drawBoxes(canvas, found, time) {
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const pen = canvas.getContext("2d");
  pen.setTransform(ratio, 0, 0, ratio, 0, 0);
  pen.clearRect(0, 0, width, height);
  if (!found || found.looks.length === 0) return;

  const scale = Math.min(width / found.width, height / found.height);
  const left = (width - found.width * scale) / 2;
  const top = (height - found.height * scale) / 2;
  const look = found.looks.findLast((each) => each.time <= time) || found.looks[0];

  const toScreen = ([x, y]) => [x * found.width * scale + left, y * found.height * scale + top];
  if (look.zones) drawZones(pen, look.zones, toScreen, drawTag, exitZoneStyle);
  if (found.zones) {
    drawZones(pen, found.zones, toScreen, drawTag, (zone) => noGoStyle(zone, look.boxes));
  }
  for (const found of look.boxes) {
    const [x1, y1, x2, y2] = found.box.map(
      (value, i) => value * scale + (i % 2 === 0 ? left : top),
    );
    const style = personStyle(found) || forkliftPersonStyle(found) || plainStyle(found);
    pen.lineWidth = style.lineWidth;
    pen.strokeStyle = style.colour;
    pen.strokeRect(x1, y1, x2 - x1, y2 - y1);
    // The tag sits above the box, or inside it when there is no room above.
    const tagTop = y1 - 20 >= top ? y1 - 20 : y1 + 2;
    drawTag(pen, style.words, x1 - 1, tagTop, style, 12);
  }

  // The warning sits at the bottom left, so it never covers a box's tag.
  const warning = warningText(look.boxes) || nearWarningText(look.boxes) || exitWarningText(look);
  const bottom = top + found.height * scale;
  if (warning) drawTag(pen, warning, left + 10, bottom - 33, WARNING_COLOURS, 15);
}

// A box with its label and score, e.g. "fire 0.82".
function plainStyle({ label, score }) {
  return {
    colour: BOX_COLOURS[label] || BOX_COLOURS.steam,
    text: BOX_TEXT[label] || BOX_TEXT.steam,
    words: `${label} ${score.toFixed(2)}`,
    lineWidth: 2,
  };
}

// Words on a filled tag, with the top left corner at x, top. size is in pixels.
function drawTag(pen, words, x, top, { colour, text }, size) {
  pen.font = `700 ${size}px 'IBM Plex Sans', sans-serif`;
  pen.fillStyle = colour;
  pen.fillRect(x, top, pen.measureText(words).width + 10, size + 8);
  pen.fillStyle = text;
  pen.fillText(words, x + 5, top + size + 2);
}
