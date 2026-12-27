// Knowledge graph of the start page. Uses the helpers of trends.js, which is loaded after
// this file in the same script. Plain SVG with a small force layout, no library.
const GRAPH = JSON.parse(document.getElementById("graph-data").textContent);
const MAX_SHOWN = 150;
const graphDays = GRAPH.articles.map((a) => a.date).sort();
const DAY_MS = 86400000;
const addDays = (day, n) => new Date(Date.parse(day + "T00:00:00Z") + n * DAY_MS).toISOString().slice(0, 10);
const dayNumber = (day) => Math.round((Date.parse(day) - Date.parse(graphDays[0])) / DAY_MS);
let selectedUrl = null;

// The part of the graph that lies in the chosen period.
function visibleGraph(from, to) {
  const inside = GRAPH.articles.filter((a) => a.date >= from && a.date <= to);
  const byStory = new Map();
  for (const a of inside) byStory.set(a.story, [...(byStory.get(a.story) || []), a]);
  let topics = GRAPH.topics.map((t) => ({ name: t.name, stories: t.stories.filter((s) => byStory.has(s)) })).filter((t) => t.stories.length > 1);
  let causes = GRAPH.causes.filter((c) => byStory.has(c.from) && byStory.has(c.to));
  const degree = new Map();
  const count = (s) => degree.set(s, (degree.get(s) || 0) + 1);
  topics.forEach((t) => t.stories.forEach(count));
  causes.forEach((c) => { count(c.from); count(c.to); });
  const connected = [...degree.keys()].reduce((n, s) => n + byStory.get(s).length, 0);
  // The best connected stories first, up to the limit.
  const keep = new Set();
  let shown = 0;
  for (const [s] of [...degree].sort((a, b) => b[1] - a[1] || a[0] - b[0])) {
    if (shown + byStory.get(s).length > MAX_SHOWN) continue;
    keep.add(s);
    shown += byStory.get(s).length;
  }
  topics = topics.map((t) => ({ ...t, stories: t.stories.filter((s) => keep.has(s)) })).filter((t) => t.stories.length > 1);
  causes = causes.filter((c) => keep.has(c.from) && keep.has(c.to));
  const used = new Set([...topics.flatMap((t) => t.stories), ...causes.flatMap((c) => [c.from, c.to])]);
  const articles = inside.filter((a) => used.has(a.story));
  const loose = Object.entries(GRAPH.loose).reduce((n, [day, k]) => n + (day >= from && day <= to ? k : 0), 0) + inside.length - connected;
  return { articles, topics, causes, connected, loose };
}

const groupKey = (day, unit) => (unit === "year" ? day.slice(0, 4) + "-01-01" : keyOf(day, unit));
const groupLabel = (key, unit) => (unit === "year" ? key.slice(0, 4) : unit === "week" ? "Week of " + label(key, unit) : label(key, unit));

const textWidth = (topic) => topic.name.length * 7.4 + 8;

// Articles stay in the column of their period, topics move freely between them.
function layout(nodes, links, columns, width, height) {
  const col = width / columns.length;
  nodes.forEach((n, i) => {
    n.home = n.column === undefined ? null : (n.column + 0.5) * col;
    n.x = n.home ?? width / 2;
    n.x += Math.cos(i * 2.4) * col * 0.25; // the same picture on every visit
    n.y = height / 2 + Math.sin(i * 2.4) * height * 0.35 * Math.sqrt((i + 1) / nodes.length);
  });
  for (const n of nodes) if (n.home === null) {
    const own = links.filter((l) => l.a === n).map((l) => l.b);
    n.x = own.reduce((sum, m) => sum + m.x, 0) / own.length;
  }
  for (let step = 0; step < 320; step++) {
    const cool = 1 - step / 320;
    for (const n of nodes) { n.dx = 0; n.dy = (height / 2 - n.y) * 0.004; }
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const a = nodes[i], b = nodes[j];
      const x = a.x - b.x || 0.1, y = a.y - b.y || 0.1, d2 = Math.max(25, x * x + y * y);
      if (d2 > 40000) continue;
      const f = (a.topic || b.topic ? 1100 : 700) / d2, d = Math.sqrt(d2);
      a.dx += (x / d) * f * 3; a.dy += (y / d) * f * 3; b.dx -= (x / d) * f * 3; b.dy -= (y / d) * f * 3;
    }
    for (const l of links) {
      const x = l.b.x - l.a.x, y = l.b.y - l.a.y, d = Math.hypot(x, y) || 1;
      const f = (d - (l.kind === "same" ? 22 : 70)) * (l.kind === "same" ? 0.12 : 0.03);
      l.a.dx += (x / d) * f; l.a.dy += (y / d) * f; l.b.dx -= (x / d) * f; l.b.dy -= (y / d) * f;
    }
    for (const n of nodes) {
      const limit = 14 * cool + 1;
      n.x += Math.max(-limit, Math.min(limit, n.dx));
      n.y += Math.max(-limit, Math.min(limit, n.dy));
      if (n.home !== null) n.x = Math.max(n.home - col / 2 + 12, Math.min(n.home + col / 2 - 12, n.x));
      const edge = n.topic ? Math.min(width / 2, textWidth(n) / 2) : 12;
      n.x = Math.max(edge, Math.min(width - edge, n.x));
      n.y = Math.max(16, Math.min(height - 16, n.y));
    }
    // Labels are wide: move them up or down until they cover neither labels nor points.
    for (const t of nodes) if (t.topic) for (const n of nodes) {
      if (n === t || Math.abs(n.x - t.x) > textWidth(t) / 2 + (n.topic ? textWidth(n) / 2 : 10)) continue;
      const gap = t.y - n.y, need = n.topic ? 22 : 20;
      if (Math.abs(gap) < need) t.y += (gap < 0 ? -1 : 1) * (need - Math.abs(gap)) * 0.6;
    }
  }
  // Leave out the empty space above and below.
  const top = Math.min(...nodes.map((n) => n.y)) - 18;
  for (const n of nodes) n.y -= top;
  return Math.max(...nodes.map((n) => n.y)) + 18;
}

