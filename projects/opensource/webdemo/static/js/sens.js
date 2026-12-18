/* Sensitivity analysis page: one parameter, several values, results shown as the steps finish.
   Uses helpers of index.html ($, $$, esc, toast, fmtDate, cssv, PARAMS) and the shared queue of the server. */
(function () {
  const U = {
    snapshot: { cost: 1e3, costU: "G$CAD", gwp: 1e3, gwpU: "Mt CO2e" },
    pathway: { cost: 1e6, costU: "T$CAD", gwp: 1e6, gwpU: "Gt CO2e" },
  };
  const COLORS = PALETTE;
  const OTHER = "#9aa4b2";
  const PRESETS = {
    mult: [
      ["-50 % to +50 %", [0.5, 0.75, 1, 1.25, 1.5]],
      ["x0.25 to x2", [0.25, 0.5, 1, 1.5, 2]],
    ],
    set: [],
  };
  const css = `
#page-sens .wrap{max-width:1180px;margin:0 auto}
.sgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin-top:12px}
.sgrid label{display:block;font-size:12.5px;font-weight:600;color:var(--ink3);margin-bottom:5px}
.sgrid input,.sgrid select{width:100%}.sgrid input[type=number]{width:100%}
.srow{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:12px}
.schart{min-height:340px}
.schart.tall{min-height:420px}
.sres{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:16px}
.sres .wide{grid-column:1/-1}@media(max-width:1000px){.sres{grid-template-columns:1fr}}
.sres h4{font-size:15px;font-weight:650;margin-bottom:2px}.sres .cs{font-size:12.5px;color:var(--ink3);margin-bottom:6px}
.sbar{height:8px;border-radius:5px;background:var(--line);overflow:hidden;margin:10px 0 6px}.sbar i{display:block;height:100%;background:var(--brand);transition:width .4s}
.skpis{display:flex;gap:26px;flex-wrap:wrap;margin-top:14px}.skpis span{display:block;font-size:12px;color:var(--ink3);font-weight:550}.skpis b{font-size:19px;font-weight:700}
table.s{border-collapse:collapse;width:100%}table.s th{text-align:left;color:var(--ink3);font-weight:600;font-size:12.5px;padding:7px 10px;border-bottom:1px solid var(--line)}
table.s td{padding:8px 10px;border-bottom:1px solid var(--line2);font-size:13.5px}table.s td.n{text-align:right;font-variant-numeric:tabular-nums}table.s th.n{text-align:right}
.stable{overflow:auto;max-height:420px}
`;
  document.head.appendChild(Object.assign(document.createElement("style"), { textContent: css }));
  /* searchable list shared with the tornado page: type to filter, arrows/mouse to choose, the list scrolls inside the page */
  document.head.appendChild(
    Object.assign(document.createElement("style"), {
      textContent: `.combo{position:relative}.clist{position:absolute;left:0;right:0;top:calc(100% + 4px);z-index:30;max-height:280px;overflow:auto;background:var(--surface);border:1px solid var(--line);border-radius:10px;box-shadow:0 10px 28px rgba(0,0,0,.16)}
.copt{padding:7px 12px;cursor:pointer;font-size:13.5px}.copt small{display:block;color:var(--ink3);font-size:11.5px}.copt.on,.copt:hover{background:var(--line2)}`,
    })
  );
  window.esqcCombo = function (box, labelText, pool, selId, onSel, placeholder) {
    const cur = pool.find((x) => x.id === selId);
    box.innerHTML = `<label>${labelText}</label><div class="combo"><input type="text" autocomplete="off" value="${esc(cur ? cur.label : "")}" placeholder="${esc(placeholder || "")}"><div class="clist" hidden></div></div>`;
    const inp = box.querySelector("input"),
      lst = box.querySelector(".clist");
    let items = [],
      act = -1;
    const mark = () => {
      [...lst.children].forEach((c, i) => c.classList.toggle("on", i === act));
      const c = lst.children[act];
      if (c) c.scrollIntoView({ block: "nearest" });
    };
    const show = () => {
      const q = inp.value.trim().toLowerCase();
      items = pool
        .filter((x) => !q || x.label.toLowerCase().includes(q) || x.id.toLowerCase().includes(q))
        .slice(0, 300);
      act = -1;
      lst.innerHTML = items.length
        ? items
            .map(
              (x, i) =>
                `<div class="copt" data-i="${i}">${esc(x.label)} <i class="mid">${esc(x.id)}</i><small>${esc(x.group || "")}${x.sub && x.sub !== x.group ? " &middot; " + esc(x.sub) : ""}</small></div>`
            )
            .join("")
        : '<div class="note" style="padding:8px 12px">No match</div>';
      lst.hidden = false;
    };
    const pick = (x) => {
      inp.value = x.label;
      lst.hidden = true;
      onSel(x.id);
    };
    inp.onfocus = show;
    inp.oninput = () => {
      const ex = pool.find((x) => x.label === inp.value);
      onSel(ex ? ex.id : "");
      show();
    };
    inp.onkeydown = (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (lst.hidden) show();
        act = Math.min(items.length - 1, act + 1);
        mark();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        act = Math.max(0, act - 1);
        mark();
      } else if (e.key === "Enter") {
        if (!lst.hidden && items.length) {
          e.preventDefault();
          pick(items[act >= 0 ? act : 0]);
        }
      } else if (e.key === "Escape") lst.hidden = true;
    };
    lst.onmousedown = (e) => {
      const o = e.target.closest(".copt");
      if (o) {
        e.preventDefault();
        pick(items[+o.dataset.i]);
      }
    };
    inp.onblur = () =>
      setTimeout(() => {
        lst.hidden = true;
      }, 120);
  };

  /* starting scenario of an analysis: the reference, or the scenario built in the Run page (shared with the tornado page) */
  window.esqcBase = {
    on: false,
    body(mode) {
      try {
        const b = runBody();
        if (b.mode !== mode) return { n: 0, mismatch: true };
        const L = [
          ...(b.carbon.budget_kt ? ["Emission budget 2020-2050: " + num(b.carbon.budget_kt, 0) + " kt CO2-eq"] : []),
          ...caps.map((c) => c.desc),
          ...changes.map((c) => c.desc),
          ...(mode === "pathway" ? Object.keys(trans).map((k) => k) : []).map((k) => "Pathway setting: " + k),
          ...demands.map((c) => c.desc),
        ];
        return { n: L.length, list: L, b };
      } catch (e) {
        return { n: 0 };
      }
    },
    html(mode) {
      const o = this.body(mode),
        id = "sbase";
      if (!o.n && !o.mismatch)
        return `<div class="srow"><span class="note">Starting point: the reference scenario. To start from a scenario instead (for example with an emission budget), build it in the Run page first.</span></div>`;
      if (o.mismatch)
        return `<div class="srow"><span class="note">Starting point: the reference scenario. The scenario of the Run page is in the other calculation mode and cannot be used here.</span></div>`;
      return `<div class="srow"><label style="display:flex;gap:8px;align-items:center;font-size:13.5px;cursor:pointer"><input type="checkbox" id="${id}" style="width:auto"${this.on ? " checked" : ""}> Start from the scenario of the Run page (${o.n} setting${o.n > 1 ? "s" : ""}) instead of the reference</label></div>
      <div class="note" id="sbasel" style="${this.on ? "" : "display:none;"}margin-top:4px">${o.list.map(esc).join("<br>")}</div>`;
    },
    wire() {
      const c = document.getElementById("sbase");
      if (c)
        c.onchange = () => {
          this.on = c.checked;
          document.getElementById("sbasel").style.display = c.checked ? "" : "none";
        };
    },
    get(mode) {
      const o = this.body(mode);
      if (!this.on || !o.n) return null;
      const { carbon, changes: ch, transition, demand } = o.b;
      return { carbon, changes: ch, transition, demand };
    },
  };

  const CATL = {
    ELECTRICITY: ["Electricity", "TWh/y"],
    HEAT_LOW_T: ["Low-temperature heat", "TWh/y"],
    HEAT_HIGH_T: ["High-temperature heat", "TWh/y"],
    MOB_PRIVATE: ["Private passenger mobility", "Gpkm/y"],
    MOB_PUBLIC: ["Public passenger mobility", "Gpkm/y"],
    MOB_FREIGHT: ["Freight mobility", "Gtkm/y"],
    INDUSTRY: ["Industry", "TWh/y"],
    H2_SYNFUELS: ["Hydrogen and synthetic fuels", "TWh/y"],
  };
  const MIX = { cat: null, share: false };
  const F = {
    mode: "snapshot",
    kind: "tech",
    param: "c_inv",
    scope: "item",
    targetId: "",
    group: "",
    values: "0.5, 0.75, 1, 1.25, 1.5",
  };
  let CATS = null,
    REFV = null,
    timer = null,
    cur = null,
    shown = "";
  const flat = () => {
    const o = [];
    for (const blk of Object.keys(PARAMS))
      for (const kd of Object.keys(PARAMS[blk]))
        for (const p of PARAMS[blk][kd]) o.push({ id: p[0], label: p[1], unit: p[2], op: p[3], kind: kd });
    return o.concat(EXTRA);
  };
  const EXTRA = [
    {
      id: "carbon_mult",
      label: "Emission cap, relative to the reference emissions",
      unit: "x the reference emissions",
      op: "mult",
      kind: "carbon",
    },
    { id: "carbon_set", label: "Emission cap, absolute", unit: "kt CO2-eq", op: "set", kind: "carbon" },
    ...SCHEMA.transition.map((t) => ({
      id: t.name,
      label: t.sens_label,
      unit: t.sens_unit,
      op: t.unit === "pct" ? "pct" : "set",
      kind: "trans",
    })),
  ];
  const KLAB = { tech: "technology", res: "resource", carbon: "emissions", trans: "pathway only" };
  const pinfo = (id) => flat().find((p) => p.id === id);
  const num = (v, d = 2) =>
    v == null || !isFinite(v) ? "" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d });
  const fmtV = (v, op) => (op === "mult" ? "x" + num(v, 3) : op === "pct" ? num(v * 100, 2) + " %" : num(v, 3));

  async function ensureCat() {
    if (!REFV)
      try {
        REFV = await (await fetch("/refvalues")).json();
      } catch (e) {
        REFV = { values: {}, use: {}, defaults: {} };
      }
    if (CATS) return;
    try {
      const c = await (await fetch("/catalog")).json();
      CATS = { tech: c.technologies, res: c.resources };
    } catch (e) {
      CATS = { tech: [], res: [] };
    }
  }

  /* ---------- page skeleton ---------- */
  function frame() {
    const P = $("#page-sens");
    if (P.dataset.ready) return;
    P.dataset.ready = "1";
    P.innerHTML = `<div class="wrap"><div class="pagehead"><h1>Sensitivity analysis</h1><p>Vary one parameter over several values and see how the cost, the emissions and the technology mix respond. Everything else stays at the reference scenario.</p></div>
  <div id="sform"></div><div id="sbody"></div><div id="slist"></div></div>`;
  }

  /* ---------- form ---------- */
  function renderForm() {
    const box = $("#sform");
    if (!box) return;
    const pm = pinfo(F.param) || flat()[0],
      pool = CATS[pm.kind] || [];
    const groups = [...new Set(pool.map((x) => x.group))].sort(byGroup);
    if (!groups.includes(F.group)) F.group = groups[0] || "";
    const opts = flat()
      .filter((p) => F.mode === "pathway" || p.kind !== "trans")
      .map(
        (p) =>
          `<option value="${p.id}"${p.id === F.param ? " selected" : ""}>${esc(p.label)} (${KLAB[p.kind]})</option>`
      )
      .join("");
    const unit =
        pm.op === "mult"
          ? pm.kind === "carbon"
            ? "multiplier of the reference emissions (1 = reference)"
            : "multiplier of the reference value (1 = reference)"
          : pm.unit,
      sel = pm.kind === "tech" || pm.kind === "res";
    box.innerHTML = `<section class="card"><div class="srow" style="margin-top:0"><div class="seg" id="smode"><button data-v="snapshot" class="${F.mode === "snapshot" ? "on" : ""}">Snapshot</button><button data-v="pathway" class="${F.mode === "pathway" ? "on" : ""}">Pathway 2020-2050</button></div>
   <span class="note" id="sest"></span></div>
   <div class="sgrid">
    <div><label for="sparam">Parameter to vary</label><select id="sparam">${opts}</select></div>
    <div${sel ? "" : ' style="display:none"'}><label>Applies to</label><div class="seg" id="sscope"><button data-v="item" class="${F.scope === "item" ? "on" : ""}">One ${pm.kind === "tech" ? "technology" : "resource"}</button><button data-v="group" class="${F.scope === "group" ? "on" : ""}">A whole group</button></div></div>
    <div id="starget"${sel ? "" : ' style="display:none"'}></div>${pm.kind === "carbon" && F.mode === "pathway" ? `<div><label for="scy">Cap applies to</label><select id="scy"><option value="last"${F.cy === "all" ? "" : " selected"}>2050 only</option><option value="all"${F.cy === "all" ? " selected" : ""}>Every year 2030-2050</option></select></div>` : ""}
    <div id="sref" class="note" style="grid-column:1/-1"></div>
    <div id="syear"${F.mode === "pathway" ? ' style="display:none"' : ""}><label for="syearsel">Year</label><select id="syearsel">${[2020, 2025, 2030, 2035, 2040, 2045, 2050].map((y) => `<option${y === 2030 ? " selected" : ""}>${y}</option>`).join("")}</select></div>
    <div id="slimit"${F.mode === "pathway" ? "" : ' style="display:none"'}><label for="slim">Solver time limit per value (min)</label><input id="slim" type="number" min="3" max="60" value="5"></div>
   </div>
   <div class="sgrid"><div style="grid-column:1/-1"><label for="svals">Values (between 2 and 9, separated by commas): ${esc(unit)}</label>
     <input id="svals" type="text" value="${esc(F.values)}" placeholder="${pm.op === "mult" ? "0.5, 0.75, 1, 1.25, 1.5" : pm.op === "pct" ? "e.g. 5, 10, 20, 40" : "e.g. 0, 5, 10, 20"}"></div></div>
   ${esqcBase.html(F.mode)}
   <div class="srow">${(PRESETS[pm.op] || []).map((p, i) => `<button class="ghost sm" data-p="${i}">${p[0]}</button>`).join("")}<span class="sp" style="flex:1"></span>
     <input id="sname" type="text" placeholder="Name (optional)" maxlength="60" style="max-width:240px"><button class="primary" id="srun">Run the analysis</button></div>
   <div class="note" id="serr" style="color:var(--bad);margin-top:8px"></div></section>`;
    fillTarget();
    estimate();
    updateRef();
    $$("#smode button").forEach(
      (b) =>
        (b.onclick = () => {
          F.mode = b.dataset.v;
          if (F.mode === "snapshot" && pinfo(F.param).kind === "trans") {
            F.param = "c_inv";
            F.kind = "tech";
            F.values = "0.5, 0.75, 1, 1.25, 1.5";
          }
          renderForm();
        })
    );
    if ($("#scy"))
      $("#scy").onchange = (e) => {
        F.cy = e.target.value;
      };
    $$("#sscope button").forEach(
      (b) =>
        (b.onclick = () => {
          F.scope = b.dataset.v;
          renderForm();
        })
    );
    $("#sparam").onchange = (e) => {
      const p = pinfo(e.target.value);
      F.param = p.id;
      F.kind = p.kind;
      F.targetId = "";
      F.values =
        p.kind === "carbon" && p.op === "mult"
          ? "1, 0.8, 0.6, 0.4, 0.2"
          : p.op === "mult"
            ? "0.5, 0.75, 1, 1.25, 1.5"
            : "";
      renderForm();
    };
    $("#svals").oninput = (e) => {
      F.values = e.target.value;
      estimate();
      updateRef();
    };
    $("#syearsel").onchange = updateRef;
    $("#slim").oninput = estimate;
    $$("[data-p]").forEach(
      (b) =>
        (b.onclick = () => {
          F.values = PRESETS[pm.op][+b.dataset.p][1].join(", ");
          $("#svals").value = F.values;
          estimate();
          updateRef();
        })
    );
    esqcBase.wire();
    $("#srun").onclick = launch;
  }
  function fillTarget() {
    const pm = pinfo(F.param),
      pool = CATS[pm.kind] || [],
      box = $("#starget");
    if (pm.kind === "carbon" || pm.kind === "trans") return;
    if (F.scope === "group") {
      const groups = [...new Set(pool.map((x) => x.group))].sort(byGroup);
      box.innerHTML = `<label for="sgroup">Group</label><select id="sgroup">${groups.map((g) => `<option${g === F.group ? " selected" : ""}>${esc(g)}</option>`).join("")}</select>`;
      $("#sgroup").onchange = (e) => {
        F.group = e.target.value;
        updateRef();
      };
    } else
      window.esqcCombo(
        box,
        pm.kind === "tech" ? "Technology (type to search)" : "Resource (type to search)",
        pool,
        F.targetId,
        (id) => {
          F.targetId = id;
          updateRef();
        },
        "e.g. Onshore wind"
      );
  }
  const fmt = (v) =>
    Math.abs(v) >= 100
      ? Math.round(v).toLocaleString("en-US")
      : Number(v.toPrecision(3)).toLocaleString("en-US", { maximumFractionDigits: 6 });
  /* reference (default) value of the chosen parameter, so that the values entered can be put in perspective */
  function refOf(param, id, y) {
    if (!REFV) return undefined;
    if (param.startsWith("use_")) {
      const u = F.mode === "snapshot" ? REFV.use[y] : (REFV.use.pathway || {})[y];
      return u ? u[id] || 0 : undefined;
    }
    const lv = typeof layerRef === "function" ? layerRef(param, id, y) : undefined; // the active reference layer
    if (lv !== undefined) return lv;
    const d = refTable(REFV, F.mode)[y];
    if (!d) return undefined;
    const t = d[param];
    return t && id in t ? t[id] : (REFV.defaults || {})[param];
  }
  function updateRef() {
    const el = $("#sref");
    if (!el || !REFV) return;
    const pm = pinfo(F.param),
      pool = CATS[pm.kind] || [],
      unit = pm.unit;
    if (pm.kind === "carbon") {
      el.innerHTML =
        pm.op === "mult"
          ? "1 = the emissions of the reference scenario. 0.2 means a cap at 20 % of them. A cap that is too tight makes the model infeasible: that value is then reported as failed."
          : "The cap is applied as entered, in kt CO2-eq" + (F.mode === "pathway" ? " per year" : "") + ".";
      return;
    }
    if (pm.kind === "trans") {
      const r = (REFV.transition || {})[pm.id];
      el.innerHTML =
        r == null ? "" : `Reference value: <b>${pm.op === "pct" ? num(r * 100, 2) + " %" : fmt(r) + " M$CAD"}</b>`;
      return;
    }
    const yrs = F.mode === "snapshot" ? [+($("#syearsel") || { value: 2030 }).value] : [2030, 2035, 2040, 2045, 2050];
    const f = (v) => (v === null ? "no limit" : fmt(v) + " " + unit);
    let html = "",
      single = null;
    if (F.scope === "item") {
      if (!F.targetId) {
        el.innerHTML = "Choose an item to see its reference value.";
        return;
      }
      const L = yrs.map((y) => [y, refOf(F.param, F.targetId, y)]);
      if (L.some((x) => x[1] === undefined)) {
        el.innerHTML = "Reference value not available yet: it is recorded once a reference run has been computed.";
        return;
      }
      const same = L.every((x) => x[1] === L[0][1]);
      single = same ? L[0][1] : null;
      html = same
        ? `Reference value: <b>${f(L[0][1])}</b>`
        : `Reference value by year: ${L.map((x) => `${x[0]}: <b>${f(x[1])}</b>`).join(" &middot; ")}`;
    } else {
      const ids = pool.filter((x) => x.group === F.group).map((x) => x.id),
        vs = ids.flatMap((i) => yrs.map((y) => refOf(F.param, i, y))).filter((v) => v != null && v !== undefined);
      if (!vs.length) {
        el.innerHTML = "";
        return;
      }
      html = `Reference values in this group (${ids.length} items): from <b>${f(Math.min(...vs))}</b> to <b>${f(Math.max(...vs))}</b>. Each item is changed from its own value.`;
    }
    const v = parseValues().filter(isFinite);
    if (pm.op === "mult" && single !== null && single !== undefined && single !== 0 && v.length)
      html += ` &middot; the values give: ${v.map((x) => `x${num(x, 3)} = ${fmt(single * x)}`).join(", ")} ${unit}`;
    el.innerHTML = html;
  }
  function parseValues() {
    return (F.values || "")
      .split(/[,;\s]+/)
      .filter(Boolean)
      .map(Number);
  }
  function estimate() {
    const v = parseValues().filter(isFinite).length,
      el = $("#sest");
    if (!el) return;
    const lim = +($("#slim") || {}).value || 5,
      per = F.mode === "snapshot" ? 0.4 : lim + 2;
    el.textContent =
      v >= 2
        ? `${v} values: about ${Math.round(v * per)} min in total (${F.mode === "snapshot" ? "about 25 s" : "about " + per + " min"} per value). The reference run is computed first if it is not stored yet.`
        : "Enter at least two values.";
  }
  async function launch() {
    const err = $("#serr");
    err.textContent = "";
    const pm = pinfo(F.param),
      vals = parseValues();
    if (vals.length < 2 || vals.length > 9 || vals.some((v) => !isFinite(v) || v < 0)) {
      err.textContent = "Enter between 2 and 9 values, all zero or positive.";
      return;
    }
    let change = { param: F.param, op: pm.op, scope: F.scope };
    if (pm.kind === "carbon") change = { kind: "carbon", op: pm.op, years: F.cy === "all" ? "all" : "last" };
    else if (pm.kind === "trans") change = { kind: "transition", param: pm.id };
    else if (F.scope === "item") {
      if (!F.targetId) {
        err.textContent = "Choose a " + (pm.kind === "tech" ? "technology" : "resource") + " from the list.";
        return;
      }
      change.target = F.targetId;
    } else {
      change.group = F.group;
      change.sub = null;
      change.scope = "group";
    }
    const body = {
      mode: F.mode,
      year: F.mode === "snapshot" ? +$("#syearsel").value : 2030,
      change,
      values: pm.op === "pct" ? vals.map((v) => v / 100) : vals,
      limit_min: +$("#slim").value || 5,
      name: $("#sname").value,
      scenario: esqcBase.get(F.mode),
      layer: LAYER.name || null,
    };
    $("#srun").disabled = true;
    try {
      const r = await fetch("/sweep", { method: "POST", body: JSON.stringify(body) }),
        j = await r.json();
      if (!r.ok) {
        err.textContent = j.error || "The server refused this analysis.";
        return;
      }
      location.hash = "#/sens/" + j.id;
    } catch (e) {
      err.textContent = "The server cannot be reached.";
    } finally {
      const b = $("#srun");
      if (b) b.disabled = false;
    }
  }

  /* ---------- list of analyses ---------- */
  let listTimer = null;
  async function renderList() {
    const box = $("#slist");
    if (!box) return;
    let L = [];
    try {
      L = await (await fetch("/sweeps")).json();
    } catch (e) {}
    clearTimeout(listTimer); // the list refreshes itself while an analysis is running
    if (L.some((j) => ["queued", "running"].includes(j.status)))
      listTimer = setTimeout(() => {
        if ((location.hash || "") === "#/sens") renderList();
      }, 4000);
    if (!L.length) {
      box.innerHTML = "";
      return;
    }
    const st = (j) =>
      j.status === "done"
        ? '<span class="pill ok">done</span>'
        : j.status === "error"
          ? '<span class="pill bad">failed</span>'
          : j.status === "cancelled"
            ? '<span class="pill warn">stopped</span>'
            : j.status === "paused"
              ? '<span class="pill warn">paused</span>'
              : `<span class="pill">${j.status}</span>`;
    box.innerHTML = `<section class="card" style="margin-top:16px"><h3 style="font-size:15.5px;margin-bottom:8px">Previous analyses</h3><table class="h"><thead><tr><th>Analysis</th><th>Mode</th><th>Values</th><th>Status</th><th>Date</th><th></th></tr></thead><tbody>${L.map((j) => `<tr class="click" data-id="${j.id}"><td><b>${esc(j.name || j.params.what)}</b>${j.name ? `<div class="note">${esc(j.params.what)}</div>` : ""}</td><td>${j.mode === "pathway" ? "Pathway" : "Snapshot " + j.year}</td><td>${j.n_done} / ${j.params.steps.length}${["queued", "running"].includes(j.status) ? `<div class="note">${esc(j.message || "")}</div>` : ""}</td><td>${st(j)}</td><td>${fmtDate(j.created)}</td><td>${["done", "error", "cancelled"].includes(j.status) ? `<button class="link del" data-d="${j.id}">Delete</button>` : ""}</td></tr>`).join("")}</tbody></table></section>`;
    $$("#slist tr.click").forEach(
      (r) =>
        (r.onclick = (e) => {
          if (e.target.closest(".del")) return;
          location.hash = "#/sens/" + r.dataset.id;
        })
    );
    $$("#slist .del").forEach(
      (b) =>
        (b.onclick = async (e) => {
          e.stopPropagation();
          if (!(await askConfirm("Delete this analysis? This cannot be undone.", "Delete", true))) return;
          await fetch("/delete/" + b.dataset.d, { method: "POST" });
          renderList();
        })
    );
  }

  /* ---------- results ---------- */
  const steps = (j) => (j.result && j.result.steps) || j.steps_done || [];
  const ok = (s) => s.status !== "failed" && s.cost != null;
  function theme(extra) {
    const ink = cssv("--ink2"),
      line = cssv("--line");
    return Object.assign(
      {
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: { color: ink, size: 12.5 },
        margin: { l: 62, r: 16, t: 10, b: 48 },
        legend: { orientation: "h", y: -0.25 },
        xaxis: { gridcolor: line, zerolinecolor: line, linecolor: line },
        yaxis: { gridcolor: line, zerolinecolor: line, linecolor: line },
      },
      extra || {}
    );
  }
  const yr = (ys, ref) => {
    const a = ys.concat(ref == null ? [] : [ref]),
      lo = Math.min(...a),
      hi = Math.max(...a),
      m = (lo + hi) / 2,
      w = Math.max(hi - lo, Math.abs(m) * 0.005);
    return [m - w * 0.6, m + w * 0.6];
  };
  const plot = (id, data, layout) => {
    const el = document.getElementById(id);
    if (el && window.Plotly) Plotly.react(el, data, theme(layout), { responsive: true, displaylogo: false });
  };

  async function showJob(id) {
    const body = $("#sbody");
    cur = id;
    shown = "";
    let j;
    try {
      j = await (await fetch("/job/" + id)).json();
    } catch (e) {
      body.innerHTML = '<div class="card" style="margin-top:16px">The server cannot be reached.</div>';
      return;
    }
    if (j.status === "unknown") {
      body.innerHTML =
        '<div class="card" style="margin-top:16px">This analysis no longer exists (the server was restarted). Launch it again.</div>';
      return;
    }
    j.id = id;
    draw(j);
    clearInterval(timer);
    if (["queued", "running"].includes(j.status))
      timer = setInterval(async () => {
        if (cur !== id || !location.hash.startsWith("#/sens/")) {
          clearInterval(timer);
          return;
        }
        try {
          const s = await (await fetch("/job/" + id)).json();
          s.id = id;
          draw(s);
          if (!["queued", "running"].includes(s.status)) {
            clearInterval(timer);
            renderList();
          }
        } catch (e) {}
      }, 3000);
  }

  function draw(j) {
    const body = $("#sbody"),
      S = steps(j),
      p = j.params,
      n = p.steps.length,
      done = S.length,
      run = ["queued", "running"].includes(j.status);
    const pz = j.status === "paused";
    const key = [j.status, done, j.message, j.pause_requested, isDarkKey()].join("|");
    if (key === shown) return;
    shown = key;
    const pathway = j.mode === "pathway",
      u = U[j.mode],
      op = p.op;
    let head = `<section class="card" style="margin-top:16px"><div class="srow" style="margin-top:0"><div><h3 style="font-size:17px">${esc(j.name || p.what)}</h3><div class="note">${esc(p.what)} · ${pathway ? "Pathway 2020-2050" : "Snapshot " + j.year} · ${n} values (${p.steps.map((s) => fmtV(s.value, op)).join(", ")})</div></div><span class="sp" style="flex:1"></span>
    ${run && j.status === "running" ? `<button class="ghost" id="spause"${j.pause_requested ? " disabled" : ""}>${j.pause_requested ? "Pausing..." : "Pause"}</button>` : ""}${pz ? '<button class="primary" id="sresume">Resume</button>' : ""}${run || pz ? '<button class="ghost" id="sstop">Stop</button>' : ""}${j.status === "done" ? `<a class="ghost" href="/export/${j.id}.xlsx" download>Export to Excel</a>` : ""}<button class="ghost" id="snew">New analysis</button></div>`;
    if (pz)
      head += `<div class="sbar"><i style="width:${Math.round((100 * done) / n)}%"></i></div><div class="banner">Paused with ${done} of ${n} values finished. Resume continues where it stopped, even after the server has been restarted (the finished values are saved).</div>`;
    if (run)
      head += `<div class="sbar"><i style="width:${Math.round((100 * done) / n)}%"></i></div><div class="note">${esc(j.message || "")} ${done ? `· ${done} of ${n} values done, results below update as they arrive.` : ""}</div>`;
    if (j.status === "error") head += `<div class="banner">${esc(j.error || "The analysis failed.")}</div>`;
    if (j.status === "cancelled")
      head += `<div class="banner">Stopped by the user: the values finished before the stop are shown below.</div>`;
    const good = S.filter(ok);
    if (good.length >= 2) {
      const a = good[0],
        b = good[good.length - 1],
        d = (x, y) => 100 * (y / x - 1);
      head += `<div class="skpis"><div><span>Cost, ${fmtV(a.value, op)} to ${fmtV(b.value, op)}</span><b>${d(a.cost, b.cost) >= 0 ? "+" : ""}${d(a.cost, b.cost).toFixed(2)} %</b></div>
      <div><span>Emissions, same range</span><b>${a.gwp ? `${d(a.gwp, b.gwp) >= 0 ? "+" : ""}${d(a.gwp, b.gwp).toFixed(2)} %` : "n/a"}</b></div>
      <div><span>Values calculated</span><b>${good.length} of ${n}</b></div></div>`;
    }
    if (p.scenario)
      head += `<div class="note" style="margin-top:8px"><b>Starting scenario:</b> ${p.scenario.descs.map(esc).join(" &middot; ")}. The dashed reference lines show this scenario.</div>`;
    head += "</section>";
    if (!S.length) {
      body.innerHTML = head;
      wire(j);
      return;
    }
    body.innerHTML =
      head +
      `<div class="sres">
   <section class="card"><h4>Total cost</h4><div class="cs">${pathway ? "Cumulated transition cost" : "Annual system cost"}, ${u.costU}. Dashed line: reference scenario.</div><div id="c_cost" class="schart"></div></section>
   <section class="card"><h4>Emissions</h4><div class="cs">${pathway ? "Cumulated emissions" : "Emissions"}, ${u.gwpU}. Dashed line: reference scenario.</div><div id="c_gwp" class="schart"></div></section>
   <section class="card wide"><div class="srow" style="margin-top:0"><div><h4>Production mix by category</h4><div class="cs" id="mixcs"></div></div><span class="sp" style="flex:1"></span><div class="seg" id="mixmode"><button data-v="abs">Quantity</button><button data-v="share">Share</button></div></div><div class="seg" id="mixcat" style="flex-wrap:wrap;margin-bottom:8px"></div>${pathway ? '<div class="seg" id="mixyr" style="flex-wrap:wrap;margin-bottom:8px"></div>' : ""}<div id="c_mix" class="schart tall"></div></section>
   ${
     pathway
       ? `<section class="card"><h4>Cost by year</h4><div class="cs">${u.costU === "T$CAD" ? "M$CAD per year" : ""} for each value of the parameter.</div><div id="c_costy" class="schart"></div></section>
   <section class="card"><h4>Emissions by year</h4><div class="cs">kt CO2-eq per year for each value.</div><div id="c_gwpy" class="schart"></div></section>
   <section class="card wide"><h4>Cumulated emissions by year</h4><div class="cs">Emissions added up from 2020 to each year (same trapezoid rule as the model), ${u.gwpU}, for each value. The last point is the total of the emissions chart above.</div><div id="c_gwpc" class="schart"></div></section>`
       : ""
   }
   <section class="card wide"><h4>Tipping points and shares that move most</h4><div class="cs">Share of each technology in the production of its category, from the smallest to the largest value. A technology counts as present above 0.01 in the unit of its category. Changes are located between two consecutive values.</div><div class="stable" id="s_tip"></div></section>
   <section class="card wide"><div class="srow" style="margin-top:0"><div><h4>Results table</h4></div><span class="sp" style="flex:1"></span><button class="ghost sm" id="scsv" title="Semicolon-separated, decimal comma: opens in columns in Excel with French or Swiss settings">Export CSV for Excel</button><button class="ghost sm" id="scsv2" title="Comma-separated, decimal point (English settings, Python, R)">CSV, standard</button></div><div class="stable" id="s_tab" style="max-height:340px"></div></section></div>`;
    wire(j);
    const x = good.map((s) => (op === "pct" ? s.value * 100 : s.value)),
      xt = {
        title: {
          text:
            (pinfo(p.param) || {}).label + " (" + (op === "mult" ? "multiplier" : (pinfo(p.param) || {}).unit) + ")",
        },
        type: "linear",
      };
    const ref = (base, sc) =>
      base == null
        ? []
        : [
            {
              type: "line",
              xref: "paper",
              x0: 0,
              x1: 1,
              y0: base / sc,
              y1: base / sc,
              line: { color: cssv("--ink3"), dash: "dash", width: 1.5 },
            },
          ];
    const base = (j.result && j.result.base) || {};
    plot(
      "c_cost",
      [
        {
          x,
          y: good.map((s) => s.cost / u.cost),
          mode: "lines+markers",
          line: { color: COLORS[0], width: 2.5 },
          marker: { size: 8 },
          hovertemplate: "%{x}: %{y:.3f}<extra></extra>",
        },
      ],
      {
        xaxis: xt,
        yaxis: {
          title: { text: u.costU, standoff: 12 },
          automargin: true,
          range: yr(
            good.map((s) => s.cost / u.cost),
            base.cost == null ? null : base.cost / u.cost
          ),
          gridcolor: cssv("--line"),
        },
        shapes: ref(base.cost, u.cost),
      }
    );
    plot(
      "c_gwp",
      [
        {
          x,
          y: good.map((s) => s.gwp / u.gwp),
          mode: "lines+markers",
          line: { color: COLORS[1], width: 2.5 },
          marker: { size: 8 },
          hovertemplate: "%{x}: %{y:.3f}<extra></extra>",
        },
      ],
      {
        xaxis: xt,
        yaxis: {
          title: { text: u.gwpU, standoff: 12 },
          automargin: true,
          range: yr(
            good.map((s) => s.gwp / u.gwp),
            base.gwp == null ? null : base.gwp / u.gwp
          ),
          gridcolor: cssv("--line"),
        },
        shapes: ref(base.gwp, u.gwp),
      }
    );
    /* production mix by end-use category */
    const mxAll = {};
    good.forEach((s) =>
      Object.entries(s.cap || {}).forEach(([k, v]) => {
        mxAll[k] = Math.max(mxAll[k] || 0, v);
      })
    );
    const lab = (t) => (CATS.tech.find((c) => c.id === t) || {}).label || t.replace(/_/g, " ");
    const YRS = [2030, 2035, 2040, 2045, 2050],
      PR = (s) => (pathway && s.prod_y ? s.prod_y[MIX.year] || {} : s.prod || {}),
      allP = (s) => (pathway && s.prod_y ? Object.values(s.prod_y) : [s.prod || {}]);
    if (!YRS.includes(MIX.year)) MIX.year = 2050;
    const cats = Object.keys(CATL).filter((c) => good.some((s) => allP(s).some((q) => q && q[c])));
    if (!cats.includes(MIX.cat)) MIX.cat = cats[0];
    const drawMix = () => {
      syncYr();
      const c = MIX.cat;
      if (!c) {
        $("#c_mix").innerHTML = '<div class="note">No production data for this analysis.</div>';
        return;
      }
      $$("#mixcat button").forEach((b) => b.classList.toggle("on", b.dataset.c === c));
      $$("#mixmode button").forEach((b) => b.classList.toggle("on", b.dataset.v === (MIX.share ? "share" : "abs")));
      const unit = CATL[c][1],
        tot = {};
      let ymax = 0;
      good.forEach((s) =>
        allP(s).forEach((q) => {
          const m = (q || {})[c] || {};
          ymax = Math.max(
            ymax,
            Object.values(m).reduce((x, v) => x + v, 0)
          );
          Object.entries(m).forEach(([t, v]) => {
            tot[t] = Math.max(tot[t] || 0, v);
          });
        })
      );
      const order = Object.keys(tot).sort((a, b) => tot[b] - tot[a]),
        top = order.slice(0, 9),
        rest = order.slice(9),
        xs = good.map((s) => fmtV(s.value, op));
      $("#mixcs").textContent =
        CATL[c][0] +
        ", " +
        unit +
        (pathway ? " in " + MIX.year : "") +
        (MIX.share ? " (share of the category)" : "") +
        ". Same scale for all values" +
        (pathway ? " and years" : "") +
        " of this category. The largest technologies are shown, the others are grouped.";
      const tr = top.map((t, i) => ({
        type: "bar",
        name: lab(t),
        x: xs,
        y: good.map((s) => (PR(s)[c] || {})[t] || 0),
        marker: { color: COLORS[i % COLORS.length] },
        hovertemplate: "%{y:.3f} " + (MIX.share ? "" : unit) + "<extra>" + esc(lab(t)) + "</extra>",
      }));
      if (rest.length)
        tr.push({
          type: "bar",
          name: "Other",
          x: xs,
          y: good.map((s) => rest.reduce((a, t) => a + ((PR(s)[c] || {})[t] || 0), 0)),
          marker: { color: OTHER },
        });
      plot("c_mix", tr, {
        barmode: "stack",
        barnorm: MIX.share ? "percent" : "",
        xaxis: { title: { text: xt.title.text }, type: "category" },
        yaxis: {
          title: { text: MIX.share ? "% of the category" : unit },
          gridcolor: cssv("--line"),
          range: MIX.share ? [0, 100] : [0, ymax * 1.05 || 1],
          fixedrange: false,
        },
        legend: { orientation: "h", y: -0.3 },
      });
    };
    $("#mixcat").innerHTML = cats.map((c) => `<button data-c="${c}">${CATL[c][0]}</button>`).join("");
    $$("#mixcat button").forEach(
      (b) =>
        (b.onclick = () => {
          MIX.cat = b.dataset.c;
          drawMix();
        })
    );
    $$("#mixmode button").forEach(
      (b) =>
        (b.onclick = () => {
          MIX.share = b.dataset.v === "share";
          drawMix();
        })
    );
    if (pathway) {
      $("#mixyr").innerHTML = YRS.map((y) => `<button data-y="${y}">${y}</button>`).join("");
      $$("#mixyr button").forEach(
        (b) =>
          (b.onclick = () => {
            MIX.year = +b.dataset.y;
            drawMix();
            drawTip();
          })
      );
    }
    const syncYr = () => {
      if (pathway) $$("#mixyr button").forEach((b) => b.classList.toggle("on", +b.dataset.y === MIX.year));
    };
    drawMix();
    if (pathway) {
      const yrs = [2020, 2025, 2030, 2035, 2040, 2045, 2050],
        ramp = (i) => COLORS[i % COLORS.length];
      const line = (k) =>
        good.map((s, i) => ({
          x: yrs.filter((y) => (s[k] || {})[y] != null),
          y: yrs.filter((y) => (s[k] || {})[y] != null).map((y) => s[k][y]),
          mode: "lines+markers",
          name: fmtV(s.value, op),
          line: { color: ramp(i), width: 2 },
        }));
      plot("c_costy", line("cost_y"), {
        xaxis: { title: { text: "Year" } },
        yaxis: { title: { text: "M$CAD / year" }, gridcolor: cssv("--line") },
      });
      plot("c_gwpy", line("gwp_y"), {
        xaxis: { title: { text: "Year" } },
        yaxis: { title: { text: "kt CO2-eq / year" }, gridcolor: cssv("--line") },
      });
      const cum = good.map((s, i) => {
        const ys = yrs.filter((y) => (s.gwp_y || {})[y] != null);
        let t = 0;
        const c = ys.map((y, k) => {
          if (k) t += ((s.gwp_y[ys[k - 1]] + s.gwp_y[y]) / 2) * (y - ys[k - 1]);
          return t / u.gwp;
        });
        return {
          x: ys,
          y: c,
          mode: "lines+markers",
          name: fmtV(s.value, op),
          line: { color: ramp(i), width: 2 },
          hovertemplate: "%{x}: %{y:.3f}<extra>" + fmtV(s.value, op) + "</extra>",
        };
      });
      plot("c_gwpc", cum, {
        xaxis: { title: { text: "Year" } },
        yaxis: { title: { text: u.gwpU }, gridcolor: cssv("--line") },
      });
    }
    /* tipping points: shares inside each category */
    const drawTip = () => {
      const th = 0.01,
        rows = [];
      cats.forEach((c) => {
        const ts = new Set();
        good.forEach((s) => Object.keys(PR(s)[c] || {}).forEach((t) => ts.add(t)));
        const totals = good.map((s) => Object.values(PR(s)[c] || {}).reduce((a, v) => a + v, 0));
        ts.forEach((t) => {
          const vs = good.map((s) => (PR(s)[c] || {})[t] || 0),
            pres = vs.map((v) => v > th),
            sh = vs.map((v, i) => (totals[i] > 0 ? (100 * v) / totals[i] : 0)),
            ch = [];
          for (let i = 1; i < good.length; i++)
            if (pres[i] !== pres[i - 1])
              ch.push(
                `${pres[i] ? "enters" : "leaves"} between ${fmtV(good[i - 1].value, op)} and ${fmtV(good[i].value, op)}`
              );
          if (Math.max(...vs) > th)
            rows.push({ c, t, first: sh[0], last: sh[sh.length - 1], range: Math.max(...sh) - Math.min(...sh), ch });
        });
      });
      rows.sort((a, b) => (b.ch.length > 0) - (a.ch.length > 0) || b.range - a.range);
      $("#s_tip").innerHTML =
        good.length < 2
          ? '<div class="note">At least two values are needed.</div>'
          : !rows.length
            ? '<div class="note">No production data.</div>'
            : `<table class="s"><thead><tr><th>Category</th><th>Technology</th><th class="n">Share, ${fmtV(good[0].value, op)}</th><th class="n">Share, ${fmtV(good[good.length - 1].value, op)}</th><th>Tipping point</th></tr></thead><tbody>${rows
                .slice(0, 30)
                .map(
                  (r) =>
                    `<tr><td>${esc(CATL[r.c][0])}</td><td>${esc(lab(r.t))}</td><td class="n">${num(r.first, 1)} %</td><td class="n">${num(r.last, 1)} %</td><td>${r.ch.length ? esc(r.ch.join("; ")) : '<span class="note">present for every value</span>'}</td></tr>`
                )
                .join("")}</tbody></table>`;
    };
    drawTip();
    /* table */
    $("#s_tab").innerHTML =
      `<table class="s"><thead><tr><th>Value</th><th>Status</th><th class="n">Cost (${u.costU})</th><th class="n">Emissions (${u.gwpU})</th><th class="n">Time (s)</th></tr></thead><tbody>${S.map((s) => `<tr><td>${fmtV(s.value, op)}</td><td>${s.status === "failed" ? `<span class="pill bad" title="${esc(s.error || "")}">failed</span> <span class="note">${esc((s.error || "").slice(0, 90))}</span>` : s.limit_hit ? '<span class="pill warn">time limit</span>' : '<span class="pill ok">optimal</span>'}</td><td class="n">${ok(s) ? num(s.cost / u.cost, 4) : ""}</td><td class="n">${ok(s) ? num(s.gwp / u.gwp, 4) : ""}</td><td class="n">${s.seconds != null ? num(s.seconds, 0) : ""}</td></tr>`).join("")}</tbody></table>`;
    /* CSV: "Excel" = semicolon + decimal comma (French / Swiss settings), "standard" = comma + decimal point. Always UTF-8 with BOM. */
    const csv = (fr) => {
      const techs = Object.keys(mxAll).sort(),
        pk = [
          ...new Set(
            good.flatMap((s) =>
              pathway && s.prod_y
                ? Object.entries(s.prod_y).flatMap(([y, m]) =>
                    Object.entries(m).flatMap(([c, o]) => Object.keys(o).map((t) => y + "|" + c + "|" + t))
                  )
                : Object.entries(s.prod || {}).flatMap(([c, o]) => Object.keys(o).map((t) => "|" + c + "|" + t))
            )
          ),
        ].sort(),
        hdr = [
          "value",
          "status",
          "cost_M$CAD",
          "emissions_ktCO2e",
          ...techs.map((t) => "GW_" + t),
          ...pk.map((k) => {
            const [y, c, t] = k.split("|");
            return "prod_" + CATL[c][1].replace("/", "_per_") + "_" + (y ? y + "_" : "") + c + "_" + t;
          }),
        ],
        sep = fr ? ";" : ",";
      const nf = (v) => {
          if (v === "" || v == null) return "";
          const t = typeof v === "number" ? String(Number(v.toPrecision(10))) : String(v);
          return typeof v === "number" && fr ? t.replace(".", ",") : t;
        },
        q = (v) => {
          const t = nf(v);
          return t.includes(sep) || /["\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
        },
        L = [hdr.join(sep)].concat(
          S.map((s) =>
            [
              s.value,
              s.status,
              ok(s) ? s.cost : "",
              ok(s) ? s.gwp : "",
              ...techs.map((t) => (ok(s) ? (s.cap || {})[t] || 0 : "")),
              ...pk.map((k) => {
                const [y, c, t] = k.split("|"),
                  m = y ? (s.prod_y || {})[y] : s.prod;
                return ok(s) ? ((m || {})[c] || {})[t] || 0 : "";
              }),
            ]
              .map(q)
              .join(sep)
          )
        );
      const a = Object.assign(document.createElement("a"), {
        href: URL.createObjectURL(new Blob(["\ufeff" + L.join("\r\n")], { type: "text/csv;charset=utf-8" })),
        download: "sensitivity_" + (j.name || p.param).replace(/[^A-Za-z0-9_-]+/g, "_") + (fr ? "_excel" : "") + ".csv",
      });
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    };
    $("#scsv").onclick = () => csv(true);
    $("#scsv2").onclick = () => csv(false);
  }
  const isDarkKey = () =>
    document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  function wire(j) {
    const pa = $("#spause");
    if (pa)
      pa.onclick = async () => {
        pa.disabled = true;
        pa.textContent = "Pausing...";
        await fetch("/pause/" + j.id, { method: "POST" });
      };
    const re = $("#sresume");
    if (re)
      re.onclick = async () => {
        re.disabled = true;
        await fetch("/resume/" + j.id, { method: "POST" });
        shown = "";
        showJob(j.id);
      };
    const s = $("#sstop");
    if (s)
      s.onclick = async () => {
        if (!(await askConfirm("Stop this analysis? The Julia worker is restarted, so the next run reloads the model.", "Stop it", true))) return;
        await fetch("/cancel/" + j.id, { method: "POST" });
        shown = "";
        showJob(j.id);
      };
    const n = $("#snew");
    if (n)
      n.onclick = () => {
        location.hash = "#/sens";
      };
  }

  /* ---------- entry point, called by route() of index.html ---------- */
  window.sensRoute = async function (id) {
    frame();
    await ensureCat();
    clearInterval(timer);
    clearTimeout(listTimer);
    if (id) {
      $("#sform").innerHTML = "";
      $("#slist").innerHTML = "";
      showJob(id);
    } else {
      cur = null;
      shown = "";
      $("#sbody").innerHTML = "";
      renderForm();
      renderList();
    }
  };
})();
