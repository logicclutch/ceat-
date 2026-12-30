// How people and restricted areas look on the PPE page. The server marks each
// person (see ppe_page.py) with:
//   missing: what they are missing for their area, or null when not checked
//   zones:   the restricted areas their feet are in
// A person with a problem is red and named, e.g. "IN PRESS 4 · NO HELMET".
// A person wearing everything is green, "PPE OK". A person who was not
// checked and is in no zone keeps the plain person box.

const RED = "#e2452c";
const GREEN = "#2fb36d";
const AMBER = "#f5a623";
const DARK = "#0f1b2d";
const WHITE = "#ffffff";

// The box style for a marked person, or null for every other box.
export function personStyle(box) {
  if (!Array.isArray(box.zones)) return null;
  const missing = box.missing || [];
  const problems = [
    ...box.zones.map((name) => `IN ${name.toUpperCase()}`),
    ...missing.map((item) => `NO ${item.toUpperCase()}`),
  ];
  if (problems.length > 0) {
    return { colour: RED, text: WHITE, words: problems.join(" · "), lineWidth: 3 };
  }
  if (Array.isArray(box.missing)) {
    return { colour: GREEN, text: WHITE, words: "PPE OK", lineWidth: 3 };
  }
  return null;
}

// How a restricted area looks: red when someone stands in it, amber when empty.
export function noGoStyle(zone, boxes) {
  const someoneInside = boxes.some(
    (box) => Array.isArray(box.zones) && box.zones.includes(zone.name),
  );
  if (someoneInside) return { colour: RED, text: WHITE, words: "PERSON INSIDE" };
  return { colour: AMBER, text: DARK, words: "RESTRICTED" };
}

// The warning at the bottom of the picture, or "" when nobody has a problem.
export function warningText(boxes) {
  const inZone = boxes.filter((box) => Array.isArray(box.zones) && box.zones.length > 0);
  const noPpe = boxes.filter((box) => Array.isArray(box.missing) && box.missing.length > 0);
  const parts = [];
  if (inZone.length > 0) parts.push(`${people(inZone.length)} in a restricted area`);
  if (noPpe.length > 0) parts.push(`${people(noPpe.length)} without PPE`);
  return parts.length > 0 ? `⚠ ${parts.join(" · ")}` : "";
}

function people(count) {
  return count === 1 ? "1 person" : `${count} people`;
}

export const WARNING_COLOURS = { colour: RED, text: WHITE };

// The note beside the PPE video, with what this camera's area needs.
export function ppeNote(found) {
  const needed = found.required || [];
  const area = needed.length > 0
    ? `This camera's area needs: ${needed.join(", ")}.`
    : "This camera's area needs no PPE, so people are not checked.";
  const zones = (found.zones || []).length > 0
    ? "Amber shapes are restricted areas. They turn red when someone's feet are inside. "
    : "This camera has no restricted areas. Draw them on the Restricted areas page. ";
  return `${area} Red boxes are people missing PPE or inside a restricted area, with the reason. `
    + "Green boxes are people wearing it all. Orange people are too far away to check. "
    + zones + "Alerts are listed on the dashboard.";
}
