// The review buttons in the photo pop-up: is this alert right, or a false alarm?
// Audit reports count only the events marked right. Clicking a pressed button again
// takes the review back.

import { sendJson } from "./dom.js";

const confirmButton = document.getElementById("mark-right");
const falseButton = document.getElementById("mark-false");
const stateLine = document.getElementById("dialog-review");

let shown = null; // the event in the pop-up

export function showReview(event) {
  shown = event;
  draw();
}

function draw() {
  confirmButton.setAttribute("aria-pressed", String(shown.review === "confirmed"));
  falseButton.setAttribute("aria-pressed", String(shown.review === "false_alarm"));
  stateLine.dataset.review = shown.review;
  stateLine.textContent = reviewText(shown);
}

function reviewText(event) {
  if (event.review === "confirmed") return `Confirmed by ${event.reviewed_by}.`;
  if (event.review === "false_alarm") return `Marked as a false alarm by ${event.reviewed_by}.`;
  // A viewer cannot mark alerts (main.js puts the role on <body>), so do not ask them.
  if (document.body.dataset.role === "viewer") return "Not reviewed yet.";
  return "Not reviewed yet. Is this alert right?";
}

async function setReview(review) {
  const choice = shown.review === review ? "new" : review;
  const event = shown;
  confirmButton.disabled = true;
  falseButton.disabled = true;
  try {
    const url = `/api/events/${event.id}/review`;
    const saved = (await sendJson(url, "POST", { review: choice })).data;
    // The pop-up may show another event by now.
    if (shown === event) {
      shown = saved;
      draw();
    }
    // The open page counts and lists reviews, so it reloads.
    document.dispatchEvent(new CustomEvent("reviewed"));
  } catch (error) {
    stateLine.textContent = `Not saved: ${error.message}`;
  } finally {
    confirmButton.disabled = false;
    falseButton.disabled = false;
  }
}

confirmButton.addEventListener("click", () => setReview("confirmed"));
falseButton.addEventListener("click", () => setReview("false_alarm"));
