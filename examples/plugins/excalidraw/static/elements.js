// Element repair for the editor page (templates/viewer.html), served at /excalidraw/elements.js.
// Models write Excalidraw skeletons, often with gaps. A non-finite x/y blanks the canvas (zoom
// "NaN%") with no recovery, so geometry is repaired before and after Excalidraw's conversion.
// tests/test_excalidraw_elements.py runs these functions with Node.

const num = (v) => (typeof v === "boolean" || v === "" ? NaN : Number(v));
const finite = (v) => Number.isFinite(num(v));
const mid = (e) => [
  num(e.x) + Math.abs(num(e.width) || 0) / 2,
  num(e.y) + Math.abs(num(e.height) || 0) / 2,
];

// Where the line from e's centre towards `to` leaves e's box, so a bound arrow starts and ends
// at the shapes rather than through their middles.
export const edge = (e, to) => {
  const [cx, cy] = mid(e);
  const [tx, ty] = to;
  const dx = tx - cx, dy = ty - cy;
  const w = Math.abs(num(e.width) || 0) / 2, h = Math.abs(num(e.height) || 0) / 2;
  const s = Math.min(dx ? w / Math.abs(dx) : Infinity, dy ? h / Math.abs(dy) : Infinity);
  return Number.isFinite(s) ? [cx + dx * s, cy + dy * s] : [cx, cy];
};

// Makes every element safe to draw. Before conversion (converted false) it drops what is not an
// object, gives each element an id, routes a bound arrow that has no x/y between its shapes, and
// drops non-finite sizes so conversion can fill them in. After conversion (converted true) it
// fills in every size and gives an arrow or line with no usable points a short one.
export const repair = (els, converted) => {
  const list = (Array.isArray(els) ? els : [])
    .filter((e) => e && typeof e === "object" && !Array.isArray(e))
    .map((e) => ({ ...e, id: e.id || crypto.randomUUID() }));
  const byId = new Map(list.map((e) => [e.id, e]));
  const route = (e) => {
    const a = byId.get(e.start?.id), b = byId.get(e.end?.id);
    if (!a || !b || !finite(a.x) || !finite(a.y) || !finite(b.x) || !finite(b.y)) return null;
    const p = edge(a, mid(b)), q = edge(b, mid(a));
    return { x: p[0], y: p[1], points: [[0, 0], [q[0] - p[0], q[1] - p[1]]] };
  };
  return list.map((source) => {
    const e = { ...source };
    const ends =
      !converted && (e.type === "arrow" || e.type === "line") && !(finite(e.x) && finite(e.y))
        ? route(e)
        : null;
    e.x = finite(e.x) ? num(e.x) : 0;
    e.y = finite(e.y) ? num(e.y) : 0;
    for (const k of ["width", "height", "angle", "fontSize"]) {
      const fallback = k === "fontSize" ? 16 : 0;
      if (!(k in e)) {
        if (converted && k !== "fontSize") e[k] = fallback;
        continue;
      }
      if (finite(e[k])) e[k] = num(e[k]);
      else if (converted) e[k] = fallback;
      else delete e[k];
    }
    if (Array.isArray(e.points)) {
      e.points = e.points
        .filter((p) => Array.isArray(p) && finite(p[0]) && finite(p[1]))
        .map(([x, y]) => [num(x), num(y)]);
      if (!e.points.length) {
        if (converted && (e.type === "arrow" || e.type === "line")) e.points = [[0, 0], [1, 0]];
        else delete e.points;
      }
    }
    if (ends) Object.assign(e, ends);
    return e;
  });
};

// Whether any element is still in the model's skeleton form: Excalidraw gives every full
// element a seed, and turns label, start and end into bound elements.
export const needsConversion = (els) =>
  (Array.isArray(els) ? els : []).some(
    (e) =>
      e && typeof e === "object" && (!("seed" in e) || "label" in e || "start" in e || "end" in e),
  );

// Skeletons and full elements may be mixed; `convert` (Excalidraw's convertToExcalidrawElements)
// fills in the skeletons.
export const normalize = (els, convert) =>
  repair(convert(repair(els, false), { regenerateIds: false }), true);
