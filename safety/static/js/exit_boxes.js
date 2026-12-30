// How exit zones look on the exit page. The server says, for each look, how
// much of each zone has changed since the clear photo (see exit_page.py).
// A blocked zone is red, a clear zone green, and a zone people hide is grey.

const RED = "#e2452c";
const GREEN = "#2fb36d";
const GREY = "#8a96a8";
const WHITE = "#ffffff";

// Draw each zone of one look. `toScreen` turns a point (0 to 1) into canvas pixels.
// `drawTag` is the page's own tag drawer, so all tags look the same.
// Draw each zone as a see-through shape with its name. `styleOf(zone)` gives its
// colour and words, so the PPE page can draw its restricted areas the same way.
export function drawZones(pen, zones, toScreen, drawTag, styleOf) {
  for (const zone of zones) {
    const style = styleOf(zone);
    const corners = zone.points.map(toScreen);
    pen.beginPath();
    corners.forEach(([x, y], i) => (i === 0 ? pen.moveTo(x, y) : pen.lineTo(x, y)));
    pen.closePath();
    pen.globalAlpha = 0.18;
    pen.fillStyle = style.colour;
    pen.fill();
    pen.globalAlpha = 1;
    pen.lineWidth = 3;
    pen.strokeStyle = style.colour;
    pen.stroke();

    const left = Math.min(...corners.map(([x]) => x));
    const top = Math.min(...corners.map(([, y]) => y));
    drawTag(pen, `${zone.name}: ${style.words}`, left, top + 4, style, 12);
  }
}

// How an exit zone looks: blocked, clear, or hidden by people.
export function exitZoneStyle(zone) {
  if (zone.part === null) return { colour: GREY, text: WHITE, words: "HIDDEN BY PEOPLE" };
  const percent = `${Math.round(zone.part * 100)}%`;
  if (zone.blocked) return { colour: RED, text: WHITE, words: `BLOCKED ${percent}` };
  return { colour: GREEN, text: WHITE, words: `CLEAR ${percent}` };
}

// The warning at the bottom of the picture, or "" when every zone is clear.
export function exitWarningText(look) {
  if (look.view_changed) return "⚠ The view changed a lot. Lights off, or the camera moved?";
  const blocked = (look.zones || []).filter((zone) => zone.blocked);
  if (blocked.length === 0) return "";
  return `⚠ Blocked: ${blocked.map((zone) => zone.name).join(", ")}`;
}

// The notes beside the exit video.
export const EXIT_NOTE = "Each exit zone is compared with the camera's clear photo. Red means "
  + "enough of it changed to count as blocked, green means clear, and grey means people "
  + "hide it, so it is not judged. People are found and left out. An alert needs the zone "
  + "blocked for 9 of 10 minutes, so short stops do not alert. Alerts are on the dashboard.";

export const EXIT_LIVE_NOTE = "Zone checks are shown on recorded videos. For a live camera, "
  + "Check 4 compares it with its clear photo every 10 seconds, and blocked exits are "
  + "listed on the dashboard.";
