// Charts, drawn by hand as SVG so the page needs no internet and no chart library.
// Copied from the Airport project's charts.js, so both look and work the same.
//
// drawChart(box, chart) fills a box with one chart, or puts new numbers into it:
//   id       the name this chart's settings are remembered under
//   title, note
//   labels   the words along the bottom, or the names of a ring's slices
//   series   [{ name, values }] with one value for each label
//   types    the shapes the user may choose from. The first one is used until they choose.
//            "line", "area"  a line for each series, plain or filled underneath
//            "bars"          upright columns. Several series are stacked
//            "rows"          the same bars lying down, with the names on the left
//            "ring", "pie"   one series, as shares of a total
//            "grid"          a square for every label and series, darker where the value is higher
//            "dots"          a dot for every point of "dots" below
// dots (only for "dots") [{ name, points: [[across, up, words]] }]. The words say where the dot is,
// for people.
//   x_unit   (only for "dots") what the numbers along the bottom are
//   unit     (optional) a word for the numbers, such as "s" for seconds
//   height   (optional) how tall the drawing is, in pixels
//   table    (optional) true to start as a table of the numbers
//   colours  (optional) a colour for each series, instead of the Customise colours
// picker (optional) { label, options: [{ value, text }], value, onChange }, a choice shown beside
// the title
//
// "Customise" lets the user change the shape, the colours and more. Their choices are kept in this
// browser.

const TYPE_NAMES = {
  line: "Line", area: "Filled line", bars: "Columns", rows: "Bars",
  ring: "Doughnut", pie: "Pie", grid: "Heat grid", dots: "Scatter",
};

// Each list was checked to stay easy to tell apart, also for colour-blind readers. The order
// matters.
const COLOURS = {
  Sky: ["#1b64be", "#84b9f3", "#00b894", "#6a4ce2", "#f2a600", "#ee7fac"],
  Lagoon: ["#00a888", "#257de0", "#f2a600", "#6a4ce2", "#84b9f3", "#ee7fac"],
  Violet: ["#6a4ce2", "#84b9f3", "#00b894", "#1b64be", "#f2a600", "#ee7fac"],
};

const HEIGHT = 240;
// room around the plot for numbers and words
const EDGE = { left: 40, right: 16, top: 24, bottom: 42 };
const DEPTH = 6; // how far the 3D side of a bar sticks out, in pixels
const LINE = 34; // the least room one lying bar, or one row of a heat grid, gets
const NAVY = "#0f2239"; // mixed in to make the dark side of a 3D bar

