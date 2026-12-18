/* ---------- results ---------- */
function solverLine(m) {
  const s = m.solver_s != null ? `${Math.round(m.solver_s)} s in the solver` : `${m.seconds.toFixed(0)} s`;
  return m.gap != null ? `${s} · gap ${(m.gap * 100).toFixed(2)} %` : s;
}
function solverTip(m) {
  return m.limit_hit
    ? "The solver was stopped by the time limit. The gap is the distance between the solution found and the best possible cost."
    : "The solver proved that the solution is optimal within its tolerance (gap of 0.05 % for a pathway, 0.01 % for a snapshot).";
}
let tab = null;
const CH = {};
const cmpName = (o) => {
  const l = o.name || label(o);
  return l === "Reference parameters" ? "Reference" : l.length > 34 ? l.slice(0, 33) + "…" : l;
};
async function renderResults(id, cmpId) {
  const P = $("#page-results");
  P.classList.remove("dashonly");
  let j = store.jobs[id];
  const msg = (h, p, extra = "") => {
    P.innerHTML = `<div class="empty"><h2>${h}</h2><p>${p}</p>${extra}</div>`;
  };
  if (!j) {
    msg("No result yet", "Launch a run, it will show up here.", '<a class="ghost" href="#/run">New run</a>');
    return;
  }
  if (j.status === "error") {
    P.innerHTML = `<div class="wrap" style="width:100%"><div class="card"><h2>${title(j)} failed</h2><p class="note" style="margin:4px 0 12px">${esc(label(j))}</p><pre>${esc(j.error || "")}</pre><a class="ghost" href="#/run">Back to new run</a></div></div>`;
    return;
  }
  if (j.status === "cancelled") {
    msg(`${title(j)} was stopped`, esc(label(j)), '<a class="ghost" href="#/run">New run</a>');
    return;
  }
  if (j.status !== "done") {
    msg(`${title(j)} is ${j.status}`, esc(j.message || ""));
    return;
  }
  if (!j.result) {
    j.result = (await (await fetch("/job/" + id)).json()).result;
  }
  const { base: refBase, mine, changes: chg } = j.result,
    path = j.mode === "pathway",
    U = path ? 1e6 : 1e3;
  let other = null; // a second run to compare with, instead of the reference
  const solo = cmpId === "none"; // no comparison at all: this run alone
  if (cmpId && cmpId !== id && !solo) {
    const o = store.jobs[cmpId];
    if (o && o.status === "done" && o.mode === j.mode && (path || o.year === j.year)) {
      if (!o.result) o.result = (await (await fetch("/job/" + cmpId)).json()).result;
      other = o;
    }
  }
  const base = solo ? { cap: {}, res: {}, cost_y: {}, gwp_y: {}, prod: {} } : other ? other.result.mine : refBase,
    nBase = solo ? null : other ? cmpName(other) : "Reference",
    nMine = other ? "This run" : "Your run";
  const tabs = (path ? [["dash", "Dashboard"]] : []).concat([
    ["charts", "Charts"],
    ["changes", "Scenario"],
  ]);
  if (!tabs.find((t) => t[0] === tab)) tab = tabs[0][0];
  const done = Object.values(store.jobs)
    .filter((x) => x.status === "done")
    .sort((a, b) => b.created - a.created);
  const pick = `<div class="runpick"><label for="runsel">Run</label><select id="runsel">${done.map((x) => `<option value="${x.id}"${x.id === id ? " selected" : ""}>${esc(title(x))} · ${esc(label(x).slice(0, 56))} · ${fmtDate(x.created)}${dashName(x) ? MID + dashName(x) : ""}</option>`).join("")}</select></div>`;
  const comp = done.filter((x) => x.id !== id && x.mode === j.mode && (path || x.year === j.year));
  const cmpPick = `<div class="runpick"><label for="cmpsel">Compared with</label><select id="cmpsel"><option value="">Reference scenario</option><option value="none"${solo ? " selected" : ""}>None (this run only)</option>${comp.map((x) => `<option value="${x.id}"${other && x.id === other.id ? " selected" : ""}>${esc(title(x))} · ${esc(label(x).slice(0, 50))} · ${fmtDate(x.created)}${dashName(x) ? MID + dashName(x) : ""}</option>`).join("")}</select></div>`;
  P.innerHTML = `<div class="rhead"><div class="rtitle"><h2><span class="kind">${path ? "Pathway" : "Snapshot"}</span>${esc(j.name || (path ? "2020 to 2050" : j.year))}<button class="link" id="rename" title="Rename this run" style="font-size:12.5px">Rename</button></h2>${j.name ? `<p>${esc(baseTitle(j))}</p>` : ""}${layerLine(j)}<details class="browse" style="margin-top:6px"><summary>Details: model version${path ? " and dashboard name" : ""}</summary>${versionLine(j)}${path ? `<p class="note" style="margin-top:6px">Name in the dashboard: <code class="dn">${esc(dashName(j))}</code> <button class="link" data-copy="${esc(dashName(j))}" title="Copy the name">Copy</button></p>` : ""}</details></div><div class="picks">${pick}${cmpPick}</div>
   <div class="kpis"><div class="kpi"><span>${path ? "Transition cost" : "Total cost"}</span><b>${(mine.cost / U).toFixed(path ? 3 : 2)} <small>${path ? "T$CAD" : "G$CAD"}</small></b>${solo ? "" : delta(mine.cost, base.cost)}</div>
   <div class="kpi"><span>${path ? "Cumulated emissions" : "Emissions"}</span><b>${(mine.gwp / (path ? 1e6 : 1e3)).toFixed(path ? 2 : 1)} <small>${path ? "Gt" : "Mt"}CO2e</small></b>${solo ? "" : delta(mine.gwp, base.gwp)}</div>
   <div class="kpi" title="${esc(solverTip(mine))}"><span>Solver</span><b style="${mine.limit_hit ? "color:var(--warn-ink)" : ""}">${mine.limit_hit ? "Time limit" : "Optimal"}</b><small>${solverLine(mine)}</small></div></div>
   </div>
   ${other ? `<div class="note cmpnote" style="margin-top:8px;flex:none">Differences are measured against <b>${esc(nBase)}</b> (${esc(title(other))}, ${fmtDate(other.created)}) instead of the reference scenario.</div>` : ""}
   ${mine.limit_hit ? `<div class="banner"><b>The solver stopped at its time limit (${Math.round(mine.limit_s / 60)} min).</b> ${mine.gap != null ? `The solution is within ${(mine.gap * 100).toFixed(2)} % of the best possible cost: the true optimum can be at most that much lower.` : "This is the best solution found so far, not proven optimal."}</div>` : ""}
   <div class="tabs" role="tablist">${tabs.map(([k, n]) => `<button role="tab" aria-selected="${k === tab}" data-t="${k}" class="${k === tab ? "on" : ""}">${n}</button>`).join("")}<span class="tabact"><a class="ghost" id="xl" href="/export/${id}.xlsx" download title="Summary, scenario, capacities, resource use and yearly results as an Excel file">Export to Excel</a><a class="ghost" id="chg" href="#/run">New run</a></span></div><div class="tabbody" id="tabbody"></div>`;
  P.classList.toggle("dashonly", tab === "dash"); // dashboard tab: the page scrolls, the dashboard has a fixed, full-screen height
  $("#chg").onclick = () => (location.hash = "#/run");
  $("#rename").onclick = async () => {
    const n = await askText(
      "Name of this run (shown in the lists). The dashboard keeps the name it was created with.",
      j.name || "",
      "e.g. Wind boost 2040",
      "Save"
    );
    if (n === null) return;
    const r = await fetch("/rename/" + id, { method: "POST", body: JSON.stringify({ name: n }) });
    if (r.ok) {
      j.name = (await r.json()).name;
      renderResults(id, cmpId);
    } else toast("This name could not be saved");
  };
  $("#runsel").onchange = (e) => {
    location.hash = "#/results/" + e.target.value + (cmpId && cmpId !== e.target.value ? "/" + cmpId : "");
  };
  $("#cmpsel").onchange = (e) => {
    location.hash = "#/results/" + id + (e.target.value ? "/" + e.target.value : "");
  };
  $$(".tabs button").forEach(
    (b) =>
      (b.onclick = () => {
        tab = b.dataset.t;
        renderResults(id, cmpId);
      })
  );
  const body = $("#tabbody");
  if (tab === "dash") {
    body.classList.add("fill");
    const u = (r) => `/runs/${r}/graphs/index.html`,
      cmpRun = other ? other.result.mine.run : (base && base.run) || "reference"; // with a reference layer, its own reference
    body.innerHTML = `<div class="dbar"><div class="seg" id="dsel"><button data-r="${mine.run}" class="on">Your run</button>${!solo && mine.run !== cmpRun ? `<button data-r="${cmpRun}">${other ? "Compared run" : "Reference"}</button>` : ""}</div>
     <span class="note">The dashboard has its own run selector: use it to switch run or compare.</span><span class="sp"></span><button class="ghost sm" id="fs">Full screen</button><a class="ghost sm" id="dopen" target="_blank" href="${u(mine.run)}">Open in a new tab</a></div>
     <iframe class="dframe" id="dframe" title="Dashboard" src="${u(mine.run)}"></iframe>`;
    $$("#dsel button").forEach(
      (b) =>
        (b.onclick = () => {
          $$("#dsel button").forEach((x) => x.classList.toggle("on", x === b));
          $("#dframe").src = u(b.dataset.r);
          $("#dopen").href = u(b.dataset.r);
        })
    );
    $("#fs").onclick = () => $("#dframe").requestFullscreen?.();
    // fixed height: once the page is scrolled down, the dashboard fills the whole visible area
    const fit = () => {
      const f = $("#dframe");
      if (!f || !f.isConnected) {
        removeEventListener("resize", fit);
        return;
      }
      f.style.height = Math.max(300, P.clientHeight - $(".dbar").offsetHeight - 34) + "px";
    };
    fit();
    addEventListener("resize", fit);
  } else if (tab === "charts") {
    body.innerHTML = path
      ? `<div class="charts">${chartCard("c0", "Annual cost", "Million CAD per year")}${chartCard("c1", "Annual emissions", "kt CO2-eq per year")}${capCard("c2", "Installed capacities in 2050", "wide")}</div>`
      : `<div class="charts">${mixCard(base, mine)}${capCard("c1", "Installed capacities")}${chartCard("c2", "Resources used", "GWh per year")}</div>`;
    if (path) {
      lines("c0", base.cost_y, mine.cost_y, "M$CAD", nBase, nMine);
      lines("c1", base.gwp_y, mine.gwp_y, "kt CO2-eq", nBase, nMine);
      drawCap("c2", base, mine, nBase, nMine);
    } else {
      drawCap("c1", base, mine, nBase, nMine);
      bars("c2", base.res, mine.res, "GWh", nBase, nMine);
      drawMix(base, mine, nBase, nMine);
    }
    $$("[data-table]").forEach((b) => (b.onclick = () => toggleTable(b.dataset.table, b)));
  } else {
    const d = jobDescs(j.params);
    const sc = j.request
      ? `<div class="scbtns" style="max-width:380px"><button class="ghost" id="sc-edit">Edit as a new run</button><button class="ghost" id="sc-dl">Save scenario file</button></div>`
      : "";
    body.innerHTML = d.length
      ? `<div class="card"><h4 style="margin-bottom:8px">What was changed</h4><ul class="chglist">${d.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>${sc}${chg ? `<p class="note" style="margin-bottom:8px">This is the <code>my_changes.dat</code> generated from the form: the same text you would write by hand.</p><pre>${esc(chg)}</pre>` : ""}</div>`
      : `<div class="card"><p>No change: this is the reference scenario.</p>${sc}</div>`;
    if (j.request) {
      const req = () => ({ ...j.request, name: j.name || "" });
      $("#sc-edit").onclick = () => applyScenario(req());
      $("#sc-dl").onclick = () => saveScenario(req());
    }
  }
}
/* production mix of a snapshot: for each end-use category, the technologies that supply it, reference next to your run */
const MIXCAT = {
  ELECTRICITY: ["Electricity", "TWh/y"],
  HEAT_LOW_T: ["Low-temperature heat", "TWh/y"],
  HEAT_HIGH_T: ["High-temperature heat", "TWh/y"],
  MOB_PRIVATE: ["Private passenger mobility", "Gpkm/y"],
  MOB_PUBLIC: ["Public passenger mobility", "Gpkm/y"],
  MOB_FREIGHT: ["Freight mobility", "Gtkm/y"],
  INDUSTRY: ["Industry", "TWh/y"],
  H2_SYNFUELS: ["Hydrogen and synthetic fuels", "TWh/y"],
};
const MIXCOL = PALETTE,
  MIXR = { cat: null, share: false };
