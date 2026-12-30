// How people look on the forklift page. The server marks each person (see
// forklift_page.py): "near" when they are closer to a forklift than one
// forklift's width in the picture, or "driver" when they ride it.
// Near is red, the driver is grey, everyone else is green.

const RED = "#e2452c";
const GREEN = "#2fb36d";
const GREY = "#8a96a8";
const WHITE = "#ffffff";

// The box style for a marked person, or null for every other box.
export function forkliftPersonStyle(box) {
  if (box.driver) return { colour: GREY, text: WHITE, words: "DRIVER", lineWidth: 2 };
  if (box.near === true) return { colour: RED, text: WHITE, words: "NEAR FORKLIFT", lineWidth: 3 };
  if (box.near === false) return { colour: GREEN, text: WHITE, words: "CLEAR", lineWidth: 3 };
  return null;
}

// The warning at the bottom of the picture, or "" when nobody is near a forklift.
export function nearWarningText(boxes) {
  const people = boxes.filter((box) => box.near === true);
  if (people.length === 0) return "";
  const who = people.length === 1 ? "1 person" : `${people.length} people`;
  return `⚠ ${who} near a forklift`;
}

// The note beside the forklift video.
export const FORKLIFT_NOTE = "Orange boxes are forklifts. Red people are closer to a forklift "
  + "than one forklift's width in the picture. Green people are further away, and grey is "
  + "the driver. This is a guide for watching. Near-miss alerts measure metres on the "
  + "camera's floor map, and are listed on the dashboard.";