function knowledgeGraph() {
  $("detail").hidden = true;
  if (!GRAPH.articles.length) {
    $("graph-box").hidden = $("graph-after").hidden = true;
    return message("No connected articles have been recorded yet. Come back after the next briefing.");
  }
  const from = $("from").value, to = $("to").value, unit = $("group").value;
  const { articles, topics, causes, connected, loose } = visibleGraph(from, to);
  $("graph-info").textContent = `${articles.length} of ${connected} connected articles shown. ${loose} articles without a connection are not shown.`;
  if (!articles.length) return message("No connections in this period. Choose a longer one.");

  const columns = [...new Set(articles.map((a) => groupKey(a.date, unit)))].sort();
  const nodes = articles.map((a) => ({ ...a, column: columns.indexOf(groupKey(a.date, unit)) }));
  const stories = new Map();
  for (const n of nodes) stories.set(n.story, [...(stories.get(n.story) || []), n]);
  // The first article stands for its story, the others hang on it.
  const links = [];
  for (const [first, ...others] of stories.values()) for (const n of others) links.push({ a: first, b: n, kind: "same" });
  for (const c of causes) {
    const pick = (s) => stories.get(s).find((n) => n.url === c.url) || stories.get(s)[0];
    links.push({ a: pick(c.from), b: pick(c.to), kind: "cause", text: c.text });
  }
  for (const t of topics) {
    const node = { topic: true, name: t.name, stories: t.stories };
    nodes.push(node);
    for (const s of t.stories) links.push({ a: node, b: stories.get(s)[0], kind: "topic" });
  }

  const width = Math.max(940, columns.length * 90), top = 34;
  const height = layout(nodes, links, columns, width, Math.min(760, 300 + nodes.length * 4));
  const svg = canvas(width, height + top, "Articles connected by topics, causes and effects");
  const arrow = el("marker", { id: "arrow", viewBox: "0 0 8 8", refX: 15, refY: 4, markerWidth: 8, markerHeight: 8, markerUnits: "userSpaceOnUse", orient: "auto" }, el("defs", {}, svg));
  el("path", { d: "M0 0L8 4L0 8Z", fill: INK }, arrow);
  const col = width / columns.length, step = Math.ceil(columns.length / Math.floor(width / 90));
  columns.forEach((key, n) => {
    if (n) el("line", { x1: n * col, x2: n * col, y1: 0, y2: height + top, stroke: GRID }, svg);
    if (n % step === 0) el("text", { x: (n + 0.5) * col, y: 16, "text-anchor": "middle", fill: MUTED, "font-size": 12 }, svg, groupLabel(key, unit));
  });
  const area = el("g", { transform: `translate(0 ${top})` }, svg);
  for (const l of links) {
    const style = { same: { stroke: "var(--border)", "stroke-width": 1 }, topic: { stroke: MUTED, "stroke-width": 1, "stroke-opacity": 0.55 }, cause: { stroke: INK, "stroke-width": 2, "marker-end": "url(#arrow)" } }[l.kind];
    l.line = el("line", { x1: l.a.x, y1: l.a.y, x2: l.b.x, y2: l.b.y, ...style }, area);
  }
  for (const n of nodes) {
    n.group = el("g", { class: "node", role: "button" }, area);
    if (n.topic) {
      el("text", { x: n.x, y: n.y + 4, "text-anchor": "middle", fill: INK, "font-size": 13, "font-weight": "bold", stroke: "var(--surface)", "stroke-width": 5, "paint-order": "stroke" }, n.group, n.name);
      hover(n.group, n.name, [`${n.stories.length} stories`]);
    } else {
      el("circle", { cx: n.x, cy: n.y, r: 12, fill: "transparent", stroke: "transparent", "stroke-width": 2, class: "ring" }, n.group);
      const shape = mark(n.group, n.category, n.x, n.y, 6);
      if (!n.ok) { shape.setAttribute("fill", "var(--surface)"); shape.setAttribute("stroke", COLORS[n.category]); shape.setAttribute("stroke-width", 2); }
      hover(n.group, n.title, [`${n.source}, ${fmt(n.date, { day: "numeric", month: "short", year: "numeric" })}`, n.ok ? "Confirmed" : "Unconfirmed"]);
    }
    const choose = () => { selectedUrl = n.topic ? null : n.url; select(n, nodes, links); $("detail").scrollIntoView({ block: "nearest" }); };
    n.group.addEventListener("click", choose);
    n.group.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); } });
  }
  svg.addEventListener("click", (e) => { if (!e.target.closest(".node")) { selectedUrl = null; select(null, nodes, links); } });
  const again = nodes.find((n) => !n.topic && n.url === selectedUrl);
  if (again) select(again, nodes, links);
}

