// The floor maps page: mark spots on a camera's picture and type where each one is on the floor.
// Check 3 turns these spots into a floor map, so it can measure gaps in metres.
// Picture points are parts of the picture's width and height (0 to 1).
// Floor points are metres from one corner of the floor: [along, across].

import { clock, el, getJson, sendJson } from "./dom.js";

const POINTS_TO_CHECK = 5; // from this many spots, a typo shows up as a big error
const BIG_ERROR_M = 0.5;
const DOT_RADIUS = 11;
const DOT_COLOUR = "#0e8fa3";
const TEXT_COLOUR = "#f2eadc";

let cameras = [];
let camera = null; // the camera being edited
let points = []; // its floor points, with any unsaved changes
let started = false;

const canvas = document.getElementById("floor-canvas");
const snapshot = document.getElementById("floor-snapshot");

// Runs each time the page opens, so cameras added on the Cameras page show up.
export async function startFloor() {
  if (!started) {
    started = true;
    listen();
  }
  // Keep work in progress: the list is loaded again the next time the page opens.
  if (!hasUnsavedChanges()) await loadCameras();
}

function listen() {
  canvas.addEventListener("click", addPoint);
  snapshot.addEventListener("load", pictureLoaded);
  snapshot.addEventListener("error", () => showMessage(
    "Could not get a picture from this camera. "
      + "Check that it is on. You can test it on the Cameras page.",
  ));
  new ResizeObserver(draw).observe(snapshot);
  document.getElementById("save-floor").addEventListener("click", saveFloor);
  window.addEventListener("beforeunload", (event) => {
    if (hasUnsavedChanges()) event.preventDefault();
  });
}

async function loadCameras() {
  try {
    const all = (await getJson("/api/cameras")).data;
    cameras = all.filter((each) => each.checks.includes("forklift"));
  } catch (error) {
    showMessage(`Could not load the camera list. ${error.message}`);
    return;
  }
  if (cameras.length === 0) {
    showNoCamera();
    return;
  }
  // Stay on the same camera if it is still there.
  const same = camera && cameras.find((each) => each.name === camera.name);
  camera = null;
  selectCamera(same || cameras[0]);
}

function showNoCamera() {
  camera = null;
  points = [];
  snapshot.hidden = true;
  snapshot.removeAttribute("src");
  document.getElementById("floor-editor-title").textContent = "Pick a camera";
  document.getElementById("floor-editor-area").textContent = "";
  setSaveMessage("");
  showMessage("No camera uses Check 3 yet. Add one on the Cameras page.");
  showCameraList();
  showPointList();
  showSaveState();
  draw();
}

function selectCamera(next) {
  if (next === camera) return;
  const question = "The floor map for this camera is not saved. Switch anyway?";
  if (hasUnsavedChanges() && !confirm(question)) return;

  camera = next;
  points = structuredClone(next.floor_points);

  document.getElementById("floor-editor-title").textContent = camera.name;
  document.getElementById("floor-editor-area").textContent = camera.area;
  setSaveMessage(mapText(camera));
  showMessage("Loading the camera picture…");
  snapshot.hidden = true;
  snapshot.src = `/api/cameras/${encodeURIComponent(camera.name)}/snapshot?time=${Date.now()}`;

  showCameraList();
  showPointList();
  showSaveState();
}

function pictureLoaded() {
  snapshot.hidden = false;
  canvas.parentElement.classList.add("has-picture");
  document.getElementById("floor-message").hidden = true;
  draw();
}

function showMessage(text) {
  canvas.parentElement.classList.remove("has-picture");
  const message = document.getElementById("floor-message");
  message.textContent = text;
  message.hidden = false;
}

function setSaveMessage(text) {
  document.getElementById("floor-save-message").textContent = text;
}

function hasUnsavedChanges() {
  return camera !== null && JSON.stringify(points) !== JSON.stringify(camera.floor_points);
}

// Spots

function addPoint(event) {
  if (!camera || snapshot.hidden) return;

  const box = canvas.getBoundingClientRect();
  const x = toPart((event.clientX - box.left) / box.width);
  const y = toPart((event.clientY - box.top) / box.height);
  // The floor numbers are empty until they are typed in.
  points.push({ picture: [x, y], floor: [null, null] });

  showPointList();
  showSaveState();
  draw();
  document.querySelector("#point-list li:last-child input").focus();
}

// Keep a point inside the picture, rounded to 4 decimals so the file stays tidy.
function toPart(value) {
  return Math.round(Math.min(1, Math.max(0, value)) * 10000) / 10000;
}

function deletePoint(index) {
  points.splice(index, 1);
  showPointList();
  showSaveState();
  draw();
}

// Saving

