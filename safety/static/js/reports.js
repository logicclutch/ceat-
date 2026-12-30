// The Reports page, made like the Airport project's one: pick a camera, a check and a period,
// look at the numbers, then download them. Every number comes from alerts the checks saved.

import { drawChart } from "./charts.js";
import { KIND_NAMES, el, getJson, labelText } from "./dom.js";

const ALL = "";
const CHECK_NAMES = {
  "": "All checks",
  fire: "Fire & smoke",
  ppe: "PPE missing",
  zone: "In a restricted area",
  forklift: "Forklift near-misses",
  exit: "Blocked exits",
};
const REVIEW_NAMES = { new: "Not reviewed", confirmed: "Confirmed", false_alarm: "False alarm" };

// The tiles under "Chart type". A tile draws every graph in its shape, where the graph can take
// it. "Best fit" leaves each graph in the shape that suits its numbers.
const SHAPES = [
  { type: "", name: "Best fit", drawing: "M12 4l1.8 5.2L19 11l-5.2 1.8L12 18l-1.8-5.2L5 11"
    + "l5.2-1.8zM19 16v4M17 18h4" },
  { type: "line", name: "Line", drawing: "M4 16l5-6 4 3 7-8" },
  { type: "area", name: "Filled line", drawing: "M4 19v-4l5-6 4 3 7-8v15z" },
  { type: "bars", name: "Columns", drawing: "M6 20v-7M12 20V5M18 20v-11" },
  { type: "rows", name: "Bars", drawing: "M4 6h15M4 12h9M4 18h12" },
  { type: "ring", name: "Doughnut", drawing: "M4 12a8 8 0 1 0 16 0a8 8 0 1 0-16 0M9 12a3 3 0 1 0 "
    + "6 0a3 3 0 1 0-6 0" },
  { type: "pie", name: "Pie", drawing: "M12 5a8 8 0 1 0 8 8h-8zM15 3a6 6 0 0 1 6 6h-6z" },
  { type: "grid", name: "Heat grid", drawing: "M4 4h4v4H4zM10 4h4v4h-4zM16 4h4v4h-4zM4 10h4v4H4z"
    + "M10 10h4v4h-4zM16 10h4v4h-4zM4 16h4v4H4zM10 16h4v4h-4zM16 16h4v4h-4z" },
  { type: "table", name: "Table", drawing: "M4 5h16v14H4zM4 10h16M4 14.5h16M10 5v14" },
];
const SHAPE_KEY = "reports:shape";
const SVG = "http://www.w3.org/2000/svg";

const form = document.getElementById("report-choices");
const byId = (id) => document.getElementById(id);

let started = false;
let chosenShape = localStorage.getItem(SHAPE_KEY) ?? "";
if (!SHAPES.some((tile) => tile.type === chosenShape)) chosenShape = "";
let charts = []; // [box, chart] for every graph of the report on screen
const PICK_DATES = "dates";
const AUDIT_MIN_DAYS = 7;
let lastRequest = 0; // an older answer that arrives late is thrown away

export async function startReports() {
  if (!started) {
    started = true;
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      showReport();
    });
    byId("report-days").addEventListener("change", showDates);
    drawShapeTiles();
  }
  // Nobody can pick a day that has not happened yet.
  const today = isoToday();
  byId("report-start").max = today;
  byId("report-end").max = today;
  await fillCameras();
}

// "All cameras", then every camera. The camera picked before stays picked.
async function fillCameras() {
  const select = byId("report-camera");
  const picked = select.value;
  let cameras = [];
  try {
    cameras = (await getJson("/api/cameras")).data;
  } catch (error) {
    byId("report-error").textContent = `Could not load the cameras. ${error.message}`;
    return;
  }
  const options = [new Option("All cameras", ALL)];
  for (const camera of cameras) {
    options.push(new Option(`${camera.name} (${camera.area})`, camera.name));
  }
  select.replaceChildren(...options);
  select.value = cameras.some((camera) => camera.name === picked) ? picked : ALL;
}

// "Pick dates" shows the From and To boxes. The other periods hide them.
function showDates() {
  byId("report-dates").hidden = byId("report-days").value !== PICK_DATES;
}

function isoToday() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function chosen() {
  return {
    camera: form.elements.camera.value,
    check: form.elements.check.value,
    days: form.elements.days.value,
    start: form.elements.start.value,
    end: form.elements.end.value,
    confirmed: form.elements.confirmed.value === "true",
  };
}

