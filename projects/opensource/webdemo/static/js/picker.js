/* Choosing a technology or a resource: a search box, a category, a sub-category and the list of what matches. Used by the scenario form (Costs, Limits,
   Technical tabs) and by the Flows tab. The list is a <select> that holds the data (its value and change event are what the rest of the page reads);
   styledList() shows it as a list where the model's own name (HYDRO_DAM) is written in grey italics after the plain name. */

/* the visible list of a <select>: rebuilt when its options change, keeps the selection in step with it */
function styledList(sel) {
  const box = document.createElement("div");
  box.className = "ilist";
  box.tabIndex = 0;
  box.setAttribute("role", "listbox");
  sel.hidden = true;
  sel.after(box);
  const NAME = /^(.*) \(([A-Za-z0-9_]+)\)(?:\s+·\s+(.*))?$/;
  const render = () => {
    box.innerHTML = [...sel.options]
      .map((o, i) => {
        if (o.disabled) return `<div class="note" style="padding:8px">${esc(o.textContent)}</div>`;
        const m = NAME.exec(o.textContent);
        const inner = m ? `${esc(m[1])} <i class="mid">${esc(m[2])}</i>${m[3] ? `<small>${esc(m[3])}</small>` : ""}` : esc(o.textContent);
        return `<div class="it${i === sel.selectedIndex ? " on" : ""}" role="option" aria-selected="${i === sel.selectedIndex}" data-i="${i}">${inner}</div>`;
      })
      .join("");
  };
  const mark = () => {
    [...box.querySelectorAll(".it")].forEach((e) => {
      const on = +e.dataset.i === sel.selectedIndex;
      e.classList.toggle("on", on);
      e.setAttribute("aria-selected", on);
      if (on) e.scrollIntoView({ block: "nearest" });
    });
  };
  const choose = (i) => {
    if (i < 0 || i >= sel.options.length || sel.options[i].disabled) return;
    sel.selectedIndex = i;
    sel.dispatchEvent(new Event("change"));
  };
  new MutationObserver(render).observe(sel, { childList: true });
  sel.addEventListener("change", mark);
  box.onclick = (e) => {
    const it = e.target.closest(".it");
    if (it) choose(+it.dataset.i);
  };
  box.onkeydown = (e) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    choose(Math.max(0, Math.min(sel.options.length - 1, sel.selectedIndex + (e.key === "ArrowDown" ? 1 : -1))));
  };
  render();
}

/* search + category + sub-category + list, written once. ids: the element ids {q, group, sub, count, item}; pool(): the items to choose from
   ({id, name | label, group, sub}); allOption: offer "All n items of this sub-category"; keepGroup: keep the category when the list is rebuilt;
   selected(): the id to show as chosen; after(): called when the list has been rebuilt. */
function catalogPicker({ ids, pool, allOption = false, keepGroup = false, selected = () => null, after = () => {} }) {
  const el = (k) => document.getElementById(ids[k]);
  const nameOf = (x) => x.name || x.label || x.id;
  const opt1 = (v, t, on) => `<option value="${esc(v)}"${on ? " selected" : ""}>${esc(t)}</option>`;
  function groups() {
    const gs = [...new Set(pool().map((x) => x.group))].sort(byGroup),
      keep = el("group").value;
    el("group").innerHTML = gs.map((g) => opt1(g, g)).join("");
    if (keepGroup && gs.includes(keep)) el("group").value = keep;
    subs();
  }
  function subs() {
    const ss = [...new Set(pool().filter((x) => x.group === el("group").value).map((x) => x.sub))];
    el("sub").innerHTML = opt1("*", "All of this category") + ss.map((s) => opt1(s, s)).join("");
    items();
  }
  function items() {
    const q = el("q").value.trim().toLowerCase(),
      searching = q.length > 0,
      want = selected();
    el("group").disabled = el("sub").disabled = searching;
    let list;
    if (searching) {
      list = pool().filter((x) => (x.id + " " + nameOf(x)).toLowerCase().includes(q));
      el("item").innerHTML = list.length
        ? list.map((x) => opt1(x.id, `${nameOf(x)} (${x.id})  ·  ${x.group}`, x.id === want)).join("")
        : '<option value="" disabled>No match</option>';
    } else {
      const sub = el("sub").value;
      list = pool().filter((x) => x.group === el("group").value && (sub === "*" || x.sub === sub));
      el("item").innerHTML =
        (allOption && sub !== "*" ? opt1("*", "All " + list.length + " items of this sub-category") : "") +
        list.map((x) => opt1(x.id, `${nameOf(x)} (${x.id})`, x.id === want)).join("");
    }
    if (!want || ![...el("item").options].some((o) => o.value === want)) el("item").selectedIndex = -1; // nothing is chosen for the user
    el("count").textContent = (searching ? `${list.length} match${list.length === 1 ? "" : "es"}.` : `${list.length} in this selection.`) + " Click one to choose it.";
    after();
  }
  el("group").onchange = subs;
  el("sub").onchange = items;
  el("q").addEventListener("input", items);
  styledList(el("item"));
  return { groups, subs, items };
}
