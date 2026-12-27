// Charts of the start page. Plain SVG, no library. The data is embedded by standings.py.
const DATA = JSON.parse(document.getElementById("data").textContent);
const COLORS = DATA.colors, CATS = Object.keys(COLORS), RISKS = DATA.risks;
// Colours are the variables of theme.py, so the charts follow the dark mode.
const INK = "var(--ink)", MUTED = "var(--muted)", GRID = "var(--line)";
const HEAT = [1, 2, 3, 4, 5, 6].map((n) => `var(--heat${n})`);
const NS = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);
const tip = $("tip");

function el(name, attrs, parent, text) {
  const node = document.createElementNS(NS, name);
  for (const k in attrs) node.setAttribute(k, attrs[k]);
  if (text !== undefined) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}

// Each category has its own shape, so it is recognisable without its colour.
function mark(parent, cat, x, y, r = 5) {
  const s = { fill: COLORS[cat], stroke: "var(--surface)", "stroke-width": 1.5 }, p = (d) => el("path", { d, ...s }, parent);
  switch (CATS.indexOf(cat)) {
    case 0: return el("circle", { cx: x, cy: y, r, ...s }, parent);
    case 1: return el("rect", { x: x - r, y: y - r, width: 2 * r, height: 2 * r, ...s }, parent);
    case 2: return p(`M${x} ${y - r - 1}L${x + r + 1} ${y + r}L${x - r - 1} ${y + r}Z`);
    case 3: return p(`M${x} ${y - r - 2}L${x + r + 2} ${y}L${x} ${y + r + 2}L${x - r - 2} ${y}Z`);
    default: return p(`M${x} ${y + r + 1}L${x + r + 1} ${y - r}L${x - r - 1} ${y - r}Z`);
  }
}

function show(event, title, lines) {
  tip.replaceChildren();
  const head = document.createElement("b");
  head.textContent = title;
  tip.append(head);
  for (const line of lines) {
    const row = document.createElement("div");
    row.textContent = line;
    tip.append(row);
  }
  tip.hidden = false;
  const box = event.target.getBoundingClientRect();
  const x = event.clientX ?? box.x + box.width / 2, y = event.clientY ?? box.y;
  tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - tip.offsetWidth - 8)) + "px";
  tip.style.top = Math.max(8, y - tip.offsetHeight - 12) + "px";
}
const hide = () => { tip.hidden = true; };
function hover(node, title, lines) {
  node.setAttribute("tabindex", "0");
  node.setAttribute("aria-label", [title, ...lines].join(", "));
  node.addEventListener("pointermove", (e) => show(e, title, lines));
  node.addEventListener("focus", (e) => show(e, title, lines));
  node.addEventListener("pointerleave", hide);
  node.addEventListener("blur", hide);
}

// --- Data per day, week or month ---

const utc = (day) => new Date(day + "T00:00:00Z");
const fmt = (day, options) => utc(day).toLocaleDateString("en-GB", { timeZone: "UTC", ...options });
function keyOf(day, unit) {
  if (unit === "month") return day.slice(0, 7) + "-01";
  if (unit === "day") return day;
  const d = utc(day);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
}
const label = (key, unit) =>
  unit === "month" ? fmt(key, { month: "short", year: "2-digit" }) : fmt(key, { day: "numeric", month: "short" });

function summarise(days) {
  const total = days.reduce((sum, d) => sum + d.articles.reduce((a, b) => a + b, 0), 0) || 1;
  const rows = RISKS.map((risk, i) => ({
    i,
    articles: days.reduce((sum, d) => sum + d.articles[i], 0),
    points: days.reduce((sum, d) => sum + d.points[i], 0) / days.length,
  }));
  rows.forEach((r) => { r.share = (100 * r.articles) / total; });
  [...rows]
    .sort((a, b) => b.points - a.points || b.articles - a.articles || RISKS[a.i].short.localeCompare(RISKS[b.i].short))
    .forEach((r, n, sorted) => {
      const last = sorted[n - 1];
      r.place = n + 1; // position in the chart
      r.rank = last && last.points === r.points && last.articles === r.articles ? last.rank : r.place; // as in the table
    });
  return rows;
}
function periods(unit) {
  const groups = new Map();
  for (const day of DATA.days) {
    const key = keyOf(day.date, unit);
    groups.set(key, [...(groups.get(key) || []), day]);
  }
  return [...groups].map(([key, days]) => ({ key, label: label(key, unit), rows: summarise(days) }));
}

