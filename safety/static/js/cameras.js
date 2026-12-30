// The Cameras page, made like the Airport project's one. On the left, one row for each
// camera: its picture, its checks, its area, links to its check pages, Rename and Remove.
// On the right, the form that adds a camera.
// The server never sends a full camera address back: a password in it comes as ****.

import { el, getJson, sendJson } from "./dom.js";

const CHECKS = [
  { id: "fire", name: "Fire & smoke" },
  { id: "ppe", name: "PPE & restricted areas" },
  { id: "forklift", name: "Forklift near-misses" },
  { id: "exit", name: "Blocked exits" },
];
const TYPES = {
  file: {
    name: "Video file",
    label: "Video file path",
    example: "/Users/name/Desktop/mixer.mp4",
    help: "In Finder, right-click the file, hold the Option key, then choose "
      + "\"Copy as Pathname\". MP4, MOV, AVI, MKV, M4V or WEBM.",
  },
  rtsp: {
    name: "RTSP camera",
    label: "RTSP address",
    example: "rtsp://user:password@192.168.1.64:554/stream1",
    help: "The camera's live address. Its password stays on this computer and shows as ****.",
  },
};
const ALL_AREAS = "";
const AREA_KEY = "cameras:area"; // the area button last picked, kept for the next visit

const form = document.getElementById("camera-form");
const byId = (id) => document.getElementById(id);

let cameras = [];
let ppeAreas = [];
let started = false;
// The picture of each camera, by name. Redrawing the list reuses them, so a change
// to one camera does not ask every camera for a new picture.
let pictures = new Map();

export async function startCameras() {
  if (!started) {
    started = true;
    byId("camera-type").addEventListener("change", showType);
    form.addEventListener("submit", addCamera);
    showType();
  }
  pictures = new Map(); // a fresh picture of every camera each time the page opens
  await loadCameras();
}

async function loadCameras() {
  try {
    const data = (await getJson("/api/camera-list")).data;
    cameras = data.cameras;
    ppeAreas = data.ppe_areas;
  } catch (error) {
    showListMessage(`Could not load the camera list. ${error.message}`);
    return;
  }
  drawAreaButtons();
  drawRows();
  fillAreaChoices();
}

// Every area a camera is in, and every area Check 2 has a PPE list for
function allAreas() {
  const areas = new Set([...cameras.map((camera) => camera.area), ...ppeAreas]);
  return [...areas].sort();
}

function chosenArea() {
  const area = localStorage.getItem(AREA_KEY) ?? ALL_AREAS;
  return allAreas().includes(area) ? area : ALL_AREAS;
}

function chooseArea(area) {
  localStorage.setItem(AREA_KEY, area);
  drawAreaButtons();
  drawRows();
}

// "All areas", then one button for each area, each with how many cameras it has
function drawAreaButtons() {
  const chosen = chosenArea();
  const buttons = [["All areas", ALL_AREAS, cameras.length]];
  for (const area of allAreas()) {
    buttons.push([area, area, cameras.filter((camera) => camera.area === area).length]);
  }
  byId("camera-area-buttons").replaceChildren(...buttons.map(([name, area, count]) => {
    const button = el("button", "", name);
    button.type = "button";
    button.setAttribute("aria-pressed", String(area === chosen));
    button.append(el("span", "", String(count)));
    button.addEventListener("click", () => chooseArea(area));
    return button;
  }));
}

function drawRows() {
  const chosen = chosenArea();
  const shown = cameras.filter((camera) => chosen === ALL_AREAS || camera.area === chosen);
  byId("camera-rows").replaceChildren(...shown.map(cameraRow));

  let message = "";
  if (cameras.length === 0) message = "No cameras yet. Add the first one with the form.";
  else if (shown.length === 0) message = `No camera in ${chosen} yet.`;
  showListMessage(message);
}

function cameraRow(camera) {
  const row = el("li");
  row.dataset.name = camera.name;

  const title = el("h3", "camera-title", camera.name);
  title.append(el("span", "camera-kind", TYPES[camera.type].name));
  const middle = el("div");
  middle.append(title, checkTicks(camera), areaPicker(camera), openLinks(camera),
    el("p", "form-error row-error"));

  const rename = el("button", "ghost", "Rename");
  rename.type = "button";
  rename.addEventListener("click", () => startRename(row, camera));
  const remove = el("button", "ghost danger", "Remove");
  remove.type = "button";
  remove.addEventListener("click", () => removeCamera(camera));
  const buttons = el("div", "buttons");
  rename.dataset.needs = "admin";
  remove.dataset.needs = "admin";
  buttons.append(rename, remove);

  row.append(pictureOf(camera), middle, buttons);
  return row;
}

// A dark box that says what is happening until the picture comes
function pictureOf(camera) {
  if (!pictures.has(camera.name)) {
    const holder = el("div", "camera-picture waiting", "Getting a picture...");
    const image = new Image();
    image.alt = `Picture from ${camera.name}`;
    image.addEventListener("load", () => {
      holder.className = "camera-picture";
      holder.replaceChildren(image);
    });
    image.addEventListener("error", () => {
      holder.className = "camera-picture waiting error";
      holder.textContent = "No picture. Check that the camera is on.";
    });
    image.src = `/api/cameras/${encodeURIComponent(camera.name)}/snapshot`;
    pictures.set(camera.name, holder);
  }
  return pictures.get(camera.name);
}

