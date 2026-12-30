// Pieces the dashboard and the check pages both show:
// a number tile, an alert row and the photo pop-up.

import { KIND_NAMES, clock, countTo, el, labelText, timeAgo } from "./dom.js";
import { showReview } from "./review.js";

const REVIEW_MARKS = { confirmed: "Confirmed", false_alarm: "False alarm" };

// tile is an element with a .tile-number and a .trend inside it.
export function showTile(tile, today, yesterday) {
  const change = today - yesterday;
  const trend = tile.querySelector(".trend");
  countTo(tile.querySelector(".tile-number"), today);
  trend.textContent = changeText(change);
  trend.dataset.direction = direction(change);
}

function changeText(change) {
  if (change === 0) return "Same as yesterday";
  const arrow = change > 0 ? "↑" : "↓";
  return `${arrow} ${Math.abs(change)} vs yesterday`;
}

function direction(change) {
  if (change > 0) return "up";
  if (change < 0) return "down";
  return "same";
}

// Tells events apart, so a list can mark the ones that are new since the last refresh.
export function eventKey(event) {
  return String(event.id);
}

export function makeRow(event, isNew) {
  const row = el("li");
  if (isNew) row.classList.add("is-new");
  row.classList.toggle("is-false-alarm", event.review === "false_alarm");

  const button = el("button", "event");
  button.type = "button";
  button.addEventListener("click", () => openPhoto(event));

  const thumb = el("img", "thumb");
  thumb.alt = "";
  thumb.loading = "lazy";
  if (event.photo_url) thumb.src = event.photo_url;

  const tag = el("span", "tag", KIND_NAMES[event.kind]);
  tag.dataset.kind = event.kind;

  // One event can hold several alerts, e.g. the same smoke seen again a minute later.
  const alerts = event.alerts > 1 ? ` · ${event.alerts} alerts` : "";
  const main = el("span", "event-main");
  main.append(
    tag,
    el("strong", "event-label", labelText(event.label)),
    el("span", "event-where", `${event.camera} · ${event.area}${alerts}`),
  );
  if (REVIEW_MARKS[event.review]) {
    const mark = el("span", "review-mark", REVIEW_MARKS[event.review]);
    mark.dataset.review = event.review;
    main.append(mark);
  }

  const when = el("span", "event-when");
  when.append(el("time", "", clock(new Date(event.time))), el("span", "", timeAgo(event.time)));
  when.querySelector("time").dateTime = event.time;

  button.append(thumb, main, when);
  row.append(button);
  return row;
}

export function openPhoto(event) {
  const photo = document.getElementById("dialog-photo");
  photo.hidden = !event.photo_url;
  if (event.photo_url) photo.src = event.photo_url;
  photo.alt = `Photo of the alert: ${event.label}`;

  document.getElementById("dialog-title").textContent = labelText(event.label);
  const when = new Date(event.time).toLocaleString();
  document.getElementById("dialog-meta").textContent =
    `${event.camera} · ${event.area} · ${when} · score ${event.score}`;
  showReview(event);
  document.getElementById("photo-dialog").showModal();
}