// --- Charts ---

function canvas(width, height, title) {
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "group", "aria-label": title });
  $("chart").replaceChildren(svg);
  return svg;
}
function message(text) {
  const p = document.createElement("p");
  p.textContent = text;
  $("chart").replaceChildren(p);
}
const TOO_SHORT = "A trend needs at least two periods. Choose a shorter period or come back when more days are recorded.";
function axis(svg, items, x, y) {
  const step = Math.ceil(items.length / 10);
  items.forEach((p, n) => {
    if ((items.length - 1 - n) % step === 0)
      el("text", { x: x(n), y, "text-anchor": "middle", fill: MUTED, "font-size": 12 }, svg, p.label);
  });
}
// Highlight one line, keep the others in the background.
function emphasise(svg, group) {
  const set = (on) => svg.querySelectorAll(".series").forEach((g) => { g.style.opacity = on && g !== group ? 0.15 : 1; });
  group.addEventListener("pointerenter", () => set(true));
  group.addEventListener("pointerleave", () => set(false));
  group.addEventListener("focusin", () => set(true));
  group.addEventListener("focusout", () => set(false));
}

function bump(items) {
  if (items.length < 2) return message(TOO_SHORT);
  const top = 10, W = 940, right = 330, H = 500;
  const svg = canvas(W, H, "Rank of the ten leading risks over time");
  const x = (n) => 40 + (n * (W - 40 - right)) / (items.length - 1), y = (rank) => 30 + (rank - 1) * 44;
  for (let r = 1; r <= top; r++) {
    el("line", { x1: 40, x2: W - right, y1: y(r), y2: y(r), stroke: GRID }, svg);
    el("text", { x: 14, y: y(r) + 4, fill: MUTED, "font-size": 12, "text-anchor": "middle" }, svg, r);
  }
  axis(svg, items, x, H - 24);
  const last = items[items.length - 1].rows.filter((r) => r.place <= top && r.points > 0);
  for (const { i } of last) {
    const risk = RISKS[i], group = el("g", { class: "series" }, svg);
    let path = "", open = false;
    items.forEach((p, n) => {
      const place = p.rows[i].place;
      if (place > top || p.rows[i].points === 0) { open = false; return; } // not among the ten: gap in the line
      path += `${open ? "L" : "M"}${x(n)} ${y(place)}`;
      open = true;
    });
    el("path", { d: path, fill: "none", stroke: "transparent", "stroke-width": 16 }, group);
    el("path", { d: path, fill: "none", stroke: COLORS[risk.category], "stroke-width": 2.5, "stroke-linejoin": "round" }, group);
    items.forEach((p, n) => {
      const r = p.rows[i];
      if (r.place > top || r.points === 0) return;
      if (items.length <= 31) mark(group, risk.category, x(n), y(r.place));
      hover(el("circle", { cx: x(n), cy: y(r.place), r: 12, fill: "transparent" }, group), risk.short,
        [p.label, `Rank ${r.rank}, ${Math.round(r.points)} points`, `${r.articles} articles`]);
    });
    el("text", { x: W - right + 14, y: y(items[items.length - 1].rows[i].place) + 4, fill: INK, "font-size": 13 }, group, risk.short.length > 46 ? risk.short.slice(0, 44) + "…" : risk.short);
    emphasise(svg, group);
  }
}