const mixCats = (b, m) => Object.keys(MIXCAT).filter((c) => (b.prod && b.prod[c]) || (m.prod && m.prod[c]));
function mixCard(base, mine) {
  const cats = mixCats(base, mine);
  if (!cats.length) return "";
  if (!cats.includes(MIXR.cat)) MIXR.cat = cats[0];
  return `<div class="card chart wide"><div class="chead"><div><h4>Production mix</h4><div class="cs" id="mixcs"></div></div></div>
   <div class="srow" style="margin:0 0 8px;gap:10px"><div class="seg" id="rmixcat">${cats.map((c) => `<button data-c="${c}">${MIXCAT[c][0]}</button>`).join("")}</div><div class="seg" id="rmixmode"><button data-v="abs">Amount</button><button data-v="share">Share</button></div></div>
   <div id="c_mix"></div></div>`;
}
function drawMix(base, mine, nb, nmine) {
  const el = $("#c_mix");
  if (!el) return;
  const c = MIXR.cat;
  if (!c) return;
  $$("#rmixcat button").forEach((b) => {
    b.classList.toggle("on", b.dataset.c === c);
    b.onclick = () => {
      MIXR.cat = b.dataset.c;
      drawMix(base, mine, nb, nmine);
    };
  });
  $$("#rmixmode button").forEach((b) => {
    b.classList.toggle("on", b.dataset.v === (MIXR.share ? "share" : "abs"));
    b.onclick = () => {
      MIXR.share = b.dataset.v === "share";
      drawMix(base, mine, nb, nmine);
    };
  });
  const B = (base.prod || {})[c] || {},
    M = (mine.prod || {})[c] || {},
    unit = MIXCAT[c][1],
    tot = {};
  [B, M].forEach((m) =>
    Object.entries(m).forEach(([t, v]) => {
      tot[t] = Math.max(tot[t] || 0, v);
    })
  );
  const order = Object.keys(tot).sort((a, b) => tot[b] - tot[a]),
    top = order.slice(0, 9),
    rest = order.slice(9),
    lab = (t) => (NAMES[t] ? NAMES[t].label : t.replace(/_/g, " ")),
    xs = [nb, nmine],
    sum = (m) => Object.values(m).reduce((x, v) => x + v, 0);
  $("#mixcs").textContent =
    MIXCAT[c][0] +
    ", " +
    unit +
    (MIXR.share ? " (share of the category)" : "") +
    ". The largest technologies are shown, the others are grouped.";
  const tr = top.map((t, i) => ({
    type: "bar",
    name: lab(t),
    x: xs,
    y: [B[t] || 0, M[t] || 0],
    marker: { color: MIXCOL[i % MIXCOL.length] },
    hovertemplate: "%{fullData.name}: %{y:,.2f} " + (MIXR.share ? "%" : unit) + "<extra></extra>",
  }));
  if (rest.length)
    tr.push({
      type: "bar",
      name: "Other",
      x: xs,
      y: [rest.reduce((a, t) => a + (B[t] || 0), 0), rest.reduce((a, t) => a + (M[t] || 0), 0)],
      marker: { color: "#9aa4b2" },
      hovertemplate: "Other: %{y:,.2f} " + (MIXR.share ? "%" : unit) + "<extra></extra>",
    });
  let tt = [sum(B), sum(M)];
  if (nb === null) {
    tr.forEach((t) => {
      t.x = t.x.slice(1);
      t.y = t.y.slice(1);
    });
    tt = tt.slice(1);
  }
  if (MIXR.share)
    tr.forEach((t) => {
      t.y = t.y.map((v, i) => (tt[i] ? (100 * v) / tt[i] : 0));
    });
  Plotly.react(
    el,
    tr,
    layout({
      barmode: "stack",
      height: 380,
      margin: { t: 20, l: 60, r: 16, b: 90 },
      legend: { orientation: "h", y: -0.18, font: { color: cssv("--ink2") } },
      xaxis: { type: "category", tickfont: { color: cssv("--ink2") } },
      yaxis: {
        title: { text: MIXR.share ? "% of the category" : unit, font: { color: cssv("--ink3") } },
        gridcolor: cssv("--line2"),
        zeroline: false,
        range: MIXR.share ? [0, 100] : undefined,
        tickfont: { color: cssv("--ink3") },
      },
    }),
    { displayModeBar: false, responsive: true }
  );
}
/* charts: reference in neutral gray, your run in the brand series color, thin marks, recessive grid, table view, hover tooltips */
/* installed capacities: one chart per family of technologies, because the units differ (GW of electricity or heat, Mpkm/h of passenger transport, Mtkm/h of freight) */
const CAPFAM = {
  elec: ["Electricity supply", "GW"],
  heat: ["Heat supply", "GW"],
  pass: ["Passenger mobility", "Mpkm/h"],
  freight: ["Freight mobility", "Mtkm/h"],
  other: ["Fuels, hydrogen, carbon and industry", "GW of main output"],
};
let TINFRA = new Set(); // grids, transformers and storage: not shown
let TLAYER = {}; // technology -> main output layer, from /catalog
let CAPSEL = "elec"; // the family shown, kept when another run is opened
const FAMOF = {}; // results name vehicles by family (CAR_EV, SEMI_LH_CNG), the data by distance too (CAR_EV_SD, CAR_EV_MD): such a name takes the layer of its variants
const layerOf = (k) => {
  if (TLAYER[k]) return TLAYER[k];
  if (!(k in FAMOF)) {
    const ls = Object.keys(TLAYER)
      .filter((t) => t.startsWith(k + "_"))
      .map((t) => TLAYER[t]);
    FAMOF[k] = ls.length ? (ls.every((l) => l.startsWith("MOB_FREIGHT")) ? "MOB_FREIGHT" : ls.every((l) => l.startsWith("MOB_")) ? "MOB_PRIVATE" : "") : "";
  }
  return FAMOF[k];
};
/* the unit of a parameter for a technology: the schema gives GW and GWh, but a carbon-capture technology is in kt CO2/h and kt CO2, a vehicle in Mpkm/h or Mtkm/h
   (same rule as unit_for() in backend/modeldata.py) */
