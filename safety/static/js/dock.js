// The floating buttons in the bottom right corner of every page:
//   - back to top, shown once the page is scrolled down,
//   - a bell with the number of today's alerts nobody has checked yet, which
//     opens a short list of them with their photos,
//   - a + button that opens quick actions: set-up pages and report downloads.
// Only one panel is open at a time. Escape, a click outside, or a link closes it.

import { getJson } from "./dom.js";
import { makeRow } from "./parts.js";

const REFRESH_EVERY_MS = 15000;
const LIST_LENGTH = 6;
const SHOW_TOP_AFTER_PX = 500;

const topButton = document.getElementById("dock-top");
const bell = document.getElementById("dock-bell");
const plus = document.getElementById("dock-plus");
const alertsPanel = document.getElementById("dock-alerts");
const menu = document.getElementById("dock-menu");
const badge = bell.querySelector(".dock-badge");

export function startDock() {
  topButton.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  window.addEventListener("scroll", () => {
    topButton.hidden = window.scrollY < SHOW_TOP_AFTER_PX;
  }, { passive: true });

  bell.addEventListener("click", () => toggle(bell, alertsPanel));
  plus.addEventListener("click", () => toggle(plus, menu));
  for (const link of document.querySelectorAll(".dock-panel a")) {
    link.addEventListener("click", closeAll);
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeAll();
  });
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".dock") && !event.target.closest(".photo-dialog")) closeAll();
  });
  // A review in the photo pop-up changes what is still unchecked.
  document.addEventListener("reviewed", refresh);

  refresh();
  setInterval(refresh, REFRESH_EVERY_MS);
}

function toggle(button, panel) {
  const opening = panel.hidden;
  closeAll();
  if (!opening) return;
  panel.hidden = false;
  button.setAttribute("aria-expanded", "true");
  button.classList.add("is-open");
}

function closeAll() {
  for (const [button, panel] of [[bell, alertsPanel], [plus, menu]]) {
    panel.hidden = true;
    button.setAttribute("aria-expanded", "false");
    button.classList.remove("is-open");
  }
}

// Count today's unchecked alerts for the badge, and list the newest of them.
async function refresh() {
  try {
    const [summary, events] = await Promise.all([
      getJson("/api/summary"),
      getJson("/api/events?limit=50"),
    ]);
    const waiting = summary.data.cameras.reduce((sum, camera) => sum + camera.waiting, 0);
    badge.textContent = waiting > 99 ? "99+" : String(waiting);
    badge.hidden = waiting === 0;
    bell.setAttribute("aria-label", waiting === 1 ? "1 new alert" : `${waiting} new alerts`);

    const today = new Date().toDateString();
    const unchecked = events.data
      .filter((event) => event.review === "new" && new Date(event.time).toDateString() === today)
      .slice(0, LIST_LENGTH);
    alertsPanel.querySelector(".dock-list").replaceChildren(
      ...unchecked.map((event) => makeRow(event, false)),
    );
    alertsPanel.querySelector(".empty").hidden = unchecked.length > 0;
  } catch {
    // Offline for a moment. The page's own status line says so; try again next time.
  }
}