function slope(horizon) {
  const rows = summarise(DATA.days), W = 940, x1 = 370, x2 = W - 370, y = (p) => 46 + (p - 1) * 23;
  const svg = canvas(W, y(33) + 20, "Rank in the WEF report compared with the rank in the news");
  const head = { fill: INK, "font-size": 13, "font-weight": "bold" };
  el("text", { x: x1, y: 18, "text-anchor": "end", ...head }, svg, `WEF report, ${horizon === "two_years" ? "2 years" : "10 years"}`);
  el("text", { x: x2, y: 18, ...head }, svg, `Our news, ${DATA.days.length} ${DATA.days.length === 1 ? "day" : "days"}`);
  for (const r of rows) {
    const risk = RISKS[r.i], from = risk[horizon], group = el("g", { class: "series" }, svg);
    const line = { x1: x1 + 8, y1: y(from), x2: x2 - 8, y2: y(r.place) };
    const quiet = r.articles === 0;
    el("line", { ...line, stroke: quiet ? "var(--border)" : COLORS[risk.category], "stroke-width": quiet ? 1 : 2 }, group);
    hover(el("line", { ...line, stroke: "transparent", "stroke-width": 14 }, group), risk.short,
      [`WEF rank ${from}`, quiet ? "Not in the news so far" : `News rank ${r.rank}, ${r.articles} articles`]);
    mark(group, risk.category, x1 + 8, y(from), 4);
    if (!quiet) mark(group, risk.category, x2 - 8, y(r.place), 4);
    const text = { fill: quiet ? MUTED : INK, "font-size": 12 };
    el("text", { x: x1 - 4, y: y(from) + 4, "text-anchor": "end", ...text }, group, `${risk.short}  ${from}`);
    el("text", { x: x2 + 4, y: y(r.place) + 4, ...text }, group, `${quiet ? "–" : r.rank}  ${risk.short}`);
    emphasise(svg, group);
  }
}

function heatmap(items) {
  const left = 350, cell = Math.max(16, Math.min(64, Math.floor(570 / items.length))), h = 20, W = Math.max(940, left + items.length * cell + 10);
  const svg = canvas(W, 33 * h + 80, "Share of the articles per risk and period");
  const max = Math.max(...items.flatMap((p) => p.rows.map((r) => r.share))) || 1;
  const step = (share) => Math.min(HEAT.length - 1, Math.floor((share / max) * HEAT.length));
  RISKS.forEach((risk, row) => {
    const y = 8 + row * h;
    mark(svg, risk.category, 10, y + h / 2, 4);
    el("text", { x: 24, y: y + 14, fill: INK, "font-size": 12 }, svg, risk.short);
    items.forEach((p, n) => {
      const r = p.rows[row];
      const box = el("rect", { x: left + n * cell, y: y + 1, width: cell - 2, height: h - 2, rx: 3, fill: r.articles ? HEAT[step(r.share)] : "var(--soft)", class: "cell" }, svg);
      hover(box, risk.short, [p.label, `${r.share.toFixed(1)}% of the articles (${r.articles})`]);
    });
  });
  axis(svg, items, (n) => left + n * cell + cell / 2, 33 * h + 28);
  const y = 33 * h + 48;
  el("text", { x: left - 10, y: y + 11, "text-anchor": "end", fill: MUTED, "font-size": 12 }, svg, "Share of the articles: none");
  ["var(--soft)", ...HEAT].forEach((fill, n) => el("rect", { x: left + n * 24, y, width: 22, height: 14, rx: 3, fill }, svg));
  el("text", { x: left + 176, y: y + 11, fill: MUTED, "font-size": 12 }, svg, `${max.toFixed(0)}%`);
}

function categories(items) {
  if (items.length < 2) return message(TOO_SHORT);
  const W = 940, H = 430, right = 150, bottom = H - 50;
  const svg = canvas(W, H, "Share of the articles per category over time");
  const share = items.map((p) => CATS.map((c) => p.rows.reduce((sum, r) => sum + (RISKS[r.i].category === c ? r.share : 0), 0)));
  const max = Math.min(100, Math.ceil((Math.max(...share.flat()) || 1) / 10) * 10);
  const x = (n) => 50 + (n * (W - 50 - right)) / (items.length - 1), y = (v) => bottom - (v / max) * (bottom - 20);
  for (let v = 0; v <= max; v += max > 40 ? 20 : 10) {
    el("line", { x1: 50, x2: W - right, y1: y(v), y2: y(v), stroke: GRID }, svg);
    el("text", { x: 42, y: y(v) + 4, "text-anchor": "end", fill: MUTED, "font-size": 12 }, svg, v + "%");
  }
  axis(svg, items, x, H - 20);
  // Keep the labels at the line ends at least 17 px apart, inside the chart.
  const ends = CATS.map((c, k) => ({ k, y: y(share[items.length - 1][k]) })).sort((a, b) => a.y - b.y);
  ends.forEach((e, n) => { if (n) e.y = Math.max(e.y, ends[n - 1].y + 17); });
  const over = ends[ends.length - 1].y - bottom;
  if (over > 0) ends.forEach((e) => { e.y -= over; });
  CATS.forEach((c, k) => {
    const d = share.map((s, n) => `${n ? "L" : "M"}${x(n)} ${y(s[k])}`).join("");
    el("path", { d, fill: "none", stroke: COLORS[c], "stroke-width": 2, "stroke-linejoin": "round" }, svg);
    share.forEach((s, n) => { if (items.length <= 31 || n === items.length - 1) mark(svg, c, x(n), y(s[k])); });
    el("text", { x: W - right + 14, y: ends.find((e) => e.k === k).y + 4, fill: INK, "font-size": 13 }, svg, c);
  });
  const guide = el("line", { y1: 20, y2: bottom, stroke: MUTED, "stroke-width": 1, visibility: "hidden" }, svg);
  const width = (W - 50 - right) / (items.length - 1);
  items.forEach((p, n) => {
    const area = el("rect", { x: x(n) - width / 2, y: 10, width, height: bottom - 10, fill: "transparent" }, svg);
    const order = CATS.map((c, k) => [share[n][k], c]).sort((a, b) => b[0] - a[0]);
    hover(area, p.label, order.map(([v, c]) => `${v.toFixed(0)}%  ${c}`));
    for (const type of ["pointerenter", "focus"]) area.addEventListener(type, () => { guide.setAttribute("x1", x(n)); guide.setAttribute("x2", x(n)); guide.setAttribute("visibility", "visible"); });
    for (const type of ["pointerleave", "blur"]) area.addEventListener(type, () => guide.setAttribute("visibility", "hidden"));
  });
}

