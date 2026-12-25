// Filter of the search page. Without it, the page still shows the complete list.
const $ = (id) => document.getElementById(id);
const form = $("search"), { q, category, risk } = form.elements;
const menu = $("risks"), opener = $("open");
const groups = [...menu.querySelectorAll("[data-category]")];
const days = [...document.querySelectorAll(".day")].map((node) => ({
  node,
  stories: [...node.querySelectorAll("li")].map((item) => ({
    item, text: `${item.textContent} ${node.querySelector("h2").textContent}`.toLowerCase(),
  })),
}));

function apply() {
  const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
  let found = 0;
  for (const day of days) {
    let shown = 0;
    for (const { item, text } of day.stories) {
      const fits = (!category.value || item.dataset.category === category.value)
        && (!risk.value || item.dataset.risk === risk.value)
        && words.every((word) => text.includes(word));
      item.hidden = !fits;
      shown += fits;
    }
    day.node.hidden = !shown;
    found += shown;
  }
  $("count").textContent = found === 1 ? "1 story" : `${found} stories`;
  $("none").hidden = found > 0;
  $("clear").hidden = !(category.value || risk.value || words.length);
  // Only the risks of the chosen category are offered.
  for (const group of groups) {
    group.hidden = !!category.value && group.dataset.category !== category.value;
    for (const option of group.querySelectorAll("input")) option.disabled = group.hidden;
  }
  $("chosen").textContent = risk.value || "All risks";
  opener.setAttribute("aria-label", `Risk: ${$("chosen").textContent}`);
}

// The choice is kept in the address, so that it can be linked and survives "back".
function remember() {
  const state = new URLSearchParams();
  for (const [name, value] of [["category", risk.value ? "" : category.value], ["risk", risk.value], ["q", q.value.trim()]])
    if (value) state.set(name, value);
  try { history.replaceState(null, "", location.search + "#" + state); } catch {}
}

const groupOf = () => menu.querySelector("input:checked")?.closest("[data-category]")?.dataset.category;

function select(options, value) {
  for (const option of options) option.checked = option.value === value;
  if (![...options].some((option) => option.checked)) options[0].checked = true;
}

function read() {
  const state = new URLSearchParams(location.hash.slice(1));
  form.reset();
  q.value = state.get("q") || "";
  select(risk, state.get("risk") || "");
  select(category, groupOf() || state.get("category") || "");
  apply();
}

form.addEventListener("input", (event) => {
  if (event.target.name === "risk" && risk.value) select(category, groupOf());
  if (event.target.name === "category" && category.value && groupOf() !== category.value) select(risk, "");
  apply();
  remember();
});
form.addEventListener("submit", (event) => event.preventDefault());
$("clear").addEventListener("click", (event) => {
  event.preventDefault();
  form.reset();
  apply();
  remember();
  q.focus();
});

function toggle(open) {
  menu.hidden = !open;
  opener.setAttribute("aria-expanded", open);
  if (open) menu.querySelector("input:checked").focus();
}
opener.addEventListener("click", () => toggle(menu.hidden));
// A click chooses and closes. The arrow keys also cause clicks, but with detail 0.
menu.addEventListener("click", (event) => {
  if (event.detail && event.target.closest("label")) { toggle(false); opener.focus(); }
});
menu.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" && event.key !== "Enter") return;
  event.preventDefault();
  toggle(false);
  opener.focus();
});
document.addEventListener("pointerdown", (event) => {
  if (!menu.hidden && !event.target.closest(".menu")) toggle(false);
});
menu.addEventListener("focusout", (event) => {
  if (event.relatedTarget && !event.relatedTarget.closest(".menu")) toggle(false);
});
addEventListener("hashchange", read);
$("filters").hidden = $("bar").hidden = false;
read();
