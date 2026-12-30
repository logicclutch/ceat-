// The exit zones page (Check 4): draw around each exit, and take each camera's clear photo.
// Check 4 compares every picture with the clear photo, so take it when all exits are clear.

import { clock, sendJson } from "./dom.js";
import { makeZoneEditor } from "./zones.js";

const section = document.getElementById("exit-zones-page");
const part = (name) => section.querySelector(`[data-part="${name}"]`);

let camera = null; // the camera picked in the editor

export const startExits = makeZoneEditor(section, {
  check: "exit",
  field: "exit_zones",
  url: "exit-zones",
  word: "zone",
  colour: "#c23a7c",
  fill: "rgba(194, 58, 124, 0.22)",
  noCameras: "No camera uses Check 4 yet. Add one on the Cameras page.",
  onSelect: showClearPhoto,
});

part("take-photo").addEventListener("click", takeClearPhoto);
// The photo file can go missing, e.g. when someone deletes it. Then show none.
part("clear-thumb").addEventListener("error", () => { part("clear-thumb").hidden = true; });

function showClearPhoto(next, note = "") {
  camera = next;
  const thumb = part("clear-thumb");
  part("take-photo").disabled = camera === null;

  if (camera === null) {
    thumb.hidden = true;
    thumb.removeAttribute("src");
    part("clear-time").textContent = "Pick a camera first.";
    return;
  }
  if (camera.clear_photo_time === null) {
    thumb.hidden = true;
    thumb.removeAttribute("src");
    part("clear-time").textContent = "None yet. Check 4 skips this camera until it has one.";
    return;
  }
  const name = encodeURIComponent(camera.name);
  // The time in the address makes the browser fetch the new photo after each new one.
  const time = encodeURIComponent(camera.clear_photo_time);
  thumb.src = `/api/cameras/${name}/clear-photo?time=${time}`;
  thumb.hidden = false;
  const taken = new Date(camera.clear_photo_time).toLocaleString([], {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
  part("clear-time").textContent = `Taken ${taken}. ${note}`.trim();
}

async function takeClearPhoto() {
  if (!camera) return;
  const question = `Is every exit on ${camera.name} clear right now?\n\n`
    + "Check 4 compares every picture with this photo, so anything in the way now "
    + "will look normal to it later.";
  if (!confirm(question)) return;

  // Kept apart from `camera`, which changes if someone picks another camera while we wait.
  const target = camera;
  part("take-photo").disabled = true;
  try {
    const url = `/api/cameras/${encodeURIComponent(target.name)}/clear-photo`;
    const result = await sendJson(url, "POST");
    target.clear_photo_time = result.data.clear_photo_time;
    if (target === camera) showClearPhoto(target, "Check 4 uses it from its next look.");
  } catch (error) {
    if (target !== camera) return;
    part("clear-time").textContent = `Not taken at ${clock(new Date())}: ${error.message}`;
    part("take-photo").disabled = false;
  }
}