// --- Selection by the reader, kept in the address so that a view can be bookmarked ---

const TEXT = {
  table: "Latest ranking of all 33 risks.",
  bump: "Which risks rise or fall? The ten leading risks of the latest period. A rising line means more important; a gap means the risk was outside the top ten.",
  slope: "Does the news follow the WEF report? Left: rank by expected severity. Right: rank in our news over all recorded days. Grey lines: not in the news so far.",
  heatmap: "When was which risk in the news? The stronger the colour, the larger the share of the articles.",
  graph: "Which events are connected across countries and risks, and by what? Choose a point to see its connections and to open the article.",
  categories: "How do the five categories develop? Share of all relevant articles.",
};
function draw() {
  const view = document.querySelector("[name=view]:checked").value;
  const unit = $("period").value, horizon = $("horizon").value;
  hide();
  $("text").textContent = TEXT[view];
  $("table").hidden = view !== "table";
  $("chart").hidden = view === "table";
  $("legend").hidden = view === "table";
  $("graph-box").hidden = $("graph-after").hidden = view !== "graph";
  $("period-box").hidden = ["table", "slope", "graph"].includes(view);
  $("horizon-box").hidden = view !== "slope";
  if (view === "graph") knowledgeGraph();
  if (view === "bump") bump(periods(unit));
  if (view === "slope") slope(horizon);
  if (view === "heatmap") heatmap(periods(unit));
  if (view === "categories") categories(periods(unit));
}

// Both risk tables always show the same comparison.
function compare(period) {
  document.querySelectorAll("select.vs").forEach((s) => { s.value = period; });
  document.querySelectorAll("[data-vs]").forEach((n) => { n.hidden = n.dataset.vs !== period; });
}
document.querySelectorAll("select.vs").forEach((s) => s.addEventListener("change", () => compare(s.value)));
compare("day"); // browsers restore old selections when a page is reloaded

if (DATA.days.length) {
  $("controls").hidden = false;
  for (const c of CATS) {
    const item = document.createElement("span"), svg = el("svg", { width: 18, height: 16, "aria-hidden": "true" });
    mark(svg, c, 8, 8);
    item.append(svg, c);
    $("legend").append(item);
  }
  // Start with the longest period that already shows a development.
  $("period").value = ["month", "week", "day"].find((u) => periods(u).length > 1) || "day";
  const [view, unit, horizon] = location.hash.slice(1).split("-");
  const wanted = TEXT[view] && document.querySelector(`[name=view][value=${view}]`);
  if (wanted) { wanted.checked = true; $("trends").scrollIntoView(); }
  if (["day", "week", "month"].includes(unit)) $("period").value = unit;
  if (["two_years", "ten_years"].includes(horizon)) $("horizon").value = horizon;
  setupGraph();
  $("controls").addEventListener("change", () => {
    draw();
    const chosen = document.querySelector("[name=view]:checked").value;
    history.replaceState(null, "", `#${chosen}-${$("period").value}-${$("horizon").value}`);
  });
  draw();
}
