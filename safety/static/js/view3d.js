// Draws the simulated hall in 3D on a canvas: floor, racks, the charging bay,
// cameras, people and the forklift. Drag to turn it, scroll to zoom.
//
// World axes, in metres, as in videos/tools/sim3d: x along the hall, y across, z up.
// No library: a small pinhole camera that orbits the middle of the hall.

const FIELD_OF_VIEW = (50 * Math.PI) / 180;
const PERSON_HEIGHT = 1.75;
const TRAIL_SECONDS = 6;
const ALERT_RING_SECONDS = 4;
const PITCH_LIMITS = [0.25, 1.5]; // radians: from low and side-on to straight down
const DISTANCE_LIMITS = [12, 70]; // metres from the middle of the hall

const VIEWS = {
  angle: { yaw: -2.2, pitch: 0.75, distance: 38 },
  top: { yaw: -Math.PI / 2, pitch: 1.5, distance: 40 },
};

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => {
  const length = Math.hypot(...a) || 1;
  return [a[0] / length, a[1] / length, a[2] / length];
};

export function makeView(canvas, layout) {
  const [hallX, hallY] = layout.hall;
  const target = [hallX / 2, hallY / 2, 0];
  const orbit = { ...VIEWS.angle };
  let eye, right, down, forward, focal;
  let picked = null; // the name of the person picked, or null
  let onPick = () => {};
  let marks = []; // [name, x, y] of each person on screen, for clicks

  function aim() {
    const flat = Math.cos(orbit.pitch);
    eye = [
      target[0] + orbit.distance * flat * Math.cos(orbit.yaw),
      target[1] + orbit.distance * flat * Math.sin(orbit.yaw),
      orbit.distance * Math.sin(orbit.pitch),
    ];
    forward = unit(sub(target, eye));
    // Straight down has no "right" from the up axis, so use the hall's y axis then.
    right = unit(Math.abs(forward[2]) > 0.999 ? [0, 1, 0] : cross(forward, [0, 0, 1]));
    down = cross(forward, right);
  }

  // Screen [x, y, depth] of a world point, or null when it is behind the eye.
  function project(point) {
    const v = sub(point, eye);
    const depth = dot(v, forward);
    if (depth < 0.2) return null;
    return [canvas.width / 2 + (focal * dot(v, right)) / depth,
            canvas.height / 2 + (focal * dot(v, down)) / depth, depth];
  }

  function polygon(ctx, points, fill, stroke) {
    const screen = points.map(project);
    if (screen.some((p) => !p)) return;
    ctx.beginPath();
    screen.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath();
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.stroke(); }
  }

  function line(ctx, a, b, colour, width) {
    const p = project(a);
    const q = project(b);
    if (!p || !q) return;
    ctx.strokeStyle = colour;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(p[0], p[1]);
    ctx.lineTo(q[0], q[1]);
    ctx.stroke();
  }

  // A box turned by `heading` around its floor middle: 6 faces, far ones first.
  function boxFaces(middle, size, heading, colour) {
    const [length, width, height] = size;
    const c = Math.cos(heading);
    const s = Math.sin(heading);
    const corner = (dx, dy, z) => [
      middle[0] + dx * c - dy * s, middle[1] + dx * s + dy * c, middle[2] + z,
    ];
    const l = length / 2;
    const w = width / 2;
    const bottom = [corner(-l, -w, 0), corner(l, -w, 0), corner(l, w, 0), corner(-l, w, 0)];
    const top = bottom.map((p) => [p[0], p[1], p[2] + height]);
    const sides = [0, 1, 2, 3].map((i) => [bottom[i], bottom[(i + 1) % 4], top[(i + 1) % 4], top[i]]);
    // Light from above: tops brightest, sides darker by which way they face.
    return [...sides.map((face, i) => ({ face, colour, light: 0.62 + 0.12 * (i % 2) })),
            { face: top, colour, light: 1 }];
  }

  function shade(colour, light) {
    const [r, g, b] = colour;
    return `rgb(${Math.round(r * light)}, ${Math.round(g * light)}, ${Math.round(b * light)})`;
  }

  function drawFaces(ctx, faces) {
    const depthOf = (face) => face.face.reduce((sum, p) => sum + dot(sub(p, eye), forward), 0) / 4;
    faces.sort((a, b) => depthOf(b) - depthOf(a));
    ctx.lineWidth = 1;
    for (const { face, colour, light } of faces) {
      polygon(ctx, face, shade(colour, light), "rgba(0, 0, 0, 0.25)");
    }
  }

  function label(ctx, text, point, colour) {
    const p = project(point);
    if (!p) return;
    ctx.font = `600 ${Math.round(12 * devicePixelRatio)}px system-ui, sans-serif`;
    const width = ctx.measureText(text).width + 10 * devicePixelRatio;
    const height = 18 * devicePixelRatio;
    ctx.fillStyle = colour;
    ctx.beginPath();
    ctx.roundRect(p[0] - width / 2, p[1] - height, width, height, height / 2);
    ctx.fill();
    ctx.fillStyle = "#fff";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text, p[0], p[1] - height / 2);
  }

  function drawFloor(ctx, colours) {
    polygon(ctx, [[0, 0, 0], [hallX, 0, 0], [hallX, hallY, 0], [0, hallY, 0]], colours.floor, colours.edge);
    for (let x = 5; x < hallX; x += 5) line(ctx, [x, 0, 0], [x, hallY, 0], colours.grid, 1);
    for (let y = 5; y < hallY; y += 5) line(ctx, [0, y, 0], [hallX, y, 0], colours.grid, 1);
    const [y1, y2] = layout.walkway;
    polygon(ctx, [[0, y1, 0], [hallX, y1, 0], [hallX, y2, 0], [0, y2, 0]], "rgba(240, 200, 20, 0.18)");
    line(ctx, [0, y1, 0], [hallX, y1, 0], "#e7b800", 3 * devicePixelRatio);
    line(ctx, [0, y2, 0], [hallX, y2, 0], "#e7b800", 3 * devicePixelRatio);
    const bay = layout.charging_bay.map(([x, y]) => [x, y, 0]);
    ctx.lineWidth = 2 * devicePixelRatio;
    polygon(ctx, bay, "rgba(123, 92, 214, 0.22)", colours.zone);
    const middle = bay.reduce((sum, p) => [sum[0] + p[0] / 4, sum[1] + p[1] / 4, 0], [0, 0, 0]);
    label(ctx, "Charging bay (restricted)", middle, colours.zone);
  }

  // Each person's last few seconds on the floor, fading out.
  function drawTrails(ctx, trails, colours) {
    for (const [name, points] of Object.entries(trails)) {
      const screen = points.map(([x, y]) => project([x, y, 0.02]));
      ctx.lineWidth = 3 * devicePixelRatio;
      for (let i = 1; i < screen.length; i += 1) {
        if (!screen[i - 1] || !screen[i]) continue;
        ctx.strokeStyle = name === picked ? colours.picked : colours.trail;
        ctx.globalAlpha = i / screen.length;
        ctx.beginPath();
        ctx.moveTo(screen[i - 1][0], screen[i - 1][1]);
        ctx.lineTo(screen[i][0], screen[i][1]);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }
  }

  function drawPerson(ctx, actor, colours) {
    const [x, y] = actor.spot;
    const feet = project([x, y, 0]);
    const head = project([x, y, PERSON_HEIGHT]);
    if (!feet || !head) return;
    const colour = actor.problem ? colours.alert : actor.name === picked ? colours.picked : colours.person;
    const thick = Math.max(4, (focal * 0.42) / head[2]);
    ctx.fillStyle = "rgba(0, 0, 0, 0.25)";
    ctx.beginPath();
    ctx.ellipse(feet[0], feet[1], thick * 0.9, thick * 0.35, 0, 0, 2 * Math.PI);
    ctx.fill();
    ctx.strokeStyle = colour;
    ctx.lineCap = "round";
    ctx.lineWidth = thick;
    ctx.beginPath();
    ctx.moveTo(feet[0], feet[1] - thick / 2);
    ctx.lineTo(head[0], head[1] + thick * 0.9);
    ctx.stroke();
    ctx.lineCap = "butt";
    ctx.fillStyle = colour;
    ctx.beginPath();
    ctx.arc(head[0], head[1] + thick * 0.2, thick * 0.55, 0, 2 * Math.PI);
    ctx.fill();
    label(ctx, actor.name, [x, y, PERSON_HEIGHT + 0.55], colour);
    marks.push([actor.name, (feet[0] + head[0]) / 2, (feet[1] + head[1]) / 2]);
  }

  function forkliftFaces(actor) {
    const [x, y] = actor.spot;
    const ahead = [Math.cos(actor.heading), Math.sin(actor.heading)];
    const body = boxFaces([x, y, 0], [2.2, 1.15, 1.1], actor.heading, [230, 160, 20]);
    const roof = boxFaces([x - 0.2 * ahead[0], y - 0.2 * ahead[1], 2.0], [1.3, 1.1, 0.08], actor.heading, [60, 60, 60]);
    const mast = boxFaces([x + 1.15 * ahead[0], y + 1.15 * ahead[1], 0], [0.15, 0.9, 2.3], actor.heading, [70, 70, 75]);
    return [...body, ...roof, ...mast];
  }

  function drawCamera(ctx, camera, colours, seesPicked) {
    const middle = camera.position;
    const look = unit(sub(camera.look_at, camera.position));
    const front = [middle[0] + look[0] * 1.6, middle[1] + look[1] * 1.6, middle[2] + look[2] * 1.6];
    line(ctx, middle, front, colours.camera, 3 * devicePixelRatio);
    const p = project(middle);
    if (p) {
      ctx.fillStyle = colours.camera;
      ctx.fillRect(p[0] - 6 * devicePixelRatio, p[1] - 5 * devicePixelRatio, 12 * devicePixelRatio, 10 * devicePixelRatio);
    }
    label(ctx, camera.name.replace("Sim hall ", "Cam "), [middle[0], middle[1], middle[2] + 0.9],
          seesPicked ? colours.picked : colours.camera);
  }

  function drawAlertRings(ctx, alerts, second, colours) {
    for (const alert of alerts) {
      const age = second - alert.second;
      if (age < 0 || age > ALERT_RING_SECONDS) continue;
      const radius = 0.6 + (age % 1) * 1.4;
      const ring = Array.from({ length: 24 }, (_, i) => {
        const angle = (i / 24) * 2 * Math.PI;
        return [alert.spot[0] + radius * Math.cos(angle), alert.spot[1] + radius * Math.sin(angle), 0.03];
      });
      ctx.lineWidth = 3 * devicePixelRatio;
      ctx.globalAlpha = 1 - (age % 1);
      polygon(ctx, ring, null, colours.alert);
      ctx.globalAlpha = 1;
    }
  }

  function colours() {
    const style = getComputedStyle(canvas);
    const read = (name, fallback) => style.getPropertyValue(name).trim() || fallback;
    return {
      floor: read("--sim-floor", "#d9dde3"), edge: read("--line-strong", "#c5cfdc"),
      grid: read("--sim-grid", "rgba(0, 0, 0, 0.08)"), zone: read("--zone", "#7b5cd6"),
      person: read("--blue", "#0b4ea2"), picked: read("--orange", "#f47920"),
      alert: read("--fire", "#e2452c"), camera: read("--grey", "#5a6678"),
      trail: read("--blue-bright", "#1f6fd1"),
    };
  }

  // `scene`: { second, actors (with spot, heading, problem), trails, alerts }.
  function draw(scene) {
    const ratio = devicePixelRatio || 1;
    const width = Math.round(canvas.clientWidth * ratio);
    const height = Math.round(canvas.clientHeight * ratio);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    focal = canvas.width / 2 / Math.tan(FIELD_OF_VIEW / 2);
    aim();
    const ctx = canvas.getContext("2d");
    const paint = colours();
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    marks = [];
    drawFloor(ctx, paint);
    drawTrails(ctx, scene.trails, paint);
    drawAlertRings(ctx, scene.alerts, scene.second, paint);

    const pickedActor = scene.actors.find((a) => a.name === picked);
    for (const camera of layout.cameras) {
      const sees = pickedActor?.cameras.includes(camera.name);
      if (sees) line(ctx, camera.position, [...pickedActor.spot, 1.0], paint.picked, 1.5 * ratio);
    }

    // Racks, the forklift and people, far to near, so near things cover far ones.
    const things = layout.racks.map((rack) => {
      const middle = [(rack.x[0] + rack.x[1]) / 2, (rack.y[0] + rack.y[1]) / 2, 0];
      const size = [rack.x[1] - rack.x[0], rack.y[1] - rack.y[0], layout.rack_height];
      return { middle, rack, paint: () => drawFaces(ctx, boxFaces(middle, size, 0, [60, 95, 160])) };
    });
    for (const actor of scene.actors) {
      const middle = [actor.spot[0], actor.spot[1], 0];
      things.push({
        middle,
        paint: actor.kind === "forklift"
          ? () => { drawFaces(ctx, forkliftFaces(actor)); label(ctx, actor.name, [...actor.spot, 2.7], "#b36b00"); }
          : () => drawPerson(ctx, actor, paint),
      });
    }
    // A long rack is far at one end and near at the other, so sort by the nearest point.
    const nearest = ({ middle, rack }) => {
      if (!rack) return dot(sub(middle, eye), forward);
      const x = Math.min(Math.max(eye[0], rack.x[0]), rack.x[1]);
      const y = Math.min(Math.max(eye[1], rack.y[0]), rack.y[1]);
      return dot(sub([x, y, 0], eye), forward);
    };
    things.sort((a, b) => nearest(b) - nearest(a));
    for (const thing of things) thing.paint();
    for (const camera of layout.cameras) {
      drawCamera(ctx, camera, paint, pickedActor?.cameras.includes(camera.name));
    }
  }

  // Drag to turn, scroll to zoom, click a person to pick them.
  let dragFrom = null;
  let moved = 0;
  canvas.addEventListener("pointerdown", (event) => {
    dragFrom = [event.clientX, event.clientY];
    moved = 0;
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!dragFrom) return;
    const dx = event.clientX - dragFrom[0];
    const dy = event.clientY - dragFrom[1];
    moved += Math.abs(dx) + Math.abs(dy);
    orbit.yaw -= dx * 0.008;
    orbit.pitch = Math.min(PITCH_LIMITS[1], Math.max(PITCH_LIMITS[0], orbit.pitch + dy * 0.006));
    dragFrom = [event.clientX, event.clientY];
  });
  canvas.addEventListener("pointerup", (event) => {
    dragFrom = null;
    if (moved > 5) return;
    const box = canvas.getBoundingClientRect();
    const x = (event.clientX - box.left) * devicePixelRatio;
    const y = (event.clientY - box.top) * devicePixelRatio;
    let best = null;
    let bestGap = 30 * devicePixelRatio;
    for (const [name, mx, my] of marks) {
      const gap = Math.hypot(mx - x, my - y);
      if (gap < bestGap) { best = name; bestGap = gap; }
    }
    pick(best === picked ? null : best);
  });
  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    orbit.distance = Math.min(DISTANCE_LIMITS[1], Math.max(DISTANCE_LIMITS[0], orbit.distance * (1 + event.deltaY * 0.001)));
  }, { passive: false });

  function pick(name) {
    picked = name;
    onPick(name);
  }

  return {
    draw,
    pick,
    picked: () => picked,
    whenPicked: (callback) => { onPick = callback; },
    useView: (name) => Object.assign(orbit, VIEWS[name]),
    trailSeconds: TRAIL_SECONDS,
  };
}
