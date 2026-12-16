/* the Guide lists every parameter from the schema, so a parameter added there is documented without touching this page */
(() => {
  const li = (p) => `<li><b>${esc(p.title)}</b> (${esc(p.unit).replace(/M\$/g, () => "M$CAD")}): ${esc(p.hint)}</li>`;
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

/* highlight the contents entry of the section being read */
(() => {
  const page = $("#page-about");
  const links = [...document.querySelectorAll(".toc a")];
  const secs = links.map((a) => document.getElementById(a.getAttribute("href").split("/").pop()));
  const mark = () => {
    const top = page.getBoundingClientRect().top + 24;
    let cur = 0;
    secs.forEach((s, i) => {
      if (s && s.getBoundingClientRect().top <= top + 40) cur = i;
    });
    if (page.scrollTop + page.clientHeight >= page.scrollHeight - 4) cur = secs.length - 1;
    links.forEach((a, i) => a.classList.toggle("on", i === cur));
  };
  page.addEventListener("scroll", mark, { passive: true });
  addEventListener("hashchange", () => setTimeout(mark, 50));
  addEventListener("resize", mark);
  mark();
})();