// What is wrong with the picked dates, or "" if nothing. The server checks again.
function datesProblem(choice) {
  if (choice.days !== PICK_DATES) return "";
  if (!choice.start || !choice.end) return "Pick a From date and a To date.";
  if (choice.start > choice.end) return "The From date is after the To date.";
  return "";
}

// The period part of an address: the last few days, or a start and an end date
function period(choice) {
  if (choice.days === PICK_DATES) return { start: choice.start, end: choice.end };
  return { days: choice.days };
}

// The address of the report, or of its CSV, for the choices
function address(choice, path) {
  const query = new URLSearchParams(period(choice));
  if (choice.camera !== ALL) query.set("camera", choice.camera);
  if (choice.check !== ALL) query.set("check", choice.check);
  if (path === "/api/report" && choice.confirmed) query.set("confirmed_only", "true");
  return `${path}?${query}`;
}

async function showReport() {
  const choice = chosen();
  const button = form.querySelector(".report-button");
  const problem = datesProblem(choice);
  byId("report-error").textContent = problem;
  if (problem) return;
  const request = ++lastRequest;
  button.disabled = true;
  button.textContent = "Working it out...";
  try {
    const report = (await getJson(address(choice, "/api/report"))).data;
    if (request === lastRequest) drawReport(report, choice);
  } catch (error) {
    if (request === lastRequest) byId("report-error").textContent = error.message;
  }
  button.disabled = false;
  button.textContent = "Show report";
}

function drawReport(report, choice) {
  const camera = choice.camera === ALL ? "All cameras" : choice.camera;
  byId("report-title").textContent = `${CHECK_NAMES[choice.check]} · ${camera}`;
  byId("report-for").textContent = `${longDay(report.first_day)} to ${longDay(report.last_day)}`
    + (choice.confirmed ? ". Charts count confirmed alerts only."
      : ". Charts leave out false alarms.");
  byId("report-csv").href = address(choice, "/api/report.csv");
  // The audit files count the same days. They need a week or more for the 7-day average.
  const audit = new URLSearchParams({ start: report.first_day, end: report.last_day });
  const auditFits = report.days >= AUDIT_MIN_DAYS;
  byId("report-audit-pdf").href = `/api/report.pdf?${audit}`;
  byId("report-audit-excel").href = `/api/report.xlsx?${audit}`;
  byId("report-audit-pdf").hidden = !auditFits;
  byId("report-audit-excel").hidden = !auditFits;
  byId("report-audit-help").hidden = !auditFits;

  const body = byId("report-body");
  if (report.totals.alerts === 0) {
    charts = [];
    body.replaceChildren(el("p", "empty-report", "No alerts were saved for these choices."));
  } else {
    charts = makeCharts(report).map((chart) => [el("article", "chart"), chart]);
    const graphs = el("div", "report-charts");
    graphs.append(...charts.map(([box]) => box));
    body.replaceChildren(
      summary(report.totals),
      el("h3", "", "Day by day"),
      dateTable(report.by_date),
      el("h3", "", "Charts"),
      graphs,
      el("h3", "", `Newest alerts (${Math.min(report.events.length, report.totals.alerts)})`),
      alertTable(report.events),
    );
    drawGraphs();
  }
  byId("report").hidden = false;
}

// One row for each day of the report, newest first: every alert, by check and by review.
function dateTable(rows) {
  // Short headings, so all the columns fit next to the charts.
  const columns = [
    ["Alerts", "alerts"],
    ["Fire", "fire"],
    ["PPE", "ppe"],
    ["Restricted", "zone"],
    ["Near-miss", "forklift"],
    ["Exit", "exit"],
    ["Confirmed", "confirmed"],
    ["False alarm", "false_alarm"],
    ["To review", "new"],
  ];
  const table = el("table", "report-table date-table");
  const headRow = el("tr");
  headRow.append(el("th", "", "Date"), ...columns.map(([name]) => el("th", "", name)));
  const head = el("thead");
  head.append(headRow);

  const body = el("tbody");
  for (const row of rows) {
    const line = el("tr");
    if (row.alerts === 0) line.dataset.quiet = "";
    line.append(el("td", "", tableDay(row.day)));
    for (const [, key] of columns) line.append(el("td", "", String(row[key])));
    body.append(line);
  }
  table.append(head, body);
  const scroll = el("div", "table-scroll");
  scroll.append(table);
  return scroll;
}