// A colour of the theme now in use, from style.css, such as "--chart-empty" for an empty bar.
function themeColour(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// chart box -> the function that puts new numbers into it. Forgotten with the box.
const drawn = new WeakMap();
let fades = 0; // how many filled lines have been drawn, so each one's fade gets its own name

import { el } from "./dom.js";

const SLIDERS = "M4 7h10M18 7h2M14 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0M4 17h2M10 17h10" +
  "M6 17a2 2 0 1 0 4 0a2 2 0 1 0-4 0";

// An element with text in it. Safe for names typed by the user.
function make(tag, text = "") {
  return el(tag, "", String(text));
}

function icon() {
  const holder = make("span");
  holder.innerHTML =
    `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${SLIDERS}"/></svg>`;
  return holder.firstChild;
}

// A chart may give its own colours, e.g. one for each kind of alert, so a kind has the same
// colour on every page. Otherwise the colours chosen under "Customise" are used.
function paletteFor(chart, choices) {
  return chart.colours || COLOURS[choices.colours];
}

export function drawChart(box, chart) {
  if (!drawn.has(box)) drawn.set(box, buildChart(box, chart));
  drawn.get(box)(chart);
}

// ---------- The box around a chart: title, Customise, legend, table ----------

function buildChart(box, first) {
  const key = `chart:${first.id}`;
  const usual = { type: first.types[0], colours: "Sky", values: false, depth: true,
    table: Boolean(first.table) };
  let choices = { ...usual, ...JSON.parse(localStorage.getItem(key) || "{}") };
  if (!first.types.includes(choices.type)) choices.type = usual.type;
  if (!COLOURS[choices.colours]) choices.colours = usual.colours;
  let chart = first;

  const title = make("h3");
  const note = make("p");
  note.className = "note";
  const words = make("div");
  words.append(title, note);

  const kind = make("span"); // the name of the shape, in the corner
  kind.className = "chart-kind";

  const gear = make("button");
  gear.type = "button";
  gear.className = "chart-gear";
  gear.append(icon(), "Customise");

  const top = make("div");
  top.className = "chart-top";
  top.append(words);
  if (first.picker) top.append(pickerFor(first.picker));
  top.append(kind, gear);

  const options = make("div");
  options.className = "chart-options";
  options.hidden = true;
  const legend = make("ul");
  legend.className = "legend";
  const plot = make("div");
  plot.className = "plot";
  const tableBox = make("div");
  tableBox.className = "table-scroll";

  box.classList.add("chart");
  box.replaceChildren(top, options, legend, plot, tableBox);

  function redraw() {
    title.textContent = chart.title;
    note.textContent = chart.note ?? "";
    kind.textContent = choices.table ? "Table" : TYPE_NAMES[choices.type];
    // the stylesheet puts a ring's legend beside it
    box.dataset.shape = choices.table ? "table" : choices.type;
    drawLegend(legend, chart, choices);
    plot.hidden = choices.table;
    tableBox.hidden = !choices.table;
    if (choices.table) drawTable(tableBox, chart);
    else drawPlot(plot, chart, choices);
  }

  function choose(changes) {
    choices = { ...choices, ...changes };
    localStorage.setItem(key, JSON.stringify(choices));
    redraw();
  }

  function drawOptions() {
    const reset = make("button", "Reset");
    reset.type = "button";
    reset.addEventListener("click", () => {
      choose(usual);
      drawOptions();
    });

    const shapes = first.types.map(type => [type, TYPE_NAMES[type]]);
    const colours = Object.keys(COLOURS).map(name => [name, name]);
    options.replaceChildren(
      ...(shapes.length > 1 ? [dropdown("Shape", shapes, choices.type,
        type => choose({ type }))] : []),
      // A chart with its own colours keeps them, so it does not offer others.
      ...(first.colours ? [] : [dropdown("Colours", colours, choices.colours,
        name => choose({ colours: name }))]),
      tickBox("Show values", choices.values, values => choose({ values })),
      tickBox("3D depth", choices.depth, depth => choose({ depth })),
      tickBox("Show as table", choices.table, table => choose({ table })),
      reset);
  }

  gear.addEventListener("click", () => {
    options.hidden = !options.hidden;
    gear.setAttribute("aria-expanded", !options.hidden);
  });

  // Draw again when the box gets wider or narrower, so the letters keep their size.
  let width = 0;
  new ResizeObserver(() => {
    if (plot.clientWidth === width) return;
    width = plot.clientWidth;
    redraw();
  }).observe(plot);

  drawOptions();
  // A new theme changes the colours, so draw again.
  document.addEventListener("themechange", redraw);
  return latest => {
    chart = latest;
    redraw();
  };
}

function pickerFor({ label, options, value, onChange }) {
  const select = make("select");
  select.setAttribute("aria-label", label);
  for (const option of options) select.append(new Option(option.text, option.value, false,
    option.value === value));
  select.addEventListener("change", () => onChange(select.value));
  return select;
}

function dropdown(label, names, chosen, onPick) {
  const select = make("select");
  for (const [value, text] of names) select.append(new Option(text, value, false,
    value === chosen));
  select.addEventListener("change", () => onPick(select.value));
  const wrap = make("label", label);
  wrap.append(select);
  return wrap;
}

function tickBox(label, ticked, onTick) {
  const input = make("input");
  input.type = "checkbox";
  input.checked = ticked;
  input.addEventListener("change", () => onTick(input.checked));
  const wrap = make("label");
  wrap.append(input, label);
  return wrap;
}

function dot(colour) {
  const mark = make("i");
  mark.style.background = colour;
  return mark;
}

// A ring or pie names its slices, each with its share. A heat grid writes its names beside the
// squares.
// Every other chart only needs a legend for two or more series.
function drawLegend(legend, chart, choices) {
  const colours = paletteFor(chart, choices);
  const round = choices.type === "ring" || choices.type === "pie";
  const names = round ? chart.labels : (chart.dots ?? chart.series).map(series => series.name);
  legend.hidden = choices.table || choices.type === "grid" || (!round && names.length < 2);
  legend.replaceChildren(...names.map((name, i) => {
    const item = make("li");
    item.append(dot(colours[i % colours.length]), name);
    if (round) item.append(make("b", share(chart.series[0].values[i],
      addUp(chart.series[0].values))));
    return item;
  }));
}

function drawTable(holder, chart) {
  let head = ["", ...chart.series.map(series => series.name)];
  let rows = chart.labels.map((label, i) => [label,
    ...chart.series.map(series => series.values[i])]);
  if (chart.dots) { // a row for every dot
    head = ["", "At", chart.unit ? `Value (${chart.unit})` : "Value"];
    rows = chart.dots.flatMap(group => group.points.map(([, up, words]) => [group.name, words,
      up]));
  }

  const table = make("table");
  table.className = "report-table";
  for (const [cell, values] of [["th", head], ...rows.map(row => ["td", row])]) {
    const line = make("tr");
    line.append(...values.map(value => make(cell, value)));
    table.append(line);
  }
  holder.replaceChildren(table);
}

// ---------- Small helpers ----------

function shape(tag, attributes = {}, text = "") {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  element.textContent = text;
  return element;
}

function addUp(numbers) {
  return numbers.reduce((total, number) => total + number, 0);
}

// 3 of 12 -> "25%"
function share(value, total) {
  return `${total ? Math.round(value / total * 100) : 0}%`;
}

// 42 with the unit "s" -> "42 s"
function withUnit(chart, value) {
  if (!chart.unit) return `${value}`;
  return chart.unit === "%" ? `${value}%` : `${value} ${chart.unit}`;
}

function shorten(text, most) {
  return text.length > most ? `${text.slice(0, most - 1)}…` : text;
}

// Blend one colour into another: 0 keeps the first, 1 gives the second. Makes the light and dark
// sides of 3D bars.
function mix(colour, other, amount) {
  const parts = hex => [1, 3, 5].map(at => parseInt(hex.slice(at, at + 2), 16));
  const [from, to] = [parts(colour), parts(other)];
  return `rgb(${from.map((part, i) => Math.round(part + (to[i] - part) * amount)).join(",")})`;
}

// A round number at or above the biggest value, and the step between the grid lines.
function roundScale(biggest) {
  const rough = Math.max(biggest, 1) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map(times => times * power).find(size => size >= rough);
  return { step, top: Math.ceil(Math.max(biggest, 1) / step) * step };
}

// Up to two lines of at most "most" letters each. What doesn't fit ends in "…".
function wrapWords(text, most) {
  const lines = [""];
  for (const word of String(text).split(" ")) {
    const longer = `${lines.at(-1)} ${word}`.trim();
    if (longer.length <= most || !lines.at(-1)) lines[lines.length - 1] = longer;
    else lines.push(word);
  }
  const kept = lines.slice(0, 2).map(line => shorten(line, most));
  if (lines.length > 2 && !kept[1].endsWith("…")) kept[1] += "…";
  return kept;
}

// A smooth line through the points. It never swings above or below the points themselves.
function curve(points) {
  return points.map(([x, y], i) => {
    if (i === 0) return `M${x},${y}`;
    const [beforeX, beforeY] = points[i - 1];
    const middle = (beforeX + x) / 2;
    return `C${middle},${beforeY} ${middle},${y} ${x},${y}`;
  }).join(" ");
}

// The small box of numbers that follows the mouse. "down" is how far from the top of the drawing it
// sits.
function showTip(tip, x, width, heading, rows, down = 4) {
  tip.replaceChildren(make("b", heading), ...rows.map(([colour, name, value]) => {
    const row = make("p");
    row.append(dot(colour), name, make("strong", value));
    return row;
  }));
  tip.hidden = false;
  tip.style.left = `${x}px`;
  tip.style.top = `${down}px`;
  tip.classList.toggle("on-left", x > width / 2);
}

// What the tip says about one label: a row for each series
function tipRows(chart, colours, i) {
  return chart.series.map((series, s) => [colours[s % colours.length], series.name, withUnit(chart,
    series.values[i])]);
}

// The grid lines across the drawing, each with its number on the left. y turns a value into a
// height.
function drawSideNumbers(picture, width, { step, top }, y) {
  for (let value = 0; value <= top + step / 2; value += step) {
    picture.append(
      shape("line", { x1: EDGE.left, x2: width - EDGE.right, y1: y(value), y2: y(value),
        stroke: themeColour(value ? "--chart-line" : "--chart-axis") }),
      shape("text", { x: EDGE.left - 8, y: y(value) + 4, "text-anchor": "end" },
        +value.toFixed(2)));
  }
}

// ---------- Drawing ----------

// Lying bars and heat grids get taller when they have many lines. Every other shape keeps the usual
// height.
function heightOf(chart, type) {
  const lines = { rows: chart.labels.length, grid: chart.series.length }[type] ?? 0;
  return Math.max(chart.height ?? HEIGHT, lines * LINE + 40);
}

function drawPlot(plot, chart, choices) {
  const width = Math.max(plot.clientWidth, 160);
  const height = heightOf(chart, choices.type);
  const picture = shape("svg", {
    viewBox: `0 0 ${width} ${height}`, height, role: "img",
    "aria-label": `${chart.title}. Choose Customise, then "Show as table" to read the numbers.`,
  });
  const tip = make("div");
  tip.className = "tip";
  tip.hidden = true;
  plot.replaceChildren(picture, tip);

  const draw = { ring: drawRing, pie: drawRing, rows: drawRows, grid: drawGrid,
    dots: drawDots }[choices.type] ?? drawAlongAxis;
  const points = chart.dots ? chart.dots.flatMap(group => group.points) : chart.labels;
  if (points.length) draw(picture, tip, chart, choices, width, height);
  else picture.append(shape("text", { x: width / 2, y: height / 2, "text-anchor": "middle" },
    "Nothing to show yet"));
}

// One bar. With depth it gets a lighter top and a darker side, like a box seen from the front.
function drawBar(picture, x, y, wide, tall, colour, depth) {
  if (depth) {
    const [right, back, up] = [x + wide, x + wide + DEPTH, y - DEPTH];
    picture.append(
      shape("polygon", { points: `${x},${y} ${x + DEPTH},${up} ${back},${up} ${right},${y}`,
        fill: mix(colour, "#ffffff", 0.4) }),
      shape("polygon",
        { points: `${right},${y} ${back},${up} ${back},${up + tall} ${right},${y + tall}`,
        fill: mix(colour, NAVY, 0.35) }));
  }
  const corner = depth ? 1 : Math.min(wide / 2, tall / 2, 8);
  picture.append(shape("rect", { x, y, width: wide, height: tall, rx: corner, fill: colour }));
}

function drawLine(picture, points, colour, choices, bottom) {
  const path = curve(points);
  if (choices.type === "area") {
    // The fade needs a name the path can point at. A plain number is always a safe name:
    // a graph's title can hold spaces, and then the browser paints the fill black.
    fades += 1;
    const fade = shape("linearGradient", { id: `fade-${fades}`, x1: 0, y1: 0, x2: 0, y2: 1 });
    fade.append(shape("stop", { offset: 0, "stop-color": colour, "stop-opacity": 0.34 }),
                shape("stop", { offset: 1, "stop-color": colour, "stop-opacity": 0.02 }));
    const under = `${path} L${points.at(-1)[0]},${bottom} L${points[0][0]},${bottom} Z`;
    picture.append(fade, shape("path", { d: under, fill: `url(#fade-${fades})` }));
  }
  if (choices.depth) { // a soft shadow a little below the line
    picture.append(shape("path", {
      d: path, transform: "translate(0 6)", fill: "none", stroke: themeColour("--chart-edge"),
      "stroke-opacity": 0.13, "stroke-width": 5, "stroke-linecap": "round",
    }));
  }
  picture.append(shape("path", { d: path, fill: "none", stroke: colour, "stroke-width": 2.5,
                                 "stroke-linecap": "round", "stroke-linejoin": "round" }));
  if (points.length === 1) picture.append(shape("circle", { cx: points[0][0], cy: points[0][1],
    r: 4, fill: colour }));
}

// Lines, filled lines and columns share the same grid, bottom words and tooltip.
function drawAlongAxis(picture, tip, chart, choices, width, fullHeight) {
  const colours = paletteFor(chart, choices);
  const bars = choices.type === "bars";
  const count = chart.labels.length;

  // Columns are stacked, so their top is the sum. Lines are not, so theirs is the biggest value.
  const tops = chart.labels.map((_, i) => {
    const here = chart.series.map(series => series.values[i]);
    return bars ? addUp(here) : Math.max(...here);
  });
  const scale = roundScale(Math.max(...tops));
  const bottom = fullHeight - EDGE.bottom;
  const slot = (width - EDGE.left - EDGE.right) / count;
  const x = i => EDGE.left + slot * (i + 0.5);
  const tall = value => value / scale.top * (bottom - EDGE.top); // a value as a height in pixels
  const y = value => bottom - tall(value);
  drawSideNumbers(picture, width, scale, y);

  // Every label if they fit, otherwise evenly spaced ones
  const every = Math.ceil(count / Math.max(1, Math.floor((width - EDGE.left - EDGE.right) / 64)));
  chart.labels.forEach((label, i) => {
    if (i % every) return;
    wrapWords(label, Math.max(6, Math.floor(slot * every / 6.5))).forEach((line, row) =>
      picture.append(shape("text", { x: x(i), y: bottom + 17 + row * 14, "text-anchor": "middle" },
        line)));
  });

  const valueText = (i, height, value) =>
    shape("text", { x: x(i), y: bottom - height - 8, "text-anchor": "middle", class: "value" },
      value);

  if (bars) {
    const wide = Math.min(slot * 0.56, 30);
    const lift = choices.depth ? DEPTH : 0;
    chart.labels.forEach((_, i) => {
      let floor = bottom;
      chart.series.forEach((series, s) => {
        const height = tall(series.values[i]);
        if (height <= 0) return;
        // flat stacked columns get a thin gap between them
        const gap = floor < bottom && !choices.depth ? 2 : 0;
        drawBar(picture, x(i) - wide / 2, floor - height, wide, Math.max(height - gap, 1),
          colours[s], choices.depth);
        floor -= height;
      });
      if (choices.values && tops[i]) picture.append(valueText(i, tall(tops[i]) + lift, tops[i]));
    });
  } else {
    chart.series.forEach((series, s) => {
      drawLine(picture, series.values.map((value, i) => [x(i), y(value)]), colours[s], choices,
        bottom);
      const highest = series.values.indexOf(Math.max(...series.values));
      if (choices.values) picture.append(valueText(highest, tall(series.values[highest]),
        series.values[highest]));
    });
  }

  // Move the mouse over the chart to read the numbers of the nearest label.
  const hover = shape("g");
  picture.append(hover);
  picture.addEventListener("pointermove", event => {
    const fromLeft = event.clientX - picture.getBoundingClientRect().left - EDGE.left;
    const i = Math.min(count - 1, Math.max(0, Math.floor(fromLeft / slot)));
    if (bars) {
      hover.replaceChildren(shape("rect", { x: x(i) - slot / 2, y: EDGE.top - 10, width: slot,
        height: bottom - EDGE.top + 10, rx: 8, fill: themeColour("--ink"), "fill-opacity": 0.06 }));
    } else {
      hover.replaceChildren(
        shape("line", { x1: x(i), x2: x(i), y1: EDGE.top - 10, y2: bottom, stroke: "#8fa6c4",
          "stroke-dasharray": "3 4" }),
        ...chart.series.map((series, s) =>
          shape("circle", { cx: x(i), cy: y(series.values[i]), r: 5, fill: themeColour("--hole"),
            stroke: colours[s], "stroke-width": 2.5 })));
    }
    showTip(tip, x(i), width, chart.labels[i], tipRows(chart, colours, i));
  });
  picture.addEventListener("pointerleave", () => {
    hover.replaceChildren();
    tip.hidden = true;
  });
}

// Bars lying down, one for each label: its name, the bar, then its number. Several series share one
// bar.
function drawRows(picture, tip, chart, choices, width, height) {
  const colours = paletteFor(chart, choices);
  const count = chart.labels.length;
  const totals = chart.labels.map((_, i) => addUp(chart.series.map(series => series.values[i])));
  const biggest = Math.max(...totals) || 1;
  const line = Math.min((height - 16) / count, 52); // the room one bar gets
  const first = (height - line * count) / 2;        // a few bars sit in the middle of the drawing
  const names = Math.min(170, width * 0.36);        // room for the names on the left
  // the longest a bar can be. The rest is for the numbers.
  const track = width - names - 58;
  const thick = 12;
  const hover = shape("g");
  picture.append(hover);

  chart.labels.forEach((label, i) => {
    const middle = first + line * (i + 0.5);
    const bar = { x: names, y: middle - thick / 2, height: thick, rx: thick / 2 };
    picture.append(
      shape("text", { x: 0, y: middle + 4, class: "name" }, shorten(String(label),
        Math.floor(names / 7.5))),
      shape("rect", { ...bar, width: track, fill: themeColour("--chart-empty") }),
      shape("text", { x: width, y: middle + 4, "text-anchor": "end", class: "value" },
        withUnit(chart, +totals[i].toFixed(1))));

    // Each part is drawn from the left edge to where it ends, the longest first, so every part gets
    // a round tip.
    let end = totals[i] / biggest * track;
    for (let s = chart.series.length - 1; s >= 0; s--) {
      const value = chart.series[s].values[i];
      if (value > 0) picture.append(shape("rect", { ...bar, width: Math.max(end, thick),
        fill: colours[s % colours.length] }));
      end -= value / biggest * track;
    }
  });

  picture.addEventListener("pointermove", event => {
    const corner = picture.getBoundingClientRect();
    const i = Math.min(count - 1, Math.max(0,
      Math.floor((event.clientY - corner.top - first) / line)));
    hover.replaceChildren(shape("rect", { x: -6, y: first + line * i, width: width + 12,
      height: line, rx: 8, fill: themeColour("--ink"), "fill-opacity": 0.05 }));
    showTip(tip, event.clientX - corner.left, width, chart.labels[i], tipRows(chart, colours, i),
      first + line * i);
  });
  picture.addEventListener("pointerleave", () => {
    hover.replaceChildren();
    tip.hidden = true;
  });
}

// A square for every label (across) and series (down). The higher the value, the darker the square.
function drawGrid(picture, tip, chart, choices, width, height) {
  const colour = paletteFor(chart, choices)[0];
  const across = chart.labels.length;
  const down = chart.series.length;
  const biggest = Math.max(...chart.series.flatMap(series => series.values)) || 1;
  const names = down > 1 ? Math.min(120, width * 0.28) : 0; // one series needs no name beside it
  const top = 28;                                           // room for the labels above the squares
  const wide = (width - names) / across;
  const tall = Math.min((height - top - 8) / down, 60);
  // a few rows sit in the middle of the drawing
  const first = top + (height - top - 8 - tall * down) / 2;
  const gap = wide > 14 ? 4 : 1;
  const place = (r, c) => ({ x: names + wide * c + gap / 2, y: first + tall * r + gap / 2,
                             width: wide - gap, height: tall - gap, rx: Math.min(8, wide / 4) });

  // Every label if they fit, otherwise evenly spaced ones
  const every = Math.ceil(across / Math.max(1, Math.floor((width - names) / 58)));
  chart.labels.forEach((label, c) => {
    if (c % every) return;
    const words = shorten(String(label), Math.max(4, Math.floor(wide * every / 7)));
    picture.append(shape("text", { x: names + wide * (c + 0.5), y: first - 9,
      "text-anchor": "middle" }, words));
  });

  chart.series.forEach((series, r) => {
    const middle = first + tall * (r + 0.5);
    if (names) picture.append(shape("text", { x: 0, y: middle + 4, class: "name" },
      shorten(series.name, Math.floor(names / 7.5))));
    series.values.forEach((value, c) => {
      const strength = value / biggest;
      const fill = mix(themeColour("--chart-empty"), colour, strength);
      picture.append(shape("rect", { ...place(r, c), fill }));
      if (choices.values && wide >= 34) { // white numbers on the dark squares
        picture.append(shape("text", { x: names + wide * (c + 0.5), y: middle + 4,
          "text-anchor": "middle", class: "value",
                                       style: strength > 0.55 ? "fill: white" : "" }, value));
      }
    });
  });

  const hover = shape("g");
  picture.append(hover);
  const leave = () => {
    hover.replaceChildren();
    tip.hidden = true;
  };
  picture.addEventListener("pointermove", event => {
    const corner = picture.getBoundingClientRect();
    const c = Math.floor((event.clientX - corner.left - names) / wide);
    const r = Math.floor((event.clientY - corner.top - first) / tall);
    const series = chart.series[r];
    if (!series || c < 0 || c >= across) return leave();
    hover.replaceChildren(shape("rect", { ...place(r, c), fill: "none",
      stroke: themeColour("--ink"),
      "stroke-width": 2 }));
    showTip(tip, names + wide * (c + 0.5), width, chart.labels[c], [[colour, series.name,
      withUnit(chart, series.values[c])]], first + tall * r);
  });
  picture.addEventListener("pointerleave", leave);
}

// A dot for every point: how far along the bottom, and how far up. Each group has its own colour.
function drawDots(picture, tip, chart, choices, width, height) {
  const colours = paletteFor(chart, choices);
  const points = chart.dots.flatMap(group => group.points);
  const alongBottom = roundScale(Math.max(...points.map(([across]) => across)));
  const upSide = roundScale(Math.max(...points.map(([, up]) => up)));
  const bottom = height - EDGE.bottom;
  const x = across => EDGE.left + across / alongBottom.top * (width - EDGE.left - EDGE.right);
  const y = up => bottom - up / upSide.top * (bottom - EDGE.top);

  drawSideNumbers(picture, width, upSide, y);
  for (let value = 0; value <= alongBottom.top + alongBottom.step / 2; value += alongBottom.step) {
    picture.append(shape("text", { x: x(value), y: bottom + 17, "text-anchor": "middle" },
      +value.toFixed(2)));
  }
  picture.append(shape("text", { x: (EDGE.left + width - EDGE.right) / 2, y: bottom + 35,
    "text-anchor": "middle" }, chart.x_unit ?? ""));

  chart.dots.forEach((group, g) => {
    const colour = colours[g % colours.length];
    for (const [across, up, words] of group.points) {
      const mark = shape("circle", { cx: x(across), cy: y(up), r: 5.5, fill: colour,
        "fill-opacity": 0.82, stroke: themeColour("--hole"), "stroke-width": 1.5 });
      mark.addEventListener("pointermove", () =>
        showTip(tip, x(across), width, words, [[colour, group.name, withUnit(chart, up)]],
          Math.max(y(up) - 20, 4)));
      mark.addEventListener("pointerleave", () => { tip.hidden = true; });
      picture.append(mark);
    }
  });
}

// One series as shares of its total: a ring with the total written in the middle, or a whole pie.
function drawRing(picture, tip, chart, choices, width, fullHeight) {
  const colours = paletteFor(chart, choices);
  const pie = choices.type === "pie";
  const { name, values } = chart.series[0];
  const total = addUp(values);
  const [middleX, middleY] = [width / 2, fullHeight / 2 - 6];
  const reach = Math.min(92, width / 2 - 8); // how far the slices reach from the middle
  const thick = pie ? reach : 28;            // a pie is a ring so thick that it has no hole
  const radius = reach - thick / 2;
  const around = 2 * Math.PI * radius;
  const gap = values.filter(value => value > 0).length > 1 ? (pie ? 1.5 : 3) : 0;

  // Each slice is a circle whose outline is only drawn for its own part of the way round.
  function ring(down, colourOf) {
    const slices = [];
    let start = 0;
    values.forEach((value, i) => {
      const length = value / total * around;
      if (value > 0) {
        slices.push(shape("circle", {
          cx: middleX, cy: middleY + down, r: radius, fill: "none",
          stroke: colourOf(colours[i % colours.length]), "stroke-width": thick,
          "stroke-dasharray": `${Math.max(length - gap, 1)} ${around}`, "stroke-dashoffset": -start,
          transform: `rotate(-90 ${middleX} ${middleY + down})`,
        }));
      }
      start += length;
    });
    return slices;
  }

  if (!total) {
    picture.append(shape("circle", { cx: middleX, cy: middleY, r: radius, fill: "none",
      stroke: themeColour("--chart-line"), "stroke-width": thick }));
  } else {
    // With depth, a darker copy sits a little lower, so the ring looks thick.
    if (choices.depth) picture.append(...ring(DEPTH, colour => mix(colour, NAVY, 0.4)));
    const slices = ring(0, colour => colour);
    picture.append(...slices);

    const shown = values.map((value, i) => [value, i]).filter(([value]) => value > 0);
    slices.forEach((slice, n) => {
      const [value, i] = shown[n];
      slice.addEventListener("pointermove", event => {
        const x = event.clientX - picture.getBoundingClientRect().left;
        showTip(tip, x, width, chart.labels[i], [[colours[i % colours.length], name,
          `${withUnit(chart, value)} (${share(value, total)})`]]);
      });
      slice.addEventListener("pointerleave", () => { tip.hidden = true; });
    });
  }

  if (pie) return; // a pie has no hole to write in
  // a smaller ring gets a smaller number
  const letters = `font-size: ${Math.round(reach * 0.37)}px`;
  picture.append(
    shape("text", { x: middleX, y: middleY + 8, "text-anchor": "middle", class: "total",
      style: letters }, +total.toFixed(1)),
    shape("text", { x: middleX, y: middleY + 28, "text-anchor": "middle" }, chart.unit ?? ""));
}
