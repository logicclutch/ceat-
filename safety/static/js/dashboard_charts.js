// The dashboard's four charts, drawn like the Airport dashboard's, each with "Customise".
// Every number is a real alert from the event store. A quiet day draws empty charts.
import { KIND_NAMES, kindColour } from "./dom.js";
import { drawChart } from "./charts.js";

const KINDS = ["fire", "ppe", "zone", "forklift", "exit"];
const ALL_CAMERAS = "";
const CAMERA_KEY = "dashboard:camera";
const TOP_CAMERAS = 7;

// The camera of the big chart, or ALL_CAMERAS. Kept in this browser.
let chosenCamera = localStorage.getItem(CAMERA_KEY) ?? ALL_CAMERAS;
let latest = null; // the last summary, so the picker can redraw at once

export function showDashboardCharts(summary) {
  latest = summary;
  drawTrend(summary);
  drawCameras(summary.cameras);
  drawChecks(summary.today);
  drawDays(summary.last_7_days);
}

// The big chart: today's alerts in each hour, for the whole area or one camera.
function drawTrend(summary) {
  const camera = summary.cameras.find((each) => each.name === chosenCamera);
  const byHour = camera ? camera.by_hour : summary.today_by_hour;
  drawChart(document.getElementById("chart-trend"), {
    id: "dash-trend",
    title: "Alerts over the day",
    note: camera ? `${camera.name}, today from midnight` : "Every camera, today from midnight",
    labels: byHour.fire.map((_, hour) => `${String(hour).padStart(2, "0")}:00`),
    series: KINDS.map((kind) => ({ name: KIND_NAMES[kind], values: byHour[kind] })),
    colours: KINDS.map(kindColour),
    types: ["bars", "area", "line", "grid"],
    height: 300,
    picker: {
      label: "Camera",
      options: [
        { value: ALL_CAMERAS, text: "All cameras" },
        ...summary.cameras.map((each) => ({ value: each.name, text: each.name })),
      ],
      value: camera ? camera.name : ALL_CAMERAS,
      onChange: (name) => {
        chosenCamera = name;
        localStorage.setItem(CAMERA_KEY, name);
        drawTrend(latest);
      },
    },
  });
}

// Only cameras with alerts, the most first, so a quiet camera does not make the list long.
// After the busiest few, the rest are added up as one slice.
function drawCameras(cameras) {
  const busy = cameras
    .filter((camera) => camera.today.all > 0)
    .sort((a, b) => b.today.all - a.today.all);
  const shown = busy.slice(0, TOP_CAMERAS);
  const rest = busy.slice(TOP_CAMERAS);
  const labels = shown.map((camera) => camera.name);
  const values = shown.map((camera) => camera.today.all);
  if (rest.length > 0) {
    labels.push(`${rest.length} other cameras`);
    values.push(rest.reduce((sum, camera) => sum + camera.today.all, 0));
  }
  const quiet = cameras.length - busy.length;
  drawChart(document.getElementById("chart-cameras"), {
    id: "dash-cameras",
    title: "By camera, today",
    note: quiet > 0 ? `Cameras with alerts. ${quiet} had none.` : "Cameras with alerts",
    labels: labels.length > 0 ? labels : ["No alerts yet"],
    series: [{ name: "Alerts", values: values.length > 0 ? values : [0] }],
    types: ["ring", "pie", "rows", "bars"],
    unit: "alerts",
  });
}

function drawChecks(today) {
  drawChart(document.getElementById("chart-checks"), {
    id: "dash-checks",
    title: "By type, today",
    note: "Each kind of alert, from midnight",
    labels: KINDS.map((kind) => KIND_NAMES[kind]),
    series: [{ name: "Alerts", values: KINDS.map((kind) => today[kind]) }],
    // Bars lying down, so every kind's name has room to show.
    types: ["rows", "bars", "ring"],
  });
}

function drawDays(days) {
  drawChart(document.getElementById("chart-days"), {
    id: "dash-days",
    title: "Last 7 days",
    note: "One column a day, today last",
    labels: days.map((each) => dayName(each.day)),
    series: [{ name: "Alerts", values: days.map((each) => each.count) }],
    types: ["bars", "line", "area", "rows"],
  });
}

// "2026-12-24" becomes "Thu 24".
function dayName(isoDay) {
  const day = new Date(`${isoDay}T00:00`);
  return day.toLocaleDateString([], { weekday: "short", day: "numeric" });
}