// "Tue 29 Dec". The year is in the line under the report's title.
function tableDay(isoDay) {
  return new Date(`${isoDay}T00:00`).toLocaleDateString([], {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

// The 4 numbers at the top of a report
function summary(totals) {
  const list = el("dl", "summary");
  const rows = [
    ["Alerts", totals.alerts],
    ["Confirmed", totals.confirmed],
    ["False alarms", totals.false_alarm],
    ["Not reviewed", totals.new],
  ];
  for (const [name, value] of rows) {
    const box = el("div");
    box.append(el("dt", "", name), el("dd", "", String(value)));
    list.append(box);
  }
  return list;
}

function makeCharts(report) {
  const kinds = Object.keys(report.by_check);
  return [
    {
      title: "Alerts by day",
      labels: report.by_day.map((day) => shortDay(day.day)),
      series: [{ name: "Alerts", values: report.by_day.map((day) => day.count) }],
      types: ["bars", "line", "area", "grid"],
    },
    {
      title: "Alerts by check",
      labels: kinds.map((kind) => KIND_NAMES[kind]),
      series: [{ name: "Alerts", values: kinds.map((kind) => report.by_check[kind]) }],
      types: ["ring", "pie", "bars", "rows"],
    },
    {
      title: "Alerts by hour of the day",
      note: "Over the whole period",
      labels: report.by_hour.map((_, hour) => String(hour).padStart(2, "0")),
      series: [{ name: "Alerts", values: report.by_hour }],
      types: ["bars", "line", "area", "grid"],
    },
    {
      title: "Alerts by camera",
      labels: report.by_camera.map((camera) => camera.name),
      series: [{ name: "Alerts", values: report.by_camera.map((camera) => camera.count) }],
      types: ["rows", "bars", "ring", "pie"],
    },
    {
      title: "Alerts by shift",
      labels: report.by_shift.map((shift) => `Shift ${shift.name} (${shift.start})`),
      series: [{ name: "Alerts", values: report.by_shift.map((shift) => shift.count) }],
      types: ["bars", "rows", "ring", "pie"],
    },
  ];
}

// The chosen chart type, where the graph can take it. Each type keeps its own Customise choices.
function shaped(chart) {
  const id = `report:${chosenShape}:${chart.title}`;
  if (chosenShape === "table") return { ...chart, id, table: true };
  if (!chart.types.includes(chosenShape)) return { ...chart, id };
  const types = [chosenShape, ...chart.types.filter((type) => type !== chosenShape)];
  return { ...chart, id, types };
}

// A box keeps the shape it was first drawn in, so every graph gets a new box when the shape
// changes.
function drawGraphs() {
  charts = charts.map(([box, chart]) => {
    const fresh = el("article", "chart");
    box.replaceWith(fresh);
    drawChart(fresh, shaped(chart));
    return [fresh, chart];
  });
}

function drawShapeTiles() {
  byId("report-shapes").replaceChildren(...SHAPES.map(({ type, name, drawing }) => {
    const tile = el("button");
    tile.type = "button";
    tile.append(shapeIcon(drawing), name);
    tile.setAttribute("aria-pressed", String(type === chosenShape));
    tile.addEventListener("click", () => {
      chosenShape = type;
      localStorage.setItem(SHAPE_KEY, type);
      drawShapeTiles();
      drawGraphs();
    });
    return tile;
  }));
}

function shapeIcon(drawing) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(SVG, "path");
  path.setAttribute("d", drawing);
  svg.append(path);
  return svg;
}

function alertTable(events) {
  const head = el("tr");
  for (const name of ["Time", "Camera", "Area", "Check", "Alert", "Score", "Review"]) {
    head.append(el("th", "", name));
  }
  const rows = events.map((event) => {
    const row = el("tr");
    const cells = [
      new Date(event.time).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }),
      event.camera,
      event.area,
      KIND_NAMES[event.check],
      labelText(event.label),
      event.score.toFixed(2),
      REVIEW_NAMES[event.review] ?? event.review,
    ];
    for (const cell of cells) row.append(el("td", "", cell));
    return row;
  });
  const table = el("table", "report-table");
  const thead = el("thead");
  thead.append(head);
  const tbody = el("tbody");
  tbody.append(...rows);
  table.append(thead, tbody);
  const scroll = el("div", "table-scroll");
  scroll.append(table);
  return scroll;
}

function longDay(isoDay) {
  return new Date(`${isoDay}T00:00`).toLocaleDateString([], { dateStyle: "medium" });
}

function shortDay(isoDay) {
  return new Date(`${isoDay}T00:00`).toLocaleDateString([], { day: "numeric", month: "short" });
}
