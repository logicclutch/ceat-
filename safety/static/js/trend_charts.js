// The Check 5 page's charts: events per day, the biggest-first lists and the shift table.

import { el } from "./dom.js";

const SVG = "http://www.w3.org/2000/svg";
// Each day is 10 units wide in the chart, and the chart is 100 units tall.
const DAY_WIDTH = 10;
const BAR_WIDTH = 8;
const CHART_HEIGHT = 100;

function svgPart(tag, attributes) {
  const part = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) part.setAttribute(name, value);
  return part;
}

// Bars are each day's events. The line is the 7-day average.
// svg is the chart; daily comes from /api/trends.
export function showDayChart(svg, daily) {
  const highest = Math.max(0, ...daily.map((day) => Math.max(day.count, day.average)));
  const top = Math.max(2, Math.ceil(highest / 2) * 2);
  const heightOf = (value) => (value / top) * CHART_HEIGHT;

  svg.setAttribute("viewBox", `0 0 ${daily.length * DAY_WIDTH} ${CHART_HEIGHT}`);
  const parts = daily.map((day, index) => {
    const height = heightOf(day.count);
    const bar = svgPart("rect", {
      class: "day-bar",
      x: index * DAY_WIDTH + (DAY_WIDTH - BAR_WIDTH) / 2,
      y: CHART_HEIGHT - height,
      width: BAR_WIDTH,
      height,
    });
    const title = svgPart("title", {});
    title.textContent = `${day.day}: ${eventsText(day.count)}. 7-day average ${day.average}.`;
    bar.append(title);
    return bar;
  });

  const points = daily.map((day, index) =>
    `${index * DAY_WIDTH + DAY_WIDTH / 2},${CHART_HEIGHT - heightOf(day.average)}`);
  parts.push(svgPart("polyline", { class: "average-line", points: points.join(" ") }));

  svg.replaceChildren(...parts);
  svg.setAttribute("aria-label", dayChartSummary(daily));
  return top;
}

function eventsText(count) {
  return count === 1 ? "1 event" : `${count} events`;
}

// What the chart shows, in words, for screen readers.
function dayChartSummary(daily) {
  const total = daily.reduce((sum, day) => sum + day.count, 0);
  if (total === 0) return `No events in ${daily.length} days.`;
  const busiest = daily.reduce((most, day) => (day.count > most.count ? day : most));
  return `${eventsText(total)} in ${daily.length} days. ` +
    `The busiest day was ${busiest.day}, with ${eventsText(busiest.count)}.`;
}

// Biggest first, with a bar for each one's share. The running share shows how
// few areas or types make most of the events.
export function showPareto(list, rows) {
  const items = rows.map((row) => {
    const item = el("li");
    const bar = el("span", "pareto-bar");
    bar.style.setProperty("--share", `${row.share}%`);
    item.append(
      el("span", "pareto-name", row.name),
      el("strong", "pareto-count", String(row.count)),
      bar,
      el("span", "pareto-share", `${row.share}% · running ${row.running_share}%`),
    );
    return item;
  });
  list.replaceChildren(...items);
}

// Rates are rounded the same way on every row, so the columns line up.
export function showShifts(body, rows) {
  const lines = rows.map((row) => {
    const line = el("tr");
    const perShift = row.per_shift.toFixed(1);
    const perHour = row.per_hour.toFixed(2);
    const cells = [row.name, row.start, row.count, perShift, perHour];
    line.append(...cells.map((cell) => el("td", "", String(cell))));
    return line;
  });
  body.replaceChildren(...lines);
}
