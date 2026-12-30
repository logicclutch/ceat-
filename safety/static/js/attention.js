// The dashboard's "Needs attention" box, like the Airport one: today's alerts that nobody
// has marked as confirmed or false alarm yet. Each opens its photo, where it can be marked.
import { clock, el, labelText } from "./dom.js";
import { openPhoto } from "./parts.js";

const CHECK_ICON = '<path d="M12 3.5 2.5 20h19L12 3.5zM12 10v4.5M12 17.2v.3"/>';
const CLEAR_ICON = '<path d="M5 12.5l4.5 4.5L19 7.5"/>';

// events: the newest alerts, newest first, as /api/events gives them.
export function showAttention(events) {
  const today = new Date().toDateString();
  const waiting = events.filter(
    (event) => event.review === "new" && new Date(event.time).toDateString() === today,
  );

  const box = document.getElementById("attention");
  const heading = el("h2");
  box.classList.toggle("clear", waiting.length === 0);
  if (waiting.length === 0) {
    heading.append(makeIcon(CLEAR_ICON), "All clear");
    box.replaceChildren(heading, el("p", "muted", "No alert from today is waiting for a review."));
    return;
  }

  heading.append(makeIcon(CHECK_ICON), `Needs attention (${waiting.length})`);
  const list = el("ul");
  list.append(...waiting.map(makeItem));
  box.replaceChildren(heading, list);
}

// "Smoke on fire_test (Mixing) at 15:19. Open photo →"
function makeItem(event) {
  const time = clock(new Date(event.time));
  const where = `${event.camera} (${event.area})`;
  const item = el("li", "", `${labelText(event.label)} on ${where} at ${time}.`);
  const open = el("button", "attention-open", "Open photo");
  open.type = "button";
  open.addEventListener("click", () => openPhoto(event));
  item.append(" ", open);
  return item;
}

function makeIcon(path) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  // The paths are fixed text written above, never data from the server.
  svg.innerHTML = path;
  return svg;
}