// Highlight the story or topic with its neighbours and explain the connections.
function select(node, nodes, links) {
  const box = $("detail");
  box.replaceChildren();
  box.hidden = !node;
  const own = new Set(node ? (node.topic ? [node] : nodes.filter((n) => n.story === node.story)) : nodes);
  const near = new Set(own);
  const active = links.filter((l) => own.has(l.a) || own.has(l.b));
  for (const l of active) { near.add(l.a); near.add(l.b); }
  // Behind a topic are the other stories that share it.
  if (node && !node.topic) for (const l of links) if (l.kind === "topic" && near.has(l.a) && l.a.topic) { near.add(l.b); active.push(l); }
  nodes.forEach((n) => { n.group.style.opacity = near.has(n) ? 1 : 0.15; });
  links.forEach((l) => { l.line.style.opacity = !node || active.includes(l) ? 1 : 0.08; });
  if (!node) return;

  const add = (name, text, parent = box) => { const e = document.createElement(name); e.textContent = text; parent.append(e); return e; };
  const jump = (target, parent) => { const b = add("button", target.title, parent); b.type = "button"; b.addEventListener("click", () => { selectedUrl = target.url; select(target, nodes, links); }); };
  if (node.topic) {
    add("h3", node.name);
    add("p", `This topic occurs in ${node.stories.length} stories:`);
    const list = add("ul", "");
    for (const l of active) jump(l.b, add("li", "", list));
    return;
  }
  add("h3", node.title);
  add("p", `${node.source}, ${fmt(node.date, { day: "numeric", month: "long", year: "numeric" })}. ${node.ok ? "Confirmed by at least two independent sources." : "Unconfirmed, not part of a briefing."}`);
  const link = add("a", "Read article", add("p", ""));
  link.href = node.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  const list = document.createElement("ul");
  for (const l of links) {
    if (l.kind === "cause" && (own.has(l.a) || own.has(l.b))) {
      const isCause = own.has(l.a), item = add("li", isCause ? "Led to: " : "Caused by: ", list);
      jump(isCause ? l.b : l.a, item);
      add("div", l.text, item);
    }
    if (l.kind === "topic" && own.has(l.b)) {
      const item = add("li", `${l.a.name}: `, list);
      links.filter((m) => m.a === l.a && m.b !== l.b).forEach((m, i) => { if (i) item.append("; "); jump(m.b, item); });
    }
  }
  if (list.children.length) { add("p", "Connected with:"); box.append(list); }
  const others = [...own].filter((n) => n !== node);
  if (others.length) {
    add("p", "Same story:");
    const same = add("ul", "");
    for (const n of others) { const item = add("li", "", same); jump({ ...n, title: `${n.source}: ${n.title}` }, item); }
  }
}

// Date fields and slider always show the same period; the start is never after the end.
function setPeriod(from, to, moved) {
  const first = graphDays[0], last = graphDays[graphDays.length - 1];
  const clamp = (d) => (!d || d < first ? first : d > last ? last : d);
  from = clamp(from); to = to ? clamp(to) : last;
  if (from > to) { if (moved === "from") to = from; else from = to; }
  for (const [id, value] of [["from", from], ["to", to]]) {
    $(id).min = first; $(id).max = last; $(id).value = value;
    const range = $(id + "-range");
    range.min = 0; range.max = dayNumber(last); range.value = dayNumber(value);
    range.setAttribute("aria-valuetext", value);
  }
  // At the right end both handles can meet; the start handle must stay reachable.
  $("from-range").style.zIndex = dayNumber(from) > dayNumber(last) / 2 ? 2 : 1;
  $("to-range").style.zIndex = 1;
}
function setupGraph() {
  if (!graphDays.length) return;
  const last = graphDays[graphDays.length - 1];
  setPeriod(addDays(last, -6), last);
  $("group").value = "day";
  for (const id of ["from", "to"]) {
    $(id).addEventListener("change", () => { setPeriod($("from").value, $("to").value, id); knowledgeGraph(); });
    $(id + "-range").addEventListener("input", () => {
      const day = addDays(graphDays[0], Number($(id + "-range").value));
      setPeriod(id === "from" ? day : $("from").value, id === "to" ? day : $("to").value, id);
      knowledgeGraph();
    });
  }
  $("group").addEventListener("change", knowledgeGraph);
}
