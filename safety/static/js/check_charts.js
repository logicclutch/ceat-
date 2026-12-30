// A check page's charts, drawn the same way as the dashboard's: today's alerts
// by hour, by camera, by shift and by type. Every number comes from /api/summary.
// Each kind of alert keeps its own colour, the same as on the tiles.

import { drawChart } from "./charts.js";
import { KIND_NAMES, kindColour } from "./dom.js";

const TOP_CAMERAS = 6;
const HOUR_TITLES = {
  forklift: "Near-misses by hour",
  exit: "Blocked exits by hour",
};
const NO_ALERTS = "No alerts yet";

export function showCheckCharts(section, summary, kinds) {
  const check = section.dataset.check;
  const colours = kinds.map(kindColour);
  const box = (name) => section.querySelector(`[data-chart="${name}"]`);
  const cameras = summary.cameras.filter((camera) => camera.checks.includes(check));
  const seriesOf = (valuesFor) =>
    kinds.map((kind) => ({ name: KIND_NAMES[kind], values: valuesFor(kind) }));

  drawChart(box("hours"), {
    id: `${check}-hours`,
    title: HOUR_TITLES[check] || "Alerts by hour",
    note: "Today, from midnight",
    labels: summary.today_by_hour[kinds[0]].map((_, hour) => `${String(hour).padStart(2, "0")}:00`),
    series: seriesOf((kind) => summary.today_by_hour[kind]),
    colours,
    types: ["bars", "area", "line"],
    height: 270,
  });

  const busy = busiestCameras(cameras, kinds);
  const quiet = cameras.length - busy.length;
  drawChart(box("cameras"), {
    id: `${check}-cameras`,
    title: "By camera, today",
    note: quiet > 0 ? `The busiest first. ${quiet} had none.` : "The busiest first",
    labels: busy.length > 0 ? busy.map((camera) => camera.name) : [NO_ALERTS],
    series: seriesOf((kind) => (busy.length > 0 ? busy.map((camera) => camera.today[kind]) : [0])),
    colours,
    types: ["rows", "bars"],
  });

  const now = summary.shifts[shiftNow(summary.shifts)];
  drawChart(box("shifts"), {
    id: `${check}-shifts`,
    title: "By shift, today",
    note: now ? `Shift ${now.name} is working now` : "",
    labels: summary.shifts.map((shift) => `${shift.name} · ${shift.start}`),
    series: seriesOf((kind) => summary.today_by_shift[kind]),
    colours,
    types: ["bars", "rows"],
  });

  const types = typeCounts(cameras, kinds);
  drawChart(box("types"), {
    id: `${check}-types`,
    title: "By type, today",
    note: "What the alerts were about",
    labels: types.length > 0 ? types.map((row) => row.label) : [NO_ALERTS],
    series: [{ name: "Alerts", values: types.length > 0 ? types.map((row) => row.count) : [0] }],
    colours: [colours[0]],
    types: ["rows", "bars", "ring"],
  });
}

// The cameras with alerts today, the most first.
function busiestCameras(cameras, kinds) {
  const totalOf = (camera) => kinds.reduce((sum, kind) => sum + camera.today[kind], 0);
  return cameras
    .filter((camera) => totalOf(camera) > 0)
    .sort((a, b) => totalOf(b) - totalOf(a))
    .slice(0, TOP_CAMERAS);
}

// Each alert label of these kinds today, e.g. "no vest", added up over the cameras.
function typeCounts(cameras, kinds) {
  const counts = new Map();
  for (const camera of cameras) {
    for (const row of camera.labels) {
      if (!kinds.includes(row.kind)) continue;
      counts.set(row.label, (counts.get(row.label) || 0) + row.count);
    }
  }
  return [...counts]
    .map(([label, count]) => ({ label, count }))
    .sort((a, b) => b.count - a.count);
}

// The index of the shift working now: the last one that has started today,
// or before the first start, the last shift of the day before.
function shiftNow(shifts) {
  const time = new Date().toTimeString().slice(0, 5);
  const started = shifts.filter((shift) => shift.start <= time);
  return started.length > 0 ? shifts.indexOf(started.at(-1)) : shifts.length - 1;
}