function unitFor(unit, item) {
  const l = item ? layerOf(item) || "" : "";
  const [e, p] = l.startsWith("CO2") ? ["kt CO2", "kt CO2/h"] : l.startsWith("MOB_FREIGHT") ? ["Mtkm", "Mtkm/h"] : l.startsWith("MOB_") ? ["Mpkm", "Mpkm/h"] : [null, null];
  if (!e) return unit;
  return unit.replace(/\/GW(?!h)/g, `/(${p})`).replace(/\/GWh/g, `/(${e})`).replace(/GWh/g, e).replace(/GW/g, p);
}
const capFamily = (k) => {
  const l = layerOf(k);
  return l.startsWith("ELECTRICITY") ? "elec" : l.startsWith("HEAT") ? "heat" : l.startsWith("MOB_FREIGHT") ? "freight" : l.startsWith("MOB_") ? "pass" : "other";
};
function capCard(id, t, cls = "") {
  const opts = Object.entries(CAPFAM).map(([k, v]) => `<option value="${k}"${k === CAPSEL ? " selected" : ""}>${v[0]}</option>`).join("");
  return `<div class="card chart ${cls}"><div class="chead"><div><h4>${t}</h4><div class="cs" id="${id}-cs"></div></div><div style="display:flex;gap:8px;align-items:center"><select id="${id}-fam" aria-label="Family of technologies">${opts}</select><button class="ghost sm" data-table="${id}">Table</button></div></div><div id="${id}"></div><div id="${id}-t" style="display:none"></div></div>`;
}
function drawCap(id, base, mine, nb, nm) {
  const draw = () => {
    const [name, unit] = CAPFAM[CAPSEL],
      pick = (m) => {
        const all = m.cap_all || m.cap || {};
        return Object.fromEntries(
          Object.entries(all)
            .filter(([k, v]) => capFamily(k) === CAPSEL && !TINFRA.has(k) && !/(^TRAFO|_GRID$|_STO$)/.test(k) && v > 1e-3)
            .sort((a, b) => b[1] - a[1])
            .slice(0, 12)
        );
    };
    const b = pick(base),
      m = pick(mine),
      keys = [...new Set([...Object.keys(b), ...Object.keys(m)])];
    // the largest technologies of either run, in both runs
    const all = (x) => x.cap_all || x.cap || {};
    const full = (x) => Object.fromEntries(keys.map((k) => [k, all(x)[k] || 0]));
    $("#" + id + "-cs").textContent = name + ", " + unit + ". The 12 largest technologies.";
    if (!keys.length) {
      $("#" + id).innerHTML = '<p class="note" style="padding:24px 8px">Nothing installed in this family.</p>';
      CH[id] = { names: [nb, nm], rows: [] };
      return;
    }
    bars(id, full(base), full(mine), unit, nb, nm);
  };
  $("#" + id + "-fam").onchange = (e) => {
    CAPSEL = e.target.value;
    $$(".chart select[id$='-fam']").forEach((x) => (x.value = CAPSEL));
    draw();
  };
  draw();
}
/* which version of the model made this run, and a warning when the model was edited since */
/* the reference layer a run was computed with (its own values): the reference of the comparison is the model with that layer */
function layerLine(j) {
  const l = (j.params || {}).layer;
  return l ? `<p class="note" style="margin-top:4px">Reference layer: <b>${esc(l.name)}</b> (${l.n} value${l.n > 1 ? "s" : ""}). The changes and the comparison are relative to this layer.</p>` : "";
}
function versionLine(j) {
  const v = j.version;
  if (!v) return `<p class="note" style="margin-top:6px">Model version: not recorded (this run was made before versions were kept).</p>`;
  const g = v.git ? `commit <code>${esc(v.git.commit)}</code>${v.git.dirty ? " with uncommitted changes" : ""} · ` : "";
  const ch = v.changed || [];
  const warn = ch.length
    ? `<p class="note" style="margin-top:6px;color:var(--warn,#b45309)">The model was edited since this run (${ch.length} file${ch.length > 1 ? "s" : ""}: ${esc(ch.slice(0, 4).map((f) => f.split("/").pop()).join(", "))}${ch.length > 4 ? ", ..." : ""}). Running it again may give different results.</p>`
    : `<p class="note" style="margin-top:6px">The model has not changed since this run.</p>`;
  return `<p class="note" style="margin-top:6px">Model version: ${g}data <code>${esc(v.data.slice(0, 8))}</code>, code <code>${esc(v.code.slice(0, 8))}</code></p>${warn}`;
}
function chartCard(id, t, sub, cls = "") {
  return `<div class="card chart ${cls}"><div class="chead"><div><h4>${t}</h4><div class="cs">${sub}</div></div><button class="ghost sm" data-table="${id}">Table</button></div><div id="${id}"></div><div id="${id}-t" style="display:none"></div></div>`;
}
function toggleTable(id, btn) {
  const t = $("#" + id + "-t"),
    p = $("#" + id),
    on = t.style.display === "none";
  if (on) {
    const d = CH[id];
    t.innerHTML = `<table class="tbl"><tr><th></th>${d.names[0] === null ? "" : `<th>${esc(d.names[0])}</th>`}<th>${esc(d.names[1])}</th></tr>${d.rows.map((r) => `<tr><td>${esc(r[0])}</td>${d.names[0] === null ? "" : `<td>${(+r[1]).toLocaleString("en-US", { maximumFractionDigits: 1 })}</td>`}<td>${(+r[2]).toLocaleString("en-US", { maximumFractionDigits: 1 })}</td></tr>`).join("")}</table>`;
  }
  t.style.display = on ? "" : "none";
  p.style.display = on ? "none" : "";
  btn.textContent = on ? "Chart" : "Table";
}
function layout(extra) {
  const ink = cssv("--ink2"),
    grid = cssv("--line2");
  return {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "system-ui,-apple-system,Segoe UI,sans-serif", size: 12.5, color: ink },
    margin: { t: 34, l: 12, r: 16, b: 40 },
    legend: { orientation: "h", x: 0, xanchor: "left", y: 1.12, font: { color: ink } },
    hoverlabel: { bgcolor: cssv("--surface"), bordercolor: cssv("--line"), font: { color: cssv("--ink"), size: 13 } },
    ...extra,
  };
}
function bars(id, base, mine, unit, nb = "Reference", nmine = "Your run") {
  const keys = [...new Set([...Object.keys(base), ...Object.keys(mine)])].sort(
    (a, b) => (mine[a] || base[a] || 0) - (mine[b] || base[b] || 0)
  );
  CH[id] = {
    names: [nb, nmine],
    rows: keys
      .slice()
      .reverse()
      .map((k) => [NAMES[k] ? NAMES[k].label : k, base[k] || 0, mine[k] || 0]),
  };
  const nm = (k) => {
      const x = NAMES[k] ? NAMES[k].name : k;
      return x.length > 36 ? x.slice(0, 35) + "…" : x;
    },
    cd = keys.map((k) => (NAMES[k] ? NAMES[k].name + " (" + k + ")" : k));
  const mk = (c) => ({ color: c }),
    ht = `%{customdata}<br>%{fullData.name}: %{x:,.1f} ${unit}<extra></extra>`;
  Plotly.newPlot(
    id,
    [
      {
        y: keys,
        x: keys.map((k) => base[k] || 0),
        customdata: cd,
        name: nb,
        type: "bar",
        orientation: "h",
        marker: mk(cssv("--ref")),
        hovertemplate: ht,
      },
      {
        y: keys,
        x: keys.map((k) => mine[k] || 0),
        customdata: cd,
        name: nmine,
        type: "bar",
        orientation: "h",
        marker: mk(cssv("--mine")),
        hovertemplate: ht,
      },
    ].slice(nb === null ? 1 : 0),
    layout({
      barmode: "group",
      bargap: 0.34,
      bargroupgap: 0.1,
      height: Math.max(300, keys.length * 34 + 90),
      xaxis: {
        title: { text: unit, font: { color: cssv("--ink3") } },
        gridcolor: cssv("--line2"),
        zeroline: false,
        tickfont: { color: cssv("--ink3") },
      },
      yaxis: {
        automargin: true,
        tickmode: "array",
        tickvals: keys,
        ticktext: keys.map(nm),
        ticks: "outside",
        ticklen: 10,
        tickcolor: "rgba(0,0,0,0)",
        tickfont: { color: cssv("--ink2") },
      },
    }),
    { displayModeBar: false, responsive: true }
  );
}
function lines(id, base, mine, unit, nb = "Reference", nmine = "Your run") {
  const xs = Object.keys(nb === null ? mine : base).map(Number).sort();
  CH[id] = { names: [nb, nmine], rows: xs.map((x) => [x, base[x], mine[x]]) };
  const ring = { color: cssv("--surface"), width: 2 },
    ht = `%{x}<br>%{fullData.name}: %{y:,.0f} ${unit}<extra></extra>`;
  Plotly.newPlot(
    id,
    [
      {
        x: xs,
        y: xs.map((x) => base[x]),
        name: nb,
        mode: "lines+markers",
        line: { color: cssv("--ref"), width: 2 },
        marker: { size: 8, color: cssv("--ref"), line: ring },
        hovertemplate: ht,
      },
      {
        x: xs,
        y: xs.map((x) => mine[x]),
        name: nmine,
        mode: "lines+markers",
        line: { color: cssv("--mine"), width: 2 },
        marker: { size: 8, color: cssv("--mine"), line: ring },
        hovertemplate: ht,
      },
    ].slice(nb === null ? 1 : 0),
    layout({
      height: 320,
      hovermode: "x unified",
      xaxis: { tickvals: xs, gridcolor: "rgba(0,0,0,0)", zeroline: false, tickfont: { color: cssv("--ink3") } },
      yaxis: {
        title: { text: unit, font: { color: cssv("--ink3") }, standoff: 8 },
        automargin: true,
        gridcolor: cssv("--line2"),
        zeroline: false,
        tickfont: { color: cssv("--ink3") },
        rangemode: "tozero",
        tickformat: ",.0f",
      },
    }),
    { displayModeBar: false, responsive: true }
  );
}