function checkTicks(camera) {
  const ticks = el("div", "ticks");
  for (const check of CHECKS) {
    const box = el("input");
    box.type = "checkbox";
    box.checked = camera.checks.includes(check.id);
    box.addEventListener("change", () => {
      const checks = CHECKS
        .map((each) => each.id)
        .filter((id) => (id === check.id ? box.checked : camera.checks.includes(id)));
      changeCamera(camera, { checks });
    });
    const label = el("label");
    label.append(box, ` ${check.name}`);
    ticks.append(label);
  }
  return ticks;
}

function areaPicker(camera) {
  const select = el("select");
  for (const area of allAreas()) {
    select.append(new Option(area, area, false, area === camera.area));
  }
  select.addEventListener("change", () => changeCamera(camera, { area: select.value }));
  const label = el("label", "area-pick");
  label.append(el("span", "", "Area"), select);
  return label;
}

// A link to each check page the camera is on. The page opens with this camera picked.
function openLinks(camera) {
  const links = el("p", "links");
  for (const check of CHECKS) {
    if (!camera.checks.includes(check.id)) continue;
    const link = el("a", "", `Open ${check.name.toLowerCase()}`);
    link.href = `#${check.id}`;
    link.addEventListener("click", () => {
      localStorage.setItem(`replay:${check.id}`, camera.name);
    });
    links.append(link);
  }
  return links;
}

// Save new checks or a new area. The address is kept as it is.
async function changeCamera(camera, change) {
  const body = { type: camera.type, source: "", area: camera.area, checks: camera.checks };
  let problem = "";
  try {
    await sendJson(cameraUrl(camera.name), "PUT", { ...body, ...change });
  } catch (error) {
    problem = error.message;
  }
  await loadCameras(); // on a problem this puts the row back as it is saved
  showRowError(camera.name, problem);
}

// The name becomes a box with Save and Cancel beside it
function startRename(row, camera) {
  const title = row.querySelector(".camera-title");
  const box = el("form", "rename");
  const input = el("input");
  input.value = camera.name;
  input.maxLength = 40;
  input.autocomplete = "off";
  input.spellcheck = false;
  input.setAttribute("aria-label", "New camera name");
  const save = el("button", "pill", "Save");
  const cancel = el("button", "ghost", "Cancel");
  cancel.type = "button";
  box.append(input, save, cancel);

  row.classList.add("renaming");
  title.replaceWith(box);
  input.select();

  cancel.addEventListener("click", () => {
    box.replaceWith(title);
    row.classList.remove("renaming");
    showRowError(camera.name, "");
  });
  box.addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = input.value.trim();
    if (name === camera.name) {
      cancel.click();
      return;
    }
    save.disabled = true;
    try {
      await sendJson(`${cameraUrl(camera.name)}/name`, "PUT", { name });
    } catch (error) {
      save.disabled = false;
      showRowError(camera.name, error.message);
      return;
    }
    pictures.set(name, pictures.get(camera.name));
    pictures.delete(camera.name);
    await loadCameras();
  });
}

async function removeCamera(camera) {
  const question = `Remove camera ${camera.name}?\n\n`
    + "Its restricted areas, floor map, exit zones and clear photo are removed too, "
    + "and this cannot be undone. Its past alerts stay.";
  if (!confirm(question)) return;
  try {
    await sendJson(cameraUrl(camera.name), "DELETE");
  } catch (error) {
    showRowError(camera.name, error.message);
    return;
  }
  pictures.delete(camera.name);
  await loadCameras();
}

// ---------- The Add a camera form ----------

function showType() {
  const type = TYPES[byId("camera-type").value];
  byId("camera-source-label").textContent = type.label;
  byId("camera-source").placeholder = type.example;
  byId("camera-source-help").textContent = type.help;
}

function fillAreaChoices() {
  byId("camera-areas").replaceChildren(...allAreas().map((area) => new Option(area)));
  byId("camera-area-help").textContent =
    `PPE & restricted areas needs one of these areas: ${ppeAreas.join(", ")}.`;
}

async function addCamera(event) {
  event.preventDefault();
  const button = byId("save-camera");
  const checked = form.querySelectorAll('input[name="camera-check"]:checked');
  const body = {
    name: byId("camera-name").value.trim(),
    area: byId("camera-area").value.trim(),
    type: byId("camera-type").value,
    source: byId("camera-source").value.trim(),
    checks: [...checked].map((box) => box.value),
  };
  byId("camera-form-error").textContent = "";
  button.disabled = true;
  button.textContent = "Adding...";
  try {
    await sendJson("/api/camera-list", "POST", body);
    form.reset();
    showType();
    // Show the area of the new camera, so its row is in sight.
    if (chosenArea() !== ALL_AREAS) localStorage.setItem(AREA_KEY, body.area);
    await loadCameras();
  } catch (error) {
    byId("camera-form-error").textContent = error.message;
  }
  button.disabled = false;
  button.textContent = "Add camera";
}

// ---------- Small helpers ----------

function cameraUrl(name) {
  return `/api/camera-list/${encodeURIComponent(name)}`;
}

function showListMessage(text) {
  const message = byId("camera-list-message");
  message.textContent = text;
  message.hidden = text === "";
}

function showRowError(name, text) {
  for (const row of byId("camera-rows").children) {
    if (row.dataset.name === name) row.querySelector(".row-error").textContent = text;
  }
}
