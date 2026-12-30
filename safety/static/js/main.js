// Runs the parts every page shares: the page switch, the top bar and the greeting.

import { startAlerts } from "./alerts.js";
import { startCameras } from "./cameras.js";
import { startCheck, stopCheck } from "./check.js";
import { startDock } from "./dock.js";
import { getJson } from "./dom.js";
import { startGrid, stopGrid } from "./grid.js";
import { startExits } from "./exits.js";
import { startFloor } from "./floor.js";
import { startReplay, stopReplay } from "./replay.js";
import { startReports } from "./reports.js";
import { startTheme } from "./theme.js";
import { startTrends } from "./trends.js";
import { startTracking3d, stopTracking3d } from "./tracking3d.js";
import { startUsers } from "./users.js";
import { startZones } from "./zones.js";

const PAGES = {
  "#alerts": { id: "alerts-page", title: "Dashboard" },
  "#grid": { id: "grid-page", title: "Camera grid" },
  "#fire": { id: "fire-page", title: "Fire & smoke" },
  "#ppe": { id: "ppe-page", title: "PPE & restricted areas" },
  "#forklift": { id: "forklift-page", title: "Forklift near-misses" },
  "#exit": { id: "exit-page", title: "Blocked exits" },
  "#trends": { id: "trends-page", title: "Trends & audits" },
  "#tracking3d": { id: "tracking3d-page", title: "3D tracking" },
  "#reports": { id: "reports-page", title: "Reports" },
  "#cameras": { id: "cameras-page", title: "Cameras" },
  "#zones": { id: "zones-page", title: "Restricted areas" },
  "#floor": { id: "floor-page", title: "Floor maps" },
  "#exit-zones": { id: "exit-zones-page", title: "Exit zones" },
  "#users": { id: "users-page", title: "Users" },
};
const ROLE_NAMES = { viewer: "Viewer", supervisor: "Supervisor", admin: "Admin" };
const ONE_MINUTE_MS = 60000;

let person = null; // the signed-in person, once the server has said who it is

// The Users page is for admins. Anyone else, or anyone before the server has answered,
// sees the dashboard instead.
function pageHash() {
  if (!PAGES[location.hash]) return "#alerts";
  if (location.hash === "#users" && person?.role !== "admin") return "#alerts";
  return location.hash;
}

function showPage() {
  const hash = pageHash();
  const open = document.getElementById(PAGES[hash].id);

  for (const [pageHash, page] of Object.entries(PAGES)) {
    document.getElementById(page.id).hidden = pageHash !== hash;
  }
  for (const link of document.querySelectorAll(".side-link")) {
    if (link.getAttribute("href") === hash) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  }
  document.getElementById("page-title").textContent = PAGES[hash].title;
  document.title = `${PAGES[hash].title} | CEAT Safety Watch`;

  // A check page asks the server for its alerts, and plays its video, only while it is open.
  if (open.classList.contains("check-page")) {
    startCheck(open);
    startReplay(open);
  } else {
    stopCheck();
    stopReplay();
  }
  // The set-up pages load camera pictures, so only start them when they are opened.
  if (hash === "#cameras") startCameras();
  if (hash === "#zones") startZones();
  if (hash === "#floor") startFloor();
  if (hash === "#exit-zones") startExits();
  if (hash === "#trends") startTrends();
  // The 3D page runs a drawing loop and 3 videos, so stop it when another page opens.
  if (hash === "#tracking3d") startTracking3d();
  else stopTracking3d();
  // The grid asks for every camera's picture all the time, so stop it when another page opens.
  if (hash === "#grid") startGrid();
  else stopGrid();
  if (hash === "#reports") startReports();
  if (hash === "#users") startUsers(person.email);
}

async function showPerson() {
  const { user } = (await getJson("/api/session")).data;
  if (!user) return; // getJson has already sent the browser to the sign-in page
  person = user;
  // style.css hides the buttons this role cannot use.
  document.body.dataset.role = user.role;
  document.getElementById("user-name").textContent = user.name;
  document.getElementById("user-email").textContent = user.email;
  document.getElementById("user-role").textContent = ROLE_NAMES[user.role] ?? user.role;
  document.getElementById("user-initial").textContent = user.name.charAt(0).toUpperCase();
  document.getElementById("greeting").textContent = `${user.name}.`;
  // An admin who opened the page on #users was shown the dashboard until now.
  if (location.hash === "#users") showPage();
}

// The date in the top bar and "Good morning" change over the day, so check every minute.
function showTimeOfDay() {
  const now = new Date();
  document.getElementById("today-date").textContent = now.toLocaleDateString([], {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });

  const hour = now.getHours();
  let hello = "Good evening,";
  if (hour < 12) hello = "Good morning,";
  else if (hour < 17) hello = "Good afternoon,";
  document.getElementById("hello").textContent = hello;
}

async function signOut() {
  try {
    await fetch("/api/logout", { method: "POST" });
  } finally {
    location.replace("/login.html");
  }
}

// Full screen is handy on a control-room screen.
function toggleFullScreen() {
  if (document.fullscreenElement) {
    document.exitFullscreen();
  } else {
    document.documentElement.requestFullscreen();
  }
}

document.getElementById("sign-out").addEventListener("click", signOut);
document.getElementById("full-screen").addEventListener("click", toggleFullScreen);
document.addEventListener("fullscreenchange", () => {
  const isFull = Boolean(document.fullscreenElement);
  document.getElementById("full-screen").setAttribute("aria-pressed", String(isFull));
});
window.addEventListener("hashchange", showPage);

// A click on the dark area around the photo closes it. Every page can open it.
const photoDialog = document.getElementById("photo-dialog");
photoDialog.addEventListener("click", (event) => {
  if (event.target === photoDialog) photoDialog.close();
});

showPage();
showTimeOfDay();
setInterval(showTimeOfDay, ONE_MINUTE_MS);
showPerson().catch(() => {}); // if the server is down, the alerts part says so
startAlerts();
startDock();
startTheme();
