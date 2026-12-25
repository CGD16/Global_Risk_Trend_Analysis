// Filter of the search page. Without it, the page still shows the complete list.
const $ = (id) => document.getElementById(id);
const form = $("search"), { q, category, risk } = form.elements;
const groups = [...risk.querySelectorAll("optgroup")];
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
  for (const group of groups) group.hidden = group.disabled = !!category.value && group.label !== category.value;
}

// The choice is kept in the address, so that it can be linked and survives "back".
function remember() {
  const state = new URLSearchParams();
  for (const [name, value] of [["category", risk.value ? "" : category.value], ["risk", risk.value], ["q", q.value.trim()]])
    if (value) state.set(name, value);
  try { history.replaceState(null, "", location.search + "#" + state); } catch {}
}

const groupOf = () => risk.selectedOptions[0]?.closest("optgroup")?.label;

function read() {
  const state = new URLSearchParams(location.hash.slice(1));
  form.reset();
  q.value = state.get("q") || "";
  risk.value = state.get("risk") || "";
  if (risk.selectedIndex < 0) risk.value = "";
  const wanted = groupOf() || state.get("category") || "";
  for (const chip of category) chip.checked = chip.value === wanted;
  if (!category.value) category[0].checked = true;
  apply();
}

form.addEventListener("input", (event) => {
  if (event.target === risk && risk.value) category.value = groupOf();
  if (event.target.name === "category" && category.value && groupOf() !== category.value) risk.value = "";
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
addEventListener("hashchange", read);
$("filters").hidden = $("bar").hidden = false;
read();
