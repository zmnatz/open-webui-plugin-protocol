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

// Shapes text is written inside, and every element that carries a label. The style of the text
// an arrow's label is rebuilt with; its words sit on the line and are never wrapped, so an arrow
// is only ever rebuilt, never resized.
const SHAPES = new Set(["rectangle", "ellipse", "diamond"]);
const LABELLED = new Set([...SHAPES, "arrow", "line"]);
const LABEL_STYLE = ["fontSize", "fontFamily", "textAlign", "verticalAlign", "strokeColor"];

// Whether the text of a container is wider or taller than it, or too broken to have been measured.
const overflowing = (box, t) =>
  !finite(t.width) ||
  !finite(t.height) ||
  num(t.width) > num(box.width) + 1 ||
  num(t.height) > num(box.height) + 1;

// A drawing holds full elements, and Excalidraw sizes a container only while building one: when
// the text of a stored shape changes, the words are measured again and the shape is left as it
// was, hanging out of the box on both sides. Such a shape is therefore handed back to the
// conversion with its text as a `label`, which wraps the words to the shape and grows its height.
// The width is kept, since widening a shape would push it into its neighbours; one with no usable
// width is sized from its text. A label given as plain text, as read_excalidraw reports it rather
// than in the { text: ... } form the conversion expects, is handed back the same way because the
// conversion would otherwise drop it.
export const fit = (els) => {
  const bound = new Map();
  for (const e of els) {
    const holder = e.type === "text" ? e.containerId : null;
    if (holder && !bound.has(holder)) bound.set(holder, e);
  }
  const labels = new Map();
  for (const e of els) {
    if (!LABELLED.has(e.type)) continue;
    const t = bound.get(e.id);
    const rebuilt = typeof e.label === "string" || (t && SHAPES.has(e.type) && overflowing(e, t));
    if (!rebuilt) continue;
    const label = {};
    if (t) for (const k of LABEL_STYLE) if (k in t) label[k] = t[k];
    label.text = typeof e.label === "string" ? e.label : typeof t?.text === "string" ? t.text : "";
    labels.set(e.id, label);
  }
  if (!labels.size) return els;
  const replaced = (e) =>
    e.type === "text" && labels.has(e.containerId) && bound.get(e.containerId) === e;
  return els
    .filter((e) => !replaced(e))
    .map((e) => {
      const label = labels.get(e.id);
      if (!label) return e;
      const still = (e.boundElements || []).filter((b) => b.type !== "text");
      const box = { ...e, label, boundElements: still };
      if (SHAPES.has(e.type)) {
        for (const k of ["width", "height"]) if (num(box[k]) < 1) delete box[k];
      }
      return box;
    });
};

// The place and size of a stored text element. The conversion moves one: it reads x/y as the
// middle of the words, where a stored element holds the corner, so every pass shifts the text
// half its own size up and to the left, out of the box the words were written to fit.
const geometry = (t) => {
  const kept = {};
  for (const k of ["x", "y", "angle"]) if (finite(t[k])) kept[k] = num(t[k]);
  for (const k of ["width", "height"]) if (num(t[k]) > 0) kept[k] = num(t[k]);
  return kept;
};

// One pass through `convert` (Excalidraw's convertToExcalidrawElements), which fills in the
// model's skeletons and refits the shapes `fit` handed back. `given` is what is handed to it and
// `stored` the elements it came from, so the words of a stored text element that was not rebuilt
// are put back where they were; a skeleton's own position is left to the conversion, which is
// what measures it.
const through = (stored, given, convert) => {
  const rebuilt = new Set(given.filter((e) => "label" in e).map((e) => e.id));
  const kept = new Map(
    stored
      .filter((e) => e.type === "text" && "seed" in e && !rebuilt.has(e.containerId))
      .map((e) => [e.id, e]),
  );
  return repair(convert(given, { regenerateIds: false }), true).map((e) => {
    const was = e.type === "text" ? kept.get(e.id) : null;
    return was ? { ...e, ...geometry(was) } : e;
  });
};

// Skeletons and full elements may be mixed. Conversion is tried twice because only a pass through
// it can refit a shape, and the first pass is what turns a model's skeleton into the full
// elements to check.
export const normalize = (els, convert) => {
  const whole = repair(els, false);
  const once = through(whole, fit(whole), convert);
  const again = fit(once);
  return again === once ? once : through(once, again, convert);
};
