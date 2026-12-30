// Small helpers shared by every page.

export const KIND_NAMES = {
  fire: "Fire & smoke",
  ppe: "PPE",
  zone: "Restricted area",
  forklift: "Near-miss",
  exit: "Blocked exit",
  other: "Other",
};

// The colour of each kind of alert. It is set once, in style.css (--fire, --ppe and so on),
// and read here, so charts, tiles and boxes always match.
export function kindColour(kind) {
  return getComputedStyle(document.documentElement).getPropertyValue(`--${kind}`).trim();
}

const COUNT_MS = 700;

// Show a whole number on the page, counting up (or down) to it from the number shown now.
// People who ask their system for less motion see the new number at once.
export function countTo(element, target) {
  const start = Number(element.textContent) || 0;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (start === target || still) {
    element.textContent = target;
    return;
  }
  const began = performance.now();
  const step = (now) => {
    const part = Math.min(1, (now - began) / COUNT_MS);
    const eased = 1 - (1 - part) ** 3; // fast at first, slow at the end
    element.textContent = Math.round(start + (target - start) * eased);
    if (part < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// Make an element. Text is set with textContent, so it is never read as HTML.
export function el(tag, className = "", text = "") {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

export async function getJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  return readResponse(response);
}

export async function sendJson(url, method, body) {
  const response = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return readResponse(response);
}

// A picture (e.g. a JPEG) as a blob. A refusal comes back as JSON, like any other answer.
export async function fetchPicture(url, options = {}) {
  const response = await fetch(url, { cache: "no-store", ...options });
  if (!response.ok) await readResponse(response); // throws with the server's message
  return response.blob();
}

async function readResponse(response) {
  // 401 means the sign-in has ended, e.g. after 12 hours or a server restart.
  if (response.status === 401) location.replace("/login.html");

  let body = null;
  try {
    body = await response.json();
  } catch {
    // Not JSON. The status code below is enough.
  }
  if (!response.ok) {
    throw new Error(errorMessage(body, response.status));
  }
  return body;
}

function errorMessage(body, status) {
  const detail = body && body.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) return detail[0].msg;
  return `The server answered with error ${status}.`;
}

// "no helmet" becomes "No helmet".
export function labelText(label) {
  return label.charAt(0).toUpperCase() + label.slice(1);
}

export function clock(date) {
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function timeAgo(isoTime) {
  const minutes = Math.floor((Date.now() - new Date(isoTime).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "1 day ago" : `${days} days ago`;
}
