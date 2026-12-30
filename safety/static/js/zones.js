// Draws zones on a camera's picture and saves them. Two set-up pages use it:
// restricted areas for Check 2 and exit zones for Check 4.
// Points are kept as parts of the picture's width and height (0 to 1).
// Each page's parts are found by their data-part name, so both pages can share this code.

import { clock, el, getJson, sendJson } from "./dom.js";

const CLOSE_DISTANCE_PX = 14; // a click this close to the first point closes the shape
const NAME_RULE = /^[\p{L}\p{N}_][\p{L}\p{N}_ .()-]*$/u; // the same rule the server uses
const DRAFT_COLOUR = "#f2eadc";

// Check 2's page.
export const startZones = makeZoneEditor(document.getElementById("zones-page"), {
  check: "ppe",
  field: "zones",
  url: "zones",
  word: "area",
  colour: "#ff6a2b",
  fill: "rgba(255, 106, 43, 0.22)",
  noCameras: "No camera uses Check 2 yet. Add one on the Cameras page.",
});

// Returns the function that starts the editor. Call it each time its page opens.
//   check      the check whose cameras are listed, e.g. "ppe"
//   field      where a camera's zones are in /api/cameras, e.g. "zones"
//   url        the end of the save address, e.g. "zones"
//   word       what the page calls one shape: "area" or "zone"
//   colour     line colour of saved zones, and fill their inside colour
//   noCameras  what to say when no camera uses the check
//   onSelect   optional, called with the camera each time one is picked, or null for none
export function makeZoneEditor(section, settings) {
  const part = (name) => section.querySelector(`[data-part="${name}"]`);
  const canvas = part("canvas");
  const snapshot = part("snapshot");

  let cameras = [];
  let camera = null; // the camera being edited
  let zones = []; // its zones, with any unsaved changes
  let draft = []; // points of the shape being drawn
  let shapeClosed = false;
  let started = false;

  // Runs each time the page opens, so cameras added on the Cameras page show up.
  async function start() {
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

    part("undo-point").addEventListener("click", undoPoint);
    part("cancel-shape").addEventListener("click", cancelShape);
    part("cancel-name").addEventListener("click", cancelShape);
    part("name-form").addEventListener("submit", addZone);
    part("save").addEventListener("click", saveZones);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && draft.length > 0) cancelShape();
    });
    window.addEventListener("beforeunload", (event) => {
      if (hasUnsavedChanges()) event.preventDefault();
    });
  }

  async function loadCameras() {
    try {
      const all = (await getJson("/api/cameras")).data;
      cameras = all.filter((each) => each.checks.includes(settings.check));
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
    zones = [];
    cancelShape();
    snapshot.hidden = true;
    snapshot.removeAttribute("src");
    part("title").textContent = "Pick a camera";
    part("area").textContent = "";
    showMessage(settings.noCameras);
    showCameraList();
    showZoneList();
    showSaveState();
    if (settings.onSelect) settings.onSelect(null);
  }

  function selectCamera(next) {
    if (next === camera) return;
    const question = `The ${settings.word}s for this camera are not saved. Switch anyway?`;
    if (hasUnsavedChanges() && !confirm(question)) return;

    camera = next;
    zones = structuredClone(next[settings.field]);
    cancelShape();

    part("title").textContent = camera.name;
    part("area").textContent = camera.area;
    showMessage("Loading the camera picture…");
    snapshot.hidden = true;
    snapshot.src = `/api/cameras/${encodeURIComponent(camera.name)}/snapshot?time=${Date.now()}`;

    showCameraList();
    showZoneList();
    showSaveState();
    if (settings.onSelect) settings.onSelect(camera);
  }

  function pictureLoaded() {
    snapshot.hidden = false;
    canvas.parentElement.classList.add("has-picture");
    part("canvas-message").hidden = true;
    draw();
  }

  function showMessage(text) {
    canvas.parentElement.classList.remove("has-picture");
    const message = part("canvas-message");
    message.textContent = text;
    message.hidden = false;
  }

  function hasUnsavedChanges() {
    return camera !== null && JSON.stringify(zones) !== JSON.stringify(camera[settings.field]);
  }

  // Drawing

  function addPoint(event) {
    if (!camera || snapshot.hidden || shapeClosed) return;

    const box = canvas.getBoundingClientRect();
    const x = event.clientX - box.left;
    const y = event.clientY - box.top;

    if (draft.length >= 3 && isNearFirstPoint(x, y, box)) {
      closeShape();
      return;
    }
    draft.push([toPart(x / box.width), toPart(y / box.height)]);
    showDrawBar();
    draw();
  }

  function isNearFirstPoint(x, y, box) {
    const [firstX, firstY] = draft[0];
    return Math.hypot(firstX * box.width - x, firstY * box.height - y) <= CLOSE_DISTANCE_PX;
  }

  function undoPoint() {
    draft.pop();
    if (draft.length === 0) {
      cancelShape();
      return;
    }
    showDrawBar();
    draw();
  }

  function closeShape() {
    shapeClosed = true;
    part("draw-bar").hidden = true;
    part("name-form").hidden = false;
    part("name-error").textContent = "";
    part("name-input").focus();
    draw();
  }

  function cancelShape() {
    draft = [];
    shapeClosed = false;
    part("draw-bar").hidden = true;
    part("name-form").hidden = true;
    part("name-input").value = "";
    draw();
  }

  function showDrawBar() {
    const hint = draft.length < 3
      ? `${draft.length} of at least 3 points.`
      : `${draft.length} points. Click the first point to close the shape.`;
    part("draw-hint").textContent = hint;
    part("draw-bar").hidden = false;
  }

  function addZone(event) {
    event.preventDefault();
    const name = part("name-input").value.trim();
    const error = nameProblem(name);
    if (error) {
      part("name-error").textContent = error;
      return;
    }

    zones.push({ name, points: draft });
    cancelShape();
    showZoneList();
    showSaveState();
  }

  function nameProblem(name) {
    if (!name) return `Give the ${settings.word} a name.`;
    if (!NAME_RULE.test(name)) return "Use only letters, numbers, spaces and . ( ) - _";
    if (zones.some((zone) => zone.name === name)) {
      return `Another ${settings.word} already has this name.`;
    }
    return "";
  }

  function deleteZone(index) {
    zones.splice(index, 1);
    showZoneList();
    showSaveState();
    draw();
  }

  // Saving

  async function saveZones() {
    const button = part("save");
    const message = part("save-message");
    button.disabled = true;

    try {
      const url = `/api/cameras/${encodeURIComponent(camera.name)}/${settings.url}`;
      const result = await sendJson(url, "PUT", zones);
      camera[settings.field] = result.data;
      zones = structuredClone(result.data);
      const savedAt = clock(new Date());
      message.textContent =
        `Saved at ${savedAt}. The check uses the new ${settings.word}s at its next look.`;
    } catch (error) {
      message.textContent = `Not saved: ${error.message}`;
    }
    showSaveState();
    showCameraList();
  }

  function showSaveState() {
    const unsaved = hasUnsavedChanges();
    const badge = part("save-state");
    badge.dataset.state = unsaved ? "dirty" : "saved";
    badge.textContent = unsaved ? "Unsaved changes" : "Saved";
    part("save").disabled = !unsaved;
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
      const zoneCount = each[settings.field].length;
      const countText = `${zoneCount} ${settings.word}${zoneCount === 1 ? "" : "s"}`;
      button.append(name, el("span", "camera-count", countText));

      const item = el("li");
      item.append(button);
      return item;
    });
    part("camera-list").replaceChildren(...items);
  }

  function showZoneList() {
    const items = zones.map((zone, index) => {
      const remove = el("button", "ghost", "Delete");
      remove.type = "button";
      remove.setAttribute("aria-label", `Delete ${settings.word} ${zone.name}`);
      remove.addEventListener("click", () => deleteZone(index));

      const item = el("li");
      item.append(
        el("span", "zone-name", zone.name),
        el("span", "zone-points", `${zone.points.length} points`),
        remove,
      );
      return item;
    });
    part("zone-list").replaceChildren(...items);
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

    for (const zone of zones) drawZone(context, zone, width, height);
    drawDraft(context, width, height);
  }

  function drawZone(context, zone, width, height) {
    tracePath(context, zone.points, width, height);
    context.closePath();
    context.fillStyle = settings.fill;
    context.fill();
    context.strokeStyle = settings.colour;
    context.lineWidth = 2;
    context.setLineDash([]);
    context.stroke();

    // The zone's name on a small dark tag at its first point.
    const [x, y] = zone.points[0];
    context.font = '600 13px "IBM Plex Sans", sans-serif';
    const textWidth = context.measureText(zone.name).width;
    context.fillStyle = "rgba(8, 12, 13, 0.85)";
    context.fillRect(x * width, y * height - 24, textWidth + 16, 22);
    context.fillStyle = DRAFT_COLOUR;
    context.fillText(zone.name, x * width + 8, y * height - 8);
  }

  function drawDraft(context, width, height) {
    if (draft.length === 0) return;

    tracePath(context, draft, width, height);
    if (shapeClosed) {
      context.closePath();
      context.fillStyle = "rgba(242, 234, 220, 0.16)";
      context.fill();
    }
    context.strokeStyle = DRAFT_COLOUR;
    context.lineWidth = 2;
    context.setLineDash([6, 5]);
    context.stroke();
    context.setLineDash([]);

    draft.forEach(([x, y], index) => {
      // The first point gets a bigger ring once the shape can be closed.
      const canClose = index === 0 && draft.length >= 3 && !shapeClosed;
      context.beginPath();
      context.arc(x * width, y * height, canClose ? 8 : 4, 0, Math.PI * 2);
      context.fillStyle = canClose ? "rgba(143, 214, 194, 0.35)" : DRAFT_COLOUR;
      context.fill();
      if (canClose) {
        context.strokeStyle = "#8fd6c2";
        context.stroke();
      }
    });
  }

  return start;
}

// Keep a point inside the picture, rounded to 4 decimals so the file stays tidy.
function toPart(value) {
  return Math.round(Math.min(1, Math.max(0, value)) * 10000) / 10000;
}

function tracePath(context, points, width, height) {
  context.beginPath();
  points.forEach(([x, y], index) => {
    if (index === 0) context.moveTo(x * width, y * height);
    else context.lineTo(x * width, y * height);
  });
}
