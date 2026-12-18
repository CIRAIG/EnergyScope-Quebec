/* EXPERIMENTAL - tornado diagram: each parameter family is varied alone by -x % and +x %, and the effect on cost and emissions is ranked.
   Self-contained: remove this file, its <script> tag, the nav link and the route line in index.html to take it out. */
(function () {
  const COLORS = { low: "#2a78d6", high: "#e8833a" },
    GREY = { low: "#aab3c0", high: "#c9cfd8" },
    NOISE = 0.1; // below NOISE %, an effect cannot be told from the solver tolerance
  const U = {
    snapshot: { cost: 1e3, costU: "G$CAD", gwp: 1e3, gwpU: "Mt CO2e" },
    pathway: { cost: 1e6, costU: "T$CAD", gwp: 1e6, gwpU: "Gt CO2e" },
  };
  const DEFAULT = ["inv_wind", "inv_pv", "inv_hydro", "inv_heat_lt_dec", "inv_veh_private", "op_fossil", "op_bio", "op_elec"];
  const F = { mode: "snapshot", pct: 20, list: [], metric: "cost" };
  const G = { param: "c_inv", scope: "item", targetId: "", group: "", pmode: "items", infra: false, filter: "" };
  let CATS = null,
    ITEMS = null,
    timer = null,
    cur = null,
    shown = "";
  const num = (v, d = 2) =>
    v == null || !isFinite(v) ? "" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d });
  const css = `#page-tornado .wrap{max-width:1180px;margin:0 auto}
.tgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:6px 18px;margin:10px 0}
.tgrid label{display:flex;gap:8px;align-items:flex-start;font-size:13.5px;cursor:pointer}
.tpanel{max-height:440px;overflow:auto;border:1px solid var(--line);border-radius:10px;padding:6px 12px;margin-top:8px}
.tpanel details{margin:2px 0}.tpanel summary{cursor:pointer;padding:5px 0;font-size:13.5px;display:flex;gap:8px;align-items:center}
.tpanel details details{margin-left:22px}.tpitems{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:3px 14px;margin:2px 0 8px 40px}
.tpitems label{display:flex;gap:7px;align-items:flex-start;font-size:13px;cursor:pointer}.tpanel input[type=checkbox]{width:auto;flex:none;margin-top:3px}`;
  document.head.appendChild(Object.assign(document.createElement("style"), { textContent: css }));

  function frame() {
    const P = $("#page-tornado");
    if (P.dataset.ready) return;
    P.dataset.ready = "1";
    P.innerHTML = `<div class="wrap"><div class="pagehead"><h1>Tornado diagram</h1><p>Each parameter family is varied alone, down and up by the same percentage, with everything else at the reference. The bars show how much the total cost or the emissions move: the longest bars are the parameters that matter most.</p></div>
  <div id="tform"></div><div id="tbody"></div><div id="tlist"></div></div>`;
  }

  /* the lists are loaded once, whoever asks first: a second call while the first is still loading waits for it */
  let loading = null;
  const ensure = () => (loading = loading || load());
  async function load() {
    try {
      ITEMS = await (await fetch("/tornado_items")).json();
    } catch (e) {
      ITEMS = [];
    }
    try {
      const c = await (await fetch("/catalog")).json();
      CATS = { tech: c.technologies, res: c.resources };
    } catch (e) {
      CATS = { tech: [], res: [] };
    }
    if (!F.list.length)
      DEFAULT.forEach((id) => {
        const it = ITEMS.find((i) => i.id === id);
        if (it) F.list.push({ key: "p:" + id, label: it.label, spec: { preset: id } });
      });
  }
  const flat = () => {
    const o = [];
    for (const blk of Object.keys(PARAMS))
      for (const kd of Object.keys(PARAMS[blk]))
        for (const p of PARAMS[blk][kd]) o.push({ id: p[0], label: p[1], unit: p[2], op: p[3], kind: kd });
    return o;
  };
  const pinfo = (id) => flat().find((p) => p.id === id);
  const dur = (m) => (m >= 180 ? Math.round(m / 6) / 10 + " h" : Math.round(m) + " min");
  function estimate() {
    const n = F.list.length,
      lim = +($("#tlim") || {}).value || 5,
      per = F.mode === "snapshot" ? 0.4 : lim + 2,
      el = $("#test");
    if (!el) return;
    el.textContent =
      n >= 2
        ? `${n} parameters = ${2 * n} runs: about ${dur(2 * n * per)} in total (${F.mode === "snapshot" ? "about 25 s" : "about " + per + " min"} per run). The reference run is computed first if it is not stored yet.`
        : "Choose at least two parameters.";
  }
  function renderForm() {
    const box = $("#tform");
    if (!box) return;
    box.innerHTML = `<section class="card"><div class="srow" style="margin-top:0"><div class="seg" id="tmode"><button data-v="snapshot" class="${F.mode === "snapshot" ? "on" : ""}">Snapshot</button><button data-v="pathway" class="${F.mode === "pathway" ? "on" : ""}">Pathway 2020-2050</button></div><span class="note" id="test"></span></div>
   <div class="sgrid"><div><label for="tpct">Variation (+/- %)</label><input id="tpct" type="number" min="5" max="50" value="${F.pct}"></div>
    <div id="tyear"${F.mode === "pathway" ? ' style="display:none"' : ""}><label for="tyearsel">Year</label><select id="tyearsel">${[2020, 2025, 2030, 2035, 2040, 2045, 2050].map((y) => `<option${y === 2030 ? " selected" : ""}>${y}</option>`).join("")}</select></div>
    <div id="tlimit"${F.mode === "pathway" ? "" : ' style="display:none"'}><label for="tlim">Solver time limit per run (min)</label><input id="tlim" type="number" min="3" max="60" value="5"></div></div>
   <div class="srow"><b style="font-size:13.5px">Parameters to compare</b><span class="sp" style="flex:1"></span><button class="ghost sm" id="tdef">Add the suggested set</button><button class="ghost sm" id="tnone">Clear the list</button></div>
   <div class="sgrid"><div><label for="tparam">Parameter</label><select id="tparam">${flat()
     .map(
       (p) =>
         `<option value="${p.id}"${p.id === G.param ? " selected" : ""}>${esc(p.label)} (${p.kind === "tech" ? "technology" : "resource"})</option>`
     )
     .join("")}</select></div>
    <div><label>Applies to</label><div class="seg" id="tscope"><button data-v="item" class="${G.scope === "item" ? "on" : ""}">One item</button><button data-v="group" class="${G.scope === "group" ? "on" : ""}">A whole group</button></div></div>
    <div id="ttarget"></div></div>
   <div class="srow"><button class="ghost" id="tadd">Add to the list</button><span class="note" id="taddmsg"></span></div>
   <div class="srow" style="margin-top:14px"><b style="font-size:13.5px">Browse all parameters of this type</b><span class="sp" style="flex:1"></span>
    <div class="seg" id="tpmode"><button data-v="items" class="${G.pmode === "items" ? "on" : ""}">Each item separately</button><button data-v="group" class="${G.pmode === "group" ? "on" : ""}">Groups as one parameter</button></div></div>
   <div class="srow"><input id="tfilter" type="text" placeholder="Filter by name" value="${esc(G.filter)}" style="max-width:260px"><label style="display:flex;gap:6px;align-items:center;font-size:13px"><input type="checkbox" id="tinfra"${G.infra ? " checked" : ""} style="width:auto"> Show infrastructure</label><span class="note" id="tpcount"></span></div>
   <div class="tpanel" id="tpanel"></div>
   <div id="tsel" style="margin-top:10px"></div>
   ${esqcBase.html(F.mode)}
   <div class="srow"><span class="sp" style="flex:1"></span><input id="tname" type="text" placeholder="Name (optional)" maxlength="60" style="max-width:240px"><button class="primary" id="trun">Run the analysis</button></div>
   <div class="note" id="terr" style="color:var(--bad);margin-top:8px"></div></section>`;
    estimate();
    $$("#tmode button").forEach(
      (b) =>
        (b.onclick = () => {
          F.mode = b.dataset.v;
          F.pct = +$("#tpct").value || 20;
          renderForm();
        })
    );
    $("#tparam").onchange = (e) => {
      G.param = e.target.value;
      G.targetId = "";
      fillTarget();
      renderPanel();
    };
    $$("#tscope button").forEach(
      (b) =>
        (b.onclick = () => {
          G.scope = b.dataset.v;
          $$("#tscope button").forEach((x) => x.classList.toggle("on", x === b));
          fillTarget();
        })
    );
    $("#tadd").onclick = addEntry;
    $$("#tpmode button").forEach(
      (b) =>
        (b.onclick = () => {
          G.pmode = b.dataset.v;
          $$("#tpmode button").forEach((x) => x.classList.toggle("on", x === b));
          renderPanel();
        })
    );
    $("#tfilter").oninput = (e) => {
      G.filter = e.target.value;
      renderPanel();
    };
    $("#tinfra").onchange = (e) => {
      G.infra = e.target.checked;
      renderPanel();
    };
    $("#tnone").onclick = () => {
      F.list = [];
      F.pct = +$("#tpct").value || 20;
      changed();
    };
    $("#tdef").onclick = () => {
      DEFAULT.forEach((id) => {
        const it = ITEMS.find((i) => i.id === id);
        if (it && !F.list.some((e) => e.key === "p:" + id))
          F.list.push({ key: "p:" + id, label: it.label, spec: { preset: id } });
      });
      changed();
    };
    fillTarget();
    drawSel();
    renderPanel();
    $("#tlim").oninput = estimate;
    esqcBase.wire();
    $("#trun").onclick = launch;
  }
  function fillTarget() {
    const pm = pinfo(G.param),
      pool = CATS[pm.kind] || [],
      box = $("#ttarget");
    if (G.scope === "group") {
      const groups = [...new Set(pool.map((x) => x.group))].sort(byGroup);
      if (!groups.includes(G.group)) G.group = groups[0] || "";
      box.innerHTML = `<label for="tgroup">Group</label><select id="tgroup">${groups.map((g) => `<option${g === G.group ? " selected" : ""}>${esc(g)}</option>`).join("")}</select>`;
      $("#tgroup").onchange = (e) => {
        G.group = e.target.value;
      };
    } else
      window.esqcCombo(
        box,
        pm.kind === "tech" ? "Technology (type to search)" : "Resource (type to search)",
        pool,
        G.targetId,
        (id) => {
          G.targetId = id;
        },
        "e.g. Onshore wind"
      );
  }
  function addEntry() {
    const msg = $("#taddmsg");
    msg.textContent = "";
    const pm = pinfo(G.param),
      pool = CATS[pm.kind] || [];
    let spec, label, key;
    if (G.scope === "item") {
      const it = pool.find((x) => x.id === G.targetId);
      if (!it) {
        msg.textContent = "Choose an item from the list.";
        return;
      }
      spec = { param: G.param, scope: "item", target: it.id };
      label = `${pm.label} of ${it.label}`;
      key = `${G.param}|i|${it.id}`;
    } else {
      const n = pool.filter((x) => x.group === G.group).length;
      spec = { param: G.param, scope: "group", group: G.group };
      label = `${pm.label} of all ${G.group} (${n})`;
      key = `${G.param}|g|${G.group}`;
    }
    if (F.list.some((e) => e.key === key)) {
      msg.textContent = "Already in the list.";
      return;
    }
    F.list.push({ key, label: label[0].toUpperCase() + label.slice(1), spec });
    changed();
  }
  const cap1 = (t) => t[0].toUpperCase() + t.slice(1);
  function changed() {
    drawSel();
    estimate();
    syncPanel();
  }
  function drawSel() {
    const box = $("#tsel");
    if (!box) return;
    const n = F.list.length;
    box.innerHTML = !n
      ? '<div class="note">No parameter yet. Add at least two, or use the suggested set.</div>'
      : `<details${n <= 15 ? " open" : ""}><summary style="cursor:pointer;font-size:13.5px"><b>${n} parameter${n > 1 ? "s" : ""} selected</b> (${2 * n} runs)</summary><div class="stable" style="margin-top:6px"><table class="s"><tbody>${F.list.map((e, i) => `<tr><td>${esc(e.label)}</td><td class="n"><button class="link" data-r="${i}">Remove</button></td></tr>`).join("")}</tbody></table></div></details>`;
    $$("#tsel [data-r]").forEach(
      (b) =>
        (b.onclick = () => {
          F.list.splice(+b.dataset.r, 1);
          changed();
        })
    );
  }

  /* browse panel: every item of the chosen parameter type, by group and subgroup, with a checkbox at each level */
  let TREE = {};
  function renderPanel() {
    const box = $("#tpanel");
    if (!box || !CATS) return;
    const pm = pinfo(G.param),
      q = (G.filter || "").trim().toLowerCase(),
      items = G.pmode === "items";
    const pool = (CATS[pm.kind] || []).filter(
      (x) =>
        (G.infra || x.group !== "Grids and infrastructure") &&
        (!q || x.label.toLowerCase().includes(q) || x.id.toLowerCase().includes(q))
    );
    TREE = {};
    const tree = {};
    pool.forEach((x) => {
      const sub = x.sub || x.group;
      ((tree[x.group] = tree[x.group] || {})[sub] = tree[x.group][sub] || []).push(x);
    });
    let h = "";
    Object.keys(tree)
      .sort(byGroup)
      .forEach((g) => {
        const subs = Object.keys(tree[g]).sort(),
          all = subs.flatMap((s) => tree[g][s]);
        TREE["g|" + g] = { items: all, g };
        h += `<details${q ? " open" : ""}><summary><input type="checkbox" data-k="g|${esc(g)}"><b>${esc(g)}</b><span class="note" data-c="g|${esc(g)}"></span></summary>`;
        subs.forEach((s) => {
          const its = tree[g][s],
            single = subs.length === 1 && s === g;
          TREE["s|" + g + "|" + s] = { items: its, g, s };
          const list = items
            ? `<div class="tpitems">${its
                .map((x) => {
                  TREE["i|" + x.id] = { items: [x] };
                  return `<label><input type="checkbox" data-k="i|${esc(x.id)}"><span>${esc(x.label)}</span></label>`;
                })
                .join("")}</div>`
            : "";
          h += single
            ? list
            : `<details${q ? " open" : ""}><summary><input type="checkbox" data-k="s|${esc(g)}|${esc(s)}">${esc(s)}<span class="note" data-c="s|${esc(g)}|${esc(s)}"></span></summary>${list}</details>`;
        });
        h += "</details>";
      });
    box.innerHTML = h || '<div class="note" style="padding:8px">Nothing matches.</div>';
    box.onchange = (e) => {
      const k = e.target.dataset.k;
      if (!k) return;
      const t = TREE[k];
      if (!t) return;
      if (items) setItems(t.items, e.target.checked);
      else setGroup(k, t, e.target.checked);
      changed();
    };
    syncPanel();
  }
  function setItems(its, on) {
    const pm = pinfo(G.param);
    its.forEach((x) => {
      const key = `${G.param}|i|${x.id}`,
        i = F.list.findIndex((e) => e.key === key);
      if (on && i < 0)
        F.list.push({
          key,
          label: cap1(`${pm.label} of ${x.label}`),
          spec: { param: G.param, scope: "item", target: x.id },
        });
      if (!on && i >= 0) F.list.splice(i, 1);
    });
  }
  function setGroup(k, t, on) {
    const pm = pinfo(G.param),
      sub = k.startsWith("s|"),
      key = sub ? `${G.param}|s|${t.g}|${t.s}` : `${G.param}|g|${t.g}`,
      i = F.list.findIndex((e) => e.key === key);
    if (on && i < 0)
      F.list.push({
        key,
        label: cap1(`${pm.label} of all ${sub ? t.s : t.g} (${t.items.length})`),
        spec: sub
          ? { param: G.param, scope: "sub", group: t.g, sub: t.s }
          : { param: G.param, scope: "group", group: t.g },
      });
    if (!on && i >= 0) F.list.splice(i, 1);
  }
  function syncPanel() {
    const box = $("#tpanel");
    if (!box) return;
    const keys = new Set(F.list.map((e) => e.key)),
      items = G.pmode === "items";
    let tot = 0,
      ns = 0;
    $$("#tpanel input[data-k]").forEach((cb) => {
      const k = cb.dataset.k,
        t = TREE[k];
      if (!t) return;
      let st;
      if (k.startsWith("i|") || !items) {
        const key = k.startsWith("i|")
          ? `${G.param}|i|${k.slice(2)}`
          : k.startsWith("g|")
            ? `${G.param}|g|${t.g}`
            : `${G.param}|s|${t.g}|${t.s}`;
        st = keys.has(key) ? 2 : 0;
      } else {
        const n = t.items.filter((x) => keys.has(`${G.param}|i|${x.id}`)).length;
        st = n === 0 ? 0 : n === t.items.length ? 2 : 1;
      }
      cb.checked = st === 2;
      cb.indeterminate = st === 1;
      if (k.startsWith("i|")) {
        tot++;
        if (st === 2) ns++;
      }
      const c = box.querySelector(`[data-c="${CSS.escape(k)}"]`);
      if (c) {
        const n = t.items.filter((x) => keys.has(`${G.param}|i|${x.id}`)).length;
        c.textContent = items ? `${n} / ${t.items.length}` : `${t.items.length}`;
      }
    });
    const el = $("#tpcount");
    if (el)
      el.textContent = items
        ? `${ns} of ${tot} shown selected for this parameter type`
        : "Each ticked group becomes ONE parameter (all its items move together).";
  }
  async function launch() {
    const err = $("#terr");
    err.textContent = "";
    const pct = +$("#tpct").value;
    if (F.list.length < 2) {
      err.textContent = "Choose at least 2 parameters.";
      return;
    }
    if (!(pct >= 5 && pct <= 50)) {
      err.textContent = "The variation must be between 5 and 50 %.";
      return;
    }
    const body = {
      mode: F.mode,
      year: F.mode === "snapshot" ? +$("#tyearsel").value : 2030,
      entries: F.list.map((e) => e.spec),
      pct,
      limit_min: +$("#tlim").value || 5,
      name: $("#tname").value,
      scenario: esqcBase.get(F.mode),
      layer: LAYER.name || null,
    };
    $("#trun").disabled = true;
    try {
      const r = await fetch("/tornado", { method: "POST", body: JSON.stringify(body) }),
        j = await r.json();
      if (!r.ok) {
        err.textContent = j.error || "The server refused this analysis.";
        return;
      }
      location.hash = "#/tornado/" + j.id;
    } catch (e) {
      err.textContent = "The server cannot be reached.";
    } finally {
      const b = $("#trun");
      if (b) b.disabled = false;
    }
  }

  let listTimer = null;
  async function renderList() {
    const box = $("#tlist");
    if (!box) return;
    let L = [];
    try {
      L = await (await fetch("/tornados")).json();
    } catch (e) {}
    clearTimeout(listTimer);
    if (L.some((j) => ["queued", "running"].includes(j.status)))
      listTimer = setTimeout(() => {
        if ((location.hash || "") === "#/tornado") renderList();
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
    box.innerHTML = `<section class="card" style="margin-top:16px"><h3 style="font-size:15.5px;margin-bottom:8px">Previous tornado analyses</h3><table class="h"><thead><tr><th>Analysis</th><th>Mode</th><th>Runs</th><th>Status</th><th>Date</th><th></th></tr></thead><tbody>${L.map((j) => `<tr class="click" data-id="${j.id}"><td><b>${esc(j.name || j.params.what)}</b></td><td>${j.mode === "pathway" ? "Pathway" : "Snapshot " + j.year}</td><td>${j.n_done} / ${j.params.steps.length}${["queued", "running"].includes(j.status) ? `<div class="note">${esc(j.message || "")}</div>` : ""}</td><td>${st(j)}</td><td>${fmtDate(j.created)}</td><td>${["done", "error", "cancelled"].includes(j.status) ? `<button class="link del" data-d="${j.id}">Delete</button>` : ""}</td></tr>`).join("")}</tbody></table></section>`;
    $$("#tlist tr.click").forEach(
      (r) =>
        (r.onclick = (e) => {
          if (e.target.closest(".del")) return;
          location.hash = "#/tornado/" + r.dataset.id;
        })
    );
    $$("#tlist .del").forEach(
      (b) =>
        (b.onclick = async (e) => {
          e.stopPropagation();
          if (!(await askConfirm("Delete this analysis? This cannot be undone.", "Delete", true))) return;
          await fetch("/delete/" + b.dataset.d, { method: "POST" });
          renderList();
        })
    );
  }

  const steps = (j) => (j.result && j.result.steps) || j.steps_done || [];
  const okS = (s) => s.status !== "failed" && s.cost != null;
  async function showJob(id) {
    const body = $("#tbody");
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
        if (cur !== id || !location.hash.startsWith("#/tornado/")) {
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

  /* one row per parameter: change of the cost and of the emissions when the parameter goes down and up */
  function rows(S, u) {
    const m = {};
    S.filter(okS).forEach((s) => {
      const b = s.base;
      if (!b || !s.id) return;
      const o = m[s.id] || (m[s.id] = { id: s.id, label: s.label });
      o[s.side] = {
        cost: 100 * (s.cost / b.cost - 1),
        gwp: b.gwp ? 100 * (s.gwp / b.gwp - 1) : 0,
        dcost: (s.cost - b.cost) / u.cost,
        dgwp: (s.gwp - b.gwp) / u.gwp,
      };
    });
    return Object.values(m);
  }
  function draw(j) {
    const body = $("#tbody"),
      S = steps(j),
      p = j.params,
      n = p.steps.length,
      done = S.length,
      run = ["queued", "running"].includes(j.status);
    const pz = j.status === "paused",
      key = [j.status, done, j.message, j.pause_requested, F.metric, document.documentElement.dataset.theme || ""].join(
        "|"
      );
    if (key === shown) return;
    shown = key;
    const u = U[j.mode],
      pct = p.pct,
      R = rows(S, u),
      M = F.metric,
      fail = S.filter((s) => !okS(s)).length;
    const head = `<section class="card" style="margin-top:16px"><div class="srow" style="margin-top:0"><div><h3 style="font-size:17px">${esc(j.name || p.what)}</h3><div class="note">${esc(p.what)} &middot; ${j.mode === "pathway" ? "Pathway 2020-2050" : "Snapshot " + j.year}</div></div><span class="sp" style="flex:1"></span><a href="#/tornado" class="ghost sm">New tornado analysis</a>${j.status === "done" ? `<a class="ghost sm" href="/export/${j.id}.xlsx" download>Export to Excel</a>` : ""}${run && j.status === "running" ? `<button class="ghost sm" id="tpause"${j.pause_requested ? " disabled" : ""}>${j.pause_requested ? "Pausing..." : "Pause"}</button>` : ""}${pz ? '<button class="primary sm" id="tresume">Resume</button>' : ""}${run || pz ? '<button class="ghost sm" id="tstop">Stop</button>' : ""}</div>${p.scenario ? `<div class="note" style="margin-top:8px"><b>Starting scenario:</b> ${p.scenario.descs.map(esc).join(" &middot; ")}. Percentages are relative to this scenario.</div>` : ""}${pz ? `<div class="sbar"><i style="width:${Math.round((100 * done) / n)}%"></i></div><div class="note">Paused with ${done} of ${n} runs finished. Resume continues where it stopped, even after the server has been restarted.</div>` : ""}
   ${run ? `<div class="sbar"><i style="width:${Math.round((100 * done) / n)}%"></i></div><div class="note">${done} of ${n} runs done. ${esc(j.message || "")}</div>` : ""}
   ${j.status === "error" ? `<div class="note" style="color:var(--bad)">${esc(j.error || "The analysis failed.")}</div>` : ""}${fail ? `<div class="note" style="color:var(--bad)">${fail} run(s) failed (infeasible or no solution in time): the parameter is missing or shown on one side only.</div>` : ""}</section>`;
    if (!R.length) {
      body.innerHTML =
        head +
        '<section class="card" style="margin-top:16px"><div class="note">The first results appear when a pair of runs has finished.</div></section>';
      bindStop(j);
      return;
    }
    const key2 = (r) => Math.max(...["low", "high"].map((k) => (r[k] ? Math.abs(r[k][M]) : 0)));
    const still = (r) => ["cost", "gwp"].every((m) => ["low", "high"].every((k) => !r[k] || Math.abs(r[k][m]) < NOISE)),
      mono = (r) => /^(Price|Investment cost|Maintenance cost)/.test(r.label),
      bad = (r, k) => {
        const v = r[k] && r[k][M];
        if (v == null) return false;
        return Math.abs(v) < NOISE || (M === "cost" && mono(r) && (k === "low" ? v > 0 : v < 0));
      },
      nm = (k) => (k === "low" ? "-" : "+") + pct + " %";
    R.sort((a, b) => key2(b) - key2(a));
    const TOP = 40,
      RC = F.all ? R : R.slice(0, TOP),
      L = RC.slice().reverse(),
      ys = L.map((r) => r.label),
      unit = M === "cost" ? u.costU : u.gwpU;
    body.innerHTML =
      head +
      `<section class="card" style="margin-top:16px"><div class="srow" style="margin-top:0"><div><h4 style="font-size:15px;margin:0">Effect on the ${M === "cost" ? (j.mode === "pathway" ? "cumulated transition cost" : "annual system cost") : j.mode === "pathway" ? "cumulated emissions" : "emissions"}</h4><div class="note">Change relative to the reference scenario when the parameter goes down (blue) or up (orange) by ${pct} %. Sorted by the largest effect. Grey bars: effect below ${NOISE} %, or in a direction a cost cannot take (a higher price or investment cost cannot lower the total cost): the solver tolerance produces these by itself.</div></div><span class="sp" style="flex:1"></span><div class="seg" id="tmet"><button data-v="cost" class="${M === "cost" ? "on" : ""}">Cost</button><button data-v="gwp" class="${M === "gwp" ? "on" : ""}">Emissions</button></div></div>
   ${R.length > TOP ? `<div class="srow" style="margin:8px 0;align-items:center;gap:12px"><div class="note" style="margin:0">${F.all ? `All ${R.length} parameters are shown.` : `The ${TOP} parameters with the largest effect are shown (of ${R.length}). The table below lists all of them.`}</div><button class="ghost sm" id="tall">${F.all ? `Show only the ${TOP} largest` : `Show all ${R.length}`}</button></div>` : ""}
   <div id="t_chart" style="min-height:${Math.max(300, 100 + RC.length * 44)}px"></div></section>
   <section class="card" style="margin-top:16px"><h4 style="font-size:15px;margin:0 0 6px">Numbers</h4><div class="stable"><table class="s"><thead><tr><th>Parameter</th><th class="n">-${pct} %, cost</th><th class="n">+${pct} %, cost</th><th class="n">-${pct} %, emissions</th><th class="n">+${pct} %, emissions</th></tr></thead><tbody>${R.map((r) => `<tr${still(r) ? ' style="opacity:.5"' : ""}><td>${esc(r.label)}${still(r) ? ' <span class="note">(below solver noise)</span>' : ""}</td>${["cost", "gwp"].map((m) => ["low", "high"].map((k) => `<td class="n">${r[k] ? (r[k][m] > 0 ? "+" : "") + num(r[k][m], 2) + " %" : ""}</td>`).join("")).join("")}</tr>`).join("")}</tbody></table></div>
   <div class="srow"><button class="ghost sm" id="tcsv">Download CSV (Excel)</button></div></section>`;
    const tr = ["low", "high"]
      .map((k) => ({
        type: "bar",
        orientation: "h",
        name: nm(k),
        showlegend: false,
        y: ys,
        x: L.map((r) => (r[k] ? r[k][M] : null)),
        marker: { color: L.map((r) => (bad(r, k) ? GREY[k] : COLORS[k])) },
        customdata: L.map((r) => (r[k] ? r[k]["d" + M] : null)),
        hovertemplate: "%{x:+.3f} % (%{customdata:+.4f} " + unit + ")<extra>" + nm(k) + "</extra>",
      }))
      .concat(
        ["low", "high"].map((k) => ({
          type: "bar",
          orientation: "h",
          name: nm(k),
          y: [null],
          x: [null],
          marker: { color: COLORS[k] },
          hoverinfo: "skip",
        }))
      );
    const ink = cssv("--ink2"),
      line = cssv("--line"),
      el = document.getElementById("t_chart");
    if (el && window.Plotly)
      Plotly.react(
        el,
        tr,
        {
          barmode: "group",
          bargap: 0.25,
          paper_bgcolor: "rgba(0,0,0,0)",
          plot_bgcolor: "rgba(0,0,0,0)",
          font: { color: ink, size: 12.5 },
          margin: { l: 300, r: 16, t: 44, b: 64 },
          legend: { orientation: "h", x: 0, y: 1, yanchor: "bottom" },
          xaxis: {
            title: { text: "Change relative to the reference (%)", standoff: 12 },
            side: "bottom",
            gridcolor: line,
            zerolinecolor: ink,
            zerolinewidth: 1.5,
          },
          yaxis: { automargin: true, gridcolor: line },
        },
        { responsive: true, displaylogo: false }
      );
    $$("#tmet button").forEach(
      (b) =>
        (b.onclick = () => {
          F.metric = b.dataset.v;
          draw(j);
        })
    );
    const ta = $("#tall");
    if (ta)
      ta.onclick = () => {
        F.all = !F.all;
        shown = "";
        draw(j);
      };
    $("#tcsv").onclick = () => {
      const q = (v) => {
          const t = String(v);
          return /[";\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
        },
        f = (v) => (v == null ? "" : String(v).replace(".", ","));
      const L2 = [["parameter", "variation_pct", "cost_change_pct", "emissions_change_pct"].join(";")];
      R.forEach((r) =>
        ["low", "high"].forEach((k) => {
          if (r[k]) L2.push([q(r.label), k === "low" ? -pct : pct, f(r[k].cost), f(r[k].gwp)].join(";"));
        })
      );
      const a = document.createElement("a");
      a.href = URL.createObjectURL(
        new Blob([String.fromCharCode(0xfeff) + L2.join(String.fromCharCode(13, 10))], {
          type: "text/csv;charset=utf-8",
        })
      );
      a.download = "tornado.csv";
      a.click();
    };
    bindStop(j);
  }
  function bindStop(j) {
    const pa = $("#tpause");
    if (pa)
      pa.onclick = async () => {
        pa.disabled = true;
        pa.textContent = "Pausing...";
        await fetch("/pause/" + j.id, { method: "POST" });
      };
    const re = $("#tresume");
    if (re)
      re.onclick = async () => {
        re.disabled = true;
        await fetch("/resume/" + j.id, { method: "POST" });
        shown = "";
        showJob(j.id);
      };
    const b = $("#tstop");
    if (b)
      b.onclick = async () => {
        b.disabled = true;
        await fetch("/cancel/" + j.id, { method: "POST" });
      };
  }

  window.tornadoRoute = async function (id) {
    frame();
    await ensure();
    if (id) {
      showJob(id);
      return;
    }
    cur = null;
    clearInterval(timer);
    $("#tbody").innerHTML = "";
    renderForm();
    renderList();
  };
})();
