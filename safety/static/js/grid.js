// The Camera grid page: every camera live, 2, 4, 8 or 16 to a screen.
// Each tile asks the server for its camera's newest picture again and again
// while the page is open. More cameras than tiles: the arrows page through them.

import { el, getJson } from "./dom.js";

const SIZES = [2, 4, 8, 16];
const SIZE_KEY = "grid-size";
const WAIT_MS = { 2: 250, 4: 250, 8: 400, 16: 600 }; // more tiles, fewer asks each
const RETRY_MS = 2000; // a camera that is connecting or broken is asked less often

const grid = document.getElementById("camera-grid");
const status = document.getElementById("grid-status");
const pager = document.getElementById("grid-pager");
const pageText = document.getElementById("grid-page-text");

let cameras = [];
let size = Number(localStorage.getItem(SIZE_KEY)) || 4;
let page = 0;
let round = 0; // goes up whenever the tiles change, so old picture loops stop
let started = false;

export async function startGrid() {
  if (!started) {
    started = true;
    wireControls();
  }
  showSize();
  try {
    cameras = (await getJson("/api/grid")).data;
  } catch (error) {
    status.textContent = `Could not load the cameras: ${error.message}`;
    return;
  }
  drawTiles();
}

export function stopGrid() {
  round += 1;
  closeBig();
}

function wireControls() {
  for (const button of document.querySelectorAll("#grid-sizes button")) {
    button.addEventListener("click", () => {
      size = Number(button.dataset.size);
      localStorage.setItem(SIZE_KEY, String(size));
      page = 0;
      showSize();
      drawTiles();
    });
  }
  document.getElementById("grid-back").addEventListener("click", () => turnPage(-1));
  document.getElementById("grid-next").addEventListener("click", () => turnPage(1));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeBig();
  });
}

function showSize() {
  if (!SIZES.includes(size)) size = 4;
  grid.dataset.size = String(size);
  for (const button of document.querySelectorAll("#grid-sizes button")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.size) === size));
  }
}

function pageCount() {
  return Math.max(1, Math.ceil(cameras.length / size));
}

function turnPage(step) {
  page = (page + step + pageCount()) % pageCount();
  drawTiles();
}

function drawTiles() {
  round += 1;
  const shown = cameras.slice(page * size, page * size + size);
  grid.replaceChildren(...shown.map((camera) => makeTile(camera, round)));

  pager.hidden = pageCount() <= 1;
  pageText.textContent = `${page + 1} / ${pageCount()}`;
  if (cameras.length === 0) {
    status.textContent = "No cameras yet. Add one on the Cameras page.";
  } else {
    const first = page * size + 1;
    const last = page * size + shown.length;
    status.textContent = `Showing cameras ${first} to ${last} of ${cameras.length}.`;
  }
}

function makeTile(camera, myRound) {
  const picture = el("img");
  picture.alt = `Live picture from ${camera.name}`;
  picture.hidden = true;
  const caption = el("figcaption");
  caption.append(el("span", "grid-dot"), el("span", "", `${camera.name} · ${camera.area}`));
  const note = el("span", "grid-note", "Connecting…");

  const tile = el("figure", "grid-tile");
  tile.tabIndex = 0;
  tile.dataset.state = "connecting";
  tile.append(picture, note, caption);
  tile.addEventListener("click", () => toggleBig(tile));
  tile.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      toggleBig(tile);
    }
  });

  keepFresh(camera.name, tile, picture, note, myRound);
  return tile;
}

// Ask for the newest picture, show it, wait a little, and ask again,
// until the tiles are drawn again or the page is closed.
async function keepFresh(name, tile, picture, note, myRound) {
  let shownUrl = null;
  while (myRound === round) {
    let wait = WAIT_MS[size];
    try {
      const response = await fetch(`/api/grid/${encodeURIComponent(name)}/picture`, {
        cache: "no-store",
      });
      if (response.status === 401) {
        location.replace("/login.html");
        return;
      }
      if (response.ok) {
        const url = URL.createObjectURL(await response.blob());
        if (myRound !== round) {
          URL.revokeObjectURL(url);
          break;
        }
        picture.src = url;
        picture.hidden = false;
        if (shownUrl) URL.revokeObjectURL(shownUrl);
        shownUrl = url;
        tile.dataset.state = "live";
      } else {
        const state = response.headers.get("X-Grid-State") === "failed" ? "failed" : "connecting";
        tile.dataset.state = state;
        note.textContent = state === "failed" ? "No picture from this camera." : "Connecting…";
        wait = RETRY_MS;
      }
    } catch {
      tile.dataset.state = "failed";
      note.textContent = "The server did not answer.";
      wait = RETRY_MS;
    }
    await new Promise((resolve) => setTimeout(resolve, wait));
  }
  if (shownUrl) URL.revokeObjectURL(shownUrl);
}

function toggleBig(tile) {
  const isBig = tile.classList.contains("big");
  closeBig();
  if (!isBig) tile.classList.add("big");
}

function closeBig() {
  for (const tile of grid.querySelectorAll(".grid-tile.big")) tile.classList.remove("big");
}