async function saveFloor() {
  const missing = points.findIndex((point) => point.floor.includes(null));
  if (missing !== -1) {
    setSaveMessage(`Type where spot ${missing + 1} is on the floor, in metres.`);
    return;
  }
  if (points.length === 0 && !confirm("Remove the floor map? Check 3 will skip this camera.")) {
    return;
  }

  const button = document.getElementById("save-floor");
  button.disabled = true;
  try {
    const url = `/api/cameras/${encodeURIComponent(camera.name)}/floor-map`;
    const result = await sendJson(url, "PUT", points);
    camera.floor_points = result.data.floor_points;
    camera.floor_error = result.data.floor_error;
    points = structuredClone(camera.floor_points);
    setSaveMessage(`Saved at ${clock(new Date())}. ${mapText(camera)}`);
    showPointList();
  } catch (error) {
    setSaveMessage(`Not saved: ${error.message}`);
  }
  showSaveState();
  showCameraList();
  draw();
}

// What the saved floor map is like, in words.
function mapText(saved) {
  if (saved.floor_error === null) {
    return "No floor map yet. Check 3 skips this camera until it has one.";
  }
  if (saved.floor_points.length < POINTS_TO_CHECK) {
    return "Add one more spot so the page can catch a typo.";
  }
  if (saved.floor_error > BIG_ERROR_M) {
    return `The worst spot is ${saved.floor_error} m off. Check the numbers you typed.`;
  }
  // At least 1, so a near-perfect map reads "within 1 cm", not "within 0 cm".
  const centimetres = Math.max(1, Math.round(saved.floor_error * 100));
  return `The spots agree within ${centimetres} cm.`;
}

function showSaveState() {
  const unsaved = hasUnsavedChanges();
  const badge = document.getElementById("floor-save-state");
  if (unsaved) {
    badge.dataset.state = "dirty";
    badge.textContent = "Unsaved changes";
  } else if (camera === null || camera.floor_error === null) {
    badge.dataset.state = "todo";
    badge.textContent = "No floor map";
  } else {
    badge.dataset.state = "saved";
    badge.textContent = "Saved";
  }
  document.getElementById("save-floor").disabled = !unsaved;
}

// Lists

function showCameraList() {
  const items = cameras.map((each) => {
    const button = el("button", "camera-button");
    button.type = "button";
    button.setAttribute("aria-current", String(each === camera));
    button.addEventListener("click", () => selectCamera(each));

    const name = el("span", "camera-name", each.name);
    name.append(el("small", "", each.area));
    const status = each.floor_error === null ? "No map" : `${each.floor_points.length} spots`;
    button.append(name, el("span", "camera-count", status));

    const item = el("li");
    item.append(button);
    return item;
  });
  document.getElementById("floor-camera-list").replaceChildren(...items);
}

function showPointList() {
  const items = points.map((point, index) => {
    const number = index + 1;
    const remove = el("button", "ghost", "Delete");
    remove.type = "button";
    remove.setAttribute("aria-label", `Delete spot ${number}`);
    remove.addEventListener("click", () => deletePoint(index));

    const item = el("li");
    item.append(
      el("span", "point-mark", String(number)),
      metresInput(point, 0, "Along", `Spot ${number}, metres along`),
      metresInput(point, 1, "Across", `Spot ${number}, metres across`),
      remove,
    );
    return item;
  });
  document.getElementById("point-list").replaceChildren(...items);
  document.getElementById("point-empty").hidden = points.length > 0;
}

// axis is 0 for along and 1 for across.
function metresInput(point, axis, text, label) {
  const input = el("input");
  input.type = "number";
  input.step = "0.01";
  input.min = "-1000"; // the same limits the server uses
  input.max = "1000";
  input.inputMode = "decimal";
  input.setAttribute("aria-label", label);
  if (point.floor[axis] !== null) input.value = point.floor[axis];
  input.addEventListener("input", () => {
    point.floor[axis] = input.value === "" ? null : Number(input.value);
    showSaveState();
  });

  const field = el("label", "metres");
  field.append(el("span", "", text), input, el("span", "unit", "m"));
  return field;
}

// Canvas

function draw() {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);

  const context = canvas.getContext("2d");
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, height);
  if (snapshot.hidden) return;

  points.forEach((point, index) => drawSpot(context, point.picture, index + 1, width, height));
}

// A numbered dot, so each spot on the picture matches its row in the list.
function drawSpot(context, [x, y], number, width, height) {
  const centreX = x * width;
  const centreY = y * height;

  context.beginPath();
  context.arc(centreX, centreY, DOT_RADIUS, 0, Math.PI * 2);
  context.fillStyle = DOT_COLOUR;
  context.fill();
  context.lineWidth = 2;
  context.strokeStyle = TEXT_COLOUR;
  context.stroke();

  context.font = '600 12px "IBM Plex Sans", sans-serif';
  context.fillStyle = TEXT_COLOUR;
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillText(String(number), centreX, centreY);
}
