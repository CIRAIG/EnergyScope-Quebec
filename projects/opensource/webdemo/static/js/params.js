/* "All parameters" page: every value of the model in one searchable list. The list is virtual: only the rows that are on screen exist in the page,
   so 94 000 values scroll as easily as 10. A value that the scenario can change has an Edit button; the others are read-only. */
(function () {
  const H = 30; // row height, px
  let AP = null, // {params:[{n,sets,rows}], edit, why}
    ROWS = [], // every value: {p: parameter, k: indices, v: value, s: search text}
    SHOWN = [], // indices into ROWS that pass the filters
    editing = -1,
    typed = "",
    kind = "all",
    internal = false, // the bookkeeping parameters of the model are hidden unless asked for
    target = "layer", // where an edit goes when a reference layer is active: "layer" (the values of the layer) or "scenario"
    loading = false;
  let TECHS = null; // the technologies of the catalog: a flow of a resource is not edited
  const isTech = (id) => !!CAT && (TECHS || (TECHS = new Set(CAT.technologies.map((t) => t.id)))).has(id);
  const MON = MONTH_NAMES;
  const yearOf = (x) => (typeof x === "string" && x.startsWith("YEAR_") ? x.slice(5) : x);
  const nameOf = (r) => (r.uni ? `${r.p}(all years)` : r.k.length === 1 && r.k[0] === "" ? r.p : `${r.p}(${r.k.map(yearOf).join(",")})`);
  const monthOf = (r) => (r.p === "c_op" ? MON[r.k[2] - 1] : "");
  const itemOf = (r) => r.k.find((x) => typeof x === "string" && NAMES[x]);
  const show = (v) =>
    v === null ? "no limit" : Math.abs(v) >= 1e5 || (v !== 0 && Math.abs(v) < 1e-3) ? Number(v.toPrecision(6)).toExponential() : Number(v.toPrecision(6)).toLocaleString("en-US", { maximumFractionDigits: 6 });
  const metaOf = (r) => {
    const e = AP.edit[r.p];
    if (!e) return null;
    const n = r.k.length,
      yr = String(r.k[0]).startsWith("YEAR_");
    return yr && ((e.shape === "item" && n === 2) || (e.shape === "year" && n === 1) || (e.shape === "item_month" && n === 3) || (e.shape === "flow" && n === 3 && isTech(r.k[1]))) ? e : null;
  };
  /* why this value cannot be changed in the calculation that is selected on the New run page ("" when it can) */
  function blocked(r, m) {
    if (r.uni) return mode === "pathway" ? "" : `${m.title} only matters in a pathway: choose "Pathway" on the New run page.`; // every year, historical ones included
    const y = +yearOf(r.k[0]);
    if (mode === "pathway") return FUTURE.map(Number).includes(y) ? "" : `${y} is a historical year: it cannot be changed in a pathway.`;
    if (m.pathway_only) return `${m.title} only matters in a pathway: choose "Pathway" on the New run page.`;
    const sel = $("#year");
    return [...sel.options].some((o) => +o.value === y) ? "" : `${y} is not a year of the snapshot calculation.`;
  }
  /* the short word shown instead of the Edit button: why the value is greyed out (the full sentence is in the tooltip) */
  const shortWhy = (why) => (/historical/.test(why) ? "historical year" : /only matters in a pathway/.test(why) ? "pathway only" : "year not used");
  const toLayer = () => !!LAYER.name && target === "layer";
  const layerCellOf = (r) => (r.uni ? r.uni.map((x) => LAYER.cells.get(lkey(x.p, x.k))).find(Boolean) : LAYER.cells.get(lkey(r.p, r.k)));
  /* the value of a row; for the row of all years, the common value (null when the years differ: the model's own value is then shown by year) */
  const valueOf = (r) => {
    if (!r.uni) return layerCellOf(r) ? layerCellOf(r).v : r.v;
    const vs = r.uni.map((x) => (LAYER.cells.get(lkey(x.p, x.k)) || x).v);
    return vs.every((v) => v === vs[0]) ? vs[0] : undefined;
  };
  const whyNot = (r) => AP.why[r.p] || "Not modifiable from the interface.";
  /* the scenario changes this value: what it becomes ("set" changes) or that it is changed */
  function inScenario(r, m) {
    const y = +yearOf(r.k[0]),
      it = m.shape === "year" ? null : r.k[1];
    return changes.find(
      (c) =>
        c.param === r.p &&
        (m.shape === "system" || m.shape === "year" ? c.scope === "system" : c.scope === "item" && c.target === it) &&
        (c.years ? c.years.map(Number).includes(y) : true) &&
        (m.shape !== "item_month" || !c.months || c.months.includes(+r.k[2]))
    );
  }

  async function load() {
    if (AP || loading) return;
    loading = true;
    $("#pp-note").textContent = "Loading the parameters...";
    try {
      AP = await (await fetch("/allparams")).json();
    } catch (e) {
      AP = { params: [], edit: {}, why: {}, missing: true };
    }
    loading = false;
    if (AP.missing || !AP.params.length) {
      $("#pp-note").textContent = "The list of parameters has not been built yet. Developers: run python tools/build_all.py in the webdemo folder.";
      return;
    }
    ROWS = [];
    for (const p of AP.params)
      for (const r of p.rows) {
        const o = { p: p.n, k: r.slice(0, -1), v: r[r.length - 1] };
        ROWS.push(o);
      }
    // a parameter with one value for all years (the social discount rate) is one row that stands for every year
    const uni = {};
    for (const r of ROWS) if (AP.edit[r.p] && AP.edit[r.p].uniform) (uni[r.p] = uni[r.p] || []).push(r);
    for (const g of Object.values(uni)) {
      g[0].uni = g;
      g.slice(1).forEach((x) => (x.hide = true));
    }
    const sel = $("#pp-param");
    sel.innerHTML =
      `<option value="">All parameters (${AP.params.length})</option>` +
      AP.params.map((p) => `<option value="${esc(p.n)}">${esc(p.n)}${AP.edit[p.n] ? " (editable)" : ""} - ${p.rows.length.toLocaleString("en-US")}</option>`).join("");
    $("#pp-note").textContent = "";
    prepare();
    filter();
  }
  /* the text each row is searched on: its name and the name of its technology or resource (done once the catalog is known) */
  function prepare() {
    for (const r of ROWS) r.s = (nameOf(r) + " " + (itemOf(r) ? labelOf(itemOf(r)) : "")).toLowerCase();
  }
  function filter() {
    const raw = $("#pp-q").value.toLowerCase().replace(/\s+/g, ""),
      // a name typed like c_inv(2030,CAR_EV): rows whose name starts with it; * stands for any year or item, as in c_inv(*,CAR_EV)
      full = raw.includes("(") ? new RegExp("^" + raw.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, "[^,)]*")) : null,
      q = full ? [] : $("#pp-q").value.toLowerCase().split(/\s+/).filter(Boolean),
      p = $("#pp-param").value;
    SHOWN = [];
    for (let i = 0; i < ROWS.length; i++) {
      const r = ROWS[i];
      if (r.hide) continue;
      if (p && r.p !== p) continue;
      if (kind === "layer" ? !LAYER.cells.has(lkey(r.p, r.k)) : kind !== "all" && (kind === "edit") !== !!metaOf(r)) continue;
      if (!internal && AP.internal.includes(r.p) && p !== r.p) continue;
      if (full ? !full.test(r.s.replace(/\s+/g, "")) : q.length && !q.every((t) => r.s.includes(t))) continue;
      SHOWN.push(i);
    }
    editing = -1;
    bulkUpdate();
    $("#pp-count").textContent = `${SHOWN.length.toLocaleString("en-US")} of ${ROWS.length.toLocaleString("en-US")} values`;
    $("#pp-hidden").textContent = internal ? "" : `(${ROWS.filter((r) => AP.internal.includes(r.p)).length.toLocaleString("en-US")} internal values hidden)`;
    $("#pp-internal-help").style.display = internal ? "" : "none";
    $("#pp-list").scrollTop = 0;
    let w = 0; // the name column is as wide as the longest name shown (a name must never be cut)
    for (const i of SHOWN) w = Math.max(w, nameOf(ROWS[i]).length);
    $("#page-params").style.setProperty("--ppn", Math.min(760, Math.max(230, Math.ceil(w * 7.7) + 16)) + "px");
    paint();
  }
  function rowHtml(i, pos) {
    const r = ROWS[i],
      m = metaOf(r),
      it = itemOf(r),
      sc = m && inScenario(r, m);
    const lc = layerCellOf(r),
      free = m && (toLayer() || !blocked(r, m)); // a layer can hold any year: the limits of the calculation only concern the scenario
    let status = "",
      val = esc(valueOf(r) === undefined ? "differs by year" : show(valueOf(r)));
    if (m && editing === i)
      val = `<input id="pp-edit" type="number" step="any" value="${esc(typed)}" ${m.vmin !== undefined && m.vmin !== null ? `min="${m.vmin}"` : ""} ${m.vmax ? `max="${m.vmax}"` : ""}>`;
    if (m && editing === i) status = `<button class="chip add" data-act="add" data-i="${i}">Add to scenario</button> <button class="chip" data-act="cancel">Cancel</button>`;
    else if (m && !free) status = `<span class="pp-ro" data-why="${esc(blocked(r, m))}" title="${esc(blocked(r, m))}">${shortWhy(blocked(r, m))}</span>` + (sc ? ` <span class="pp-in">in scenario</span>` : "");
    else if (m) status = `<button class="chip" data-act="edit" data-i="${i}">Edit</button>` + (lc ? ` <button class="chip" data-act="unlayer" data-i="${i}" title="Back to the model's value ${esc(show(r.v))}">Reset</button> <span class="pp-in" title="The model's own value is ${esc(show(r.v))}">layer</span>` : "") + (sc ? ` <span class="pp-in" title="${esc(sc.desc || "")}">in scenario${sc.op === "set" && sc.value !== undefined && !Array.isArray(sc.value) ? ": " + esc(show(sc.value)) : ""}</span>` : "");
    else status = `<span class="pp-ro" data-why="${esc(whyNot(r))}" title="${esc(whyNot(r))}">read-only</span>`;
    const unit = m ? ` <span class="pp-unit">${esc(unitFor(m.unit, r.k[1]))}</span>` : "";
    return `<div class="pp-row${free ? "" : " ro"}${lc ? " lay" : ""}" style="top:${pos * H}px"><span class="pp-name" title="${esc(nameOf(r))}">${esc(nameOf(r))}</span><span class="pp-desc" title="${esc(m ? m.title : "")}">${esc((it ? labelOf(it) : m ? m.title : "") + (monthOf(r) ? " - " + monthOf(r) : ""))}</span><span class="r">${val}${editing === i ? "" : unit}</span><span class="pp-st">${status}</span></div>`;
  }
  function paint() {
    const box = $("#pp-list");
    if (!box || !AP || !ROWS.length) return;
    const top = box.scrollTop,
      from = Math.max(0, Math.floor(top / H) - 6),
      to = Math.min(SHOWN.length, Math.ceil((top + box.clientHeight) / H) + 6);
    $("#pp-space").style.height = SHOWN.length * H + "px";
    let html = "";
    for (let p = from; p < to; p++) html += rowHtml(SHOWN[p], p);
    $("#pp-space").innerHTML = html;
    if (!SHOWN.length) $("#pp-space").innerHTML = `<p class="note" style="padding:14px">No value matches.</p>`;
    const e = $("#pp-edit");
    if (e) {
      e.oninput = () => (typed = e.value);
      e.onkeydown = (ev) => {
        if (ev.key === "Enter") commit(editing);
        if (ev.key === "Escape") {
          editing = -1;
          paint();
        }
      };
      if (document.activeElement !== e) e.focus();
    }
  }
  /* put the edited value in the scenario of the New run page: one value, one year */
  function commit(i) {
    commitRow(ROWS[i], parseFloat(typed));
  }
  /* put one value (a row of the list, or a flow of the table) into the layer or the scenario */
  function commitRow(r, v) {
    const m = metaOf(r),
      y = +yearOf(r.k[0]);
    if (isNaN(v) || (m.shape !== "flow" && v < 0) || (m.vmin !== null && m.vmin !== undefined && v < m.vmin) || (m.vmax && v > m.vmax))
      return toast(`Enter a value between ${m.vmin ?? 0} and ${m.vmax ?? "no maximum"} (${esc(unitFor(m.unit, r.k[1]))}).`);
    if (toLayer()) {
      const cell = { p: r.p, k: r.k, v };
      layerSetMany(r.uni ? r.uni.map((x) => ({ p: x.p, k: x.k, v })) : [cell, ...schoolbusCells([cell])]).then((ok) => ok && toast(`Saved in the layer "${esc(LAYER.name)}".`, 2500));
      editing = -1;
      return paint();
    }
    const why = blocked(r, m);
    const c =
      m.shape !== "year"
        ? { param: r.p, op: "set", value: v, scope: "item", target: r.k[1], where: labelOf(r.k[1]), years: null, ...(m.shape === "item_month" ? { months: [+r.k[2]] } : {}), ...(m.shape === "flow" ? { flow: r.k[2] } : {}) }
        : { param: r.p, op: "set", value: v, scope: "system", years: null, where: "" };
    if (why) return toast(why);
    if (r.uni) c.years = null; // one value for all years
    else if (mode === "pathway") c.years = [FUTURE.find((x) => +x === y)];
    else {
      const sel = $("#year");
      if (+sel.value !== y) {
        sel.value = String(y);
        sel.dispatchEvent(new Event("change"));
        toast(`Calculation year of the New run page set to ${y}.`);
      }
    }
    if (m.shape !== "year") {
      if (!tryAdd(c)) return;
    } else {
      c.desc = sysDesc(c);
      if (PUBSD.test(c.param)) dropAuto(c.param, c.years);
      const fix = schoolbusScenario(c);
      addChange(c);
      fix.forEach(addChange);
    }
    editing = -1;
    paint();
  }
  window.paramsRoute = function () {
    load().then(() => paint()); // the calculation may have changed since the last visit: what can be edited depends on it
  };
  $("#pp-internal").onchange = (e) => {
    internal = e.target.checked;
    ROWS.length && filter();
  };
  $("#pp-q").oninput = () => ROWS.length && filter();
  $("#pp-param").onchange = () => filter();
  $$("#pp-kind button").forEach(
    (b) =>
      (b.onclick = () => {
        kind = b.dataset.v;
        $$("#pp-kind button").forEach((x) => x.classList.toggle("on", x === b));
        filter();
      })
  );
  $("#pp-list").onscroll = () => paint();
  /* several values at once: every editable value of the list as filtered (one parameter), multiplied or set */
  let bop = "mult";
  const rowsToChange = () =>
    SHOWN.length > 3000
      ? []
      : SHOWN.map((i) => ROWS[i]).filter((r) => {
          const m = metaOf(r);
          return m && (toLayer() || !blocked(r, m));
        });
  /* the values of the layer among those shown (any parameter): put back to the model's own values, all at once */
  const layerRowsShown = () => (LAYER.name && SHOWN.length <= 100000 ? SHOWN.map((i) => ROWS[i]).filter((r) => layerCellOf(r)) : []);
  function resetUpdate() {
    const n = layerRowsShown().length;
    $("#pp-breset").style.display = n ? "" : "none";
    $("#pp-breset-txt").innerHTML = `<b>${n}</b> of the values shown ${n > 1 ? "are" : "is"} set in the layer <b>${esc(LAYER.name)}</b>. Filter the list (search, parameter, "In the layer") to choose which.`;
    $("#pp-breset-btn").textContent = `Reset ${n} value${n > 1 ? "s" : ""} to the model's values`;
  }
  $("#pp-breset-btn").onclick = async () => {
    const rs = layerRowsShown();
    if (!rs.length) return;
    if (!(await askConfirm(`Put ${rs.length} value${rs.length > 1 ? "s" : ""} of the layer "${LAYER.name}" back to the model's own values?`, "Reset", true))) return;
    const keys = rs.flatMap((r) => (r.uni ? r.uni : [r]).map((x) => [x.p, x.k]));
    layerUnsetMany(keys).then((ok) => ok && toast(`${rs.length} value${rs.length > 1 ? "s" : ""} reset in the layer "${esc(LAYER.name)}".`, 3500));
  };
  function bulkUpdate() {
    resetUpdate();
    const rs = rowsToChange(),
      box = $("#pp-bulk");
    if (rs.length < 2) return (box.style.display = "none");
    const ps = new Set(rs.map((r) => r.p));
    box.style.display = "";
    $("#pp-bulk-txt").innerHTML =
      ps.size > 1
        ? `<b>${rs.length}</b> values are shown: choose <b>one parameter</b> in the menu above to change them all at once.`
        : `Change the <b>${rs.length}</b> values shown (${esc(AP.edit[[...ps][0]].title)}) ${toLayer() ? `in the layer <b>${esc(LAYER.name)}</b>` : "in the scenario"}:`;
    $("#pp-bapply").disabled = ps.size > 1;
    $("#pp-bapply").textContent = `Apply to ${rs.length} values`;
  }
  $$("#pp-bop button").forEach(
    (b) =>
      (b.onclick = () => {
        bop = b.dataset.v;
        $$("#pp-bop button").forEach((x) => x.classList.toggle("on", x === b));
        $("#pp-bval").value = bop === "mult" ? "1" : "";
      })
  );
  $("#pp-bapply").onclick = () => {
    const rs = rowsToChange(),
      v = parseFloat($("#pp-bval").value);
    if (isNaN(v) || (bop === "mult" && v < 0)) return toast(bop === "mult" ? "Enter a factor of 0 or more." : "Enter a value.");
    if (!rs.length) return;
    const m = AP.edit[rs[0].p],
      cur = (r) => (valueOf(r) === undefined ? r.v : valueOf(r)),
      nv = (r) => (bop === "mult" ? cur(r) * v : v);
    const rows = rs.filter((r) => cur(r) !== null); // "no limit" has nothing to multiply
    for (const r of rows) {
      const x = nv(r);
      if ((m.shape !== "flow" && x < 0) || (m.vmin !== null && x < m.vmin) || (m.vmax && x > m.vmax))
        return toast(`${esc(nameOf(r))} would become ${esc(show(x))}: ${esc(m.title)} must stay between ${m.vmin ?? 0} and ${m.vmax ?? "no maximum"}.`, 8000);
    }
    if (toLayer()) {
      const cells = rows.flatMap((r) => (r.uni ? r.uni : [r]).map((x) => ({ p: x.p, k: x.k, v: Number(nv(r).toPrecision(10)) })));
      layerSetMany([...cells, ...schoolbusCells(cells)]).then((ok) => ok && toast(`${rows.length} values saved in the layer "${esc(LAYER.name)}".`, 3500));
      return;
    }
    // scenario: one change per technology (and set of months) with the list of its years
    const sp = (SCHEMA.params || []).find((x) => x.name === rows[0].p) || {},
      native = bop === "mult" && (sp.ops || ["mult", "set"]).includes("mult"),
      yearNow = +$("#year").value;
    let skipped = 0;
    const groups = new Map();
    for (const r of rows) {
      const y = +yearOf(r.k[0]);
      if (mode === "snapshot" && y !== yearNow) {
        skipped++;
        continue;
      }
      const val = native ? v : Number(nv(r).toPrecision(10)),
        month = m.shape === "item_month" ? r.k[2] : "",
        key = [r.p, m.shape === "year" ? "" : r.k[1], val, month, m.shape === "flow" ? r.k[2] : ""].join("|");
      if (!groups.has(key)) groups.set(key, { r, val, month, ys: new Set() });
      groups.get(key).ys.add(y);
    }
    const made = [];
    for (const g of groups.values()) {
      const ys = [...g.ys].sort((a, b) => a - b);
      const all = mode === "pathway" && ys.length === FUTURE.length;
      const years = mode === "pathway" && !all && !g.r.uni ? ys : null;
      made.push(
        m.shape === "year"
          ? { param: g.r.p, op: "set", value: g.val, scope: "system", years, where: "" }
          : { param: g.r.p, op: native ? "mult" : "set", value: g.val, scope: "item", target: g.r.k[1], where: labelOf(g.r.k[1]), years, ...(g.month !== "" ? { months: [g.month] } : {}), ...(m.shape === "flow" ? { flow: g.r.k[2] } : {}) }
      );
    }
    if (!made.length) return toast("Nothing to change for the calculation chosen on the New run page.");
    for (const c of made) {
      if (c.scope === "system") continue;
      const chk = check(c);
      if (chk.errs.length) return toast(esc(chk.errs[0]), 9000);
      c.warn = chk.warns;
    }
    made.forEach((c) => (c.desc = c.scope === "system" ? sysDesc(c) : describe(c)));
    made.forEach((c) => PUBSD.test(c.param) && dropAuto(c.param, c.years));
    const same = (a, b) => a.param === b.param && JSON.stringify(a.years) === JSON.stringify(b.years);
    const fixes = made.flatMap(schoolbusScenario).filter((f) => !(f.auto && made.some((m) => same(m, f)))); // computed before the changes are added; what the user set is not overwritten
    made.forEach(addChange);
    fixes.forEach(addChange);
    toast(`${made.length} change${made.length > 1 ? "s" : ""} added to the scenario` + (skipped ? ` (${skipped} value${skipped > 1 ? "s" : ""} of other years skipped: a snapshot is one year)` : "") + ".", 5000);
  };
  window.paramsLayerChanged = () => {
    $("#pp-target").style.display = LAYER.name ? "" : "none";
    $$("#pp-target button").forEach((b) => b.classList.toggle("on", b.dataset.v === target));
    if (ROWS.length) {
      if (kind === "layer" && !LAYER.name) kind = "all";
      kind === "layer" ? filter() : (bulkUpdate(), paint()); // the list keeps its place while a value is saved
    }
  };
  $$("#pp-target button").forEach(
    (b) =>
      (b.onclick = () => {
        target = b.dataset.v;
        window.paramsLayerChanged();
      })
  );
  /* the reason a value cannot be changed, shown under the list while the pointer is on its row */
  $("#pp-list").onmouseover = (e) => {
    const row = e.target.closest(".pp-row.ro"),
      w = row && row.querySelector("[data-why]");
    $("#pp-why").textContent = w ? w.dataset.why : "";
  };
  $("#pp-list").onmouseleave = () => ($("#pp-why").textContent = "");
  addEventListener("resize", () => paint());
  $("#pp-list").onclick = (e) => {
    const b = e.target.closest("button[data-act]");
    if (!b) return;
    if (b.dataset.act === "edit") {
      editing = +b.dataset.i;
      const r = ROWS[editing];
      const cur = valueOf(r) === undefined ? r.v : valueOf(r);
      typed = cur === null ? "" : String(Number(cur.toPrecision(8)));
      paint();
    } else if (b.dataset.act === "unlayer") {
      const r = ROWS[+b.dataset.i];
      r.uni ? layerUnsetMany(r.uni.map((x) => [x.p, x.k])) : layerUnset(r.p, r.k);
    } else if (b.dataset.act === "add") commit(editing);
    else {
      editing = -1;
      paint();
    }
  };
  /* the catalog (names of the technologies) may arrive after the list: search texts are completed then */
  window.paramsNamesReady = () => {
    if (ROWS.length) {
      prepare();
      filter();
    }
  };
})();
