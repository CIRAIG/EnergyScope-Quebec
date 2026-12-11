/* the Guide lists every parameter from the schema, so a parameter added there is documented without touching this page */
(() => {
  const li = (p) => `<li><b>${esc(p.title)}</b> (${esc(p.unit)}): ${esc(p.hint)}</li>`;
  $("#g-costs").innerHTML = SCHEMA.params
    .filter((p) => p.tab === "costs")
    .map(li)
    .join("");
  $("#g-limits").innerHTML = SCHEMA.params
    .filter((p) => p.tab === "limits")
    .map(li)
    .join("");
  $("#g-budgets").innerHTML = Object.values(SCHEMA.budgets)
    .map((b) => `${b.kt.toLocaleString("en-US")} kt CO2-eq (${esc(b.note)})`)
    .join(" and ");
  $("#g-trans").innerHTML = SCHEMA.transition.map((t) => `<li><b>${esc(t.title)}</b>: ${esc(t.help)}</li>`).join("");
})();
