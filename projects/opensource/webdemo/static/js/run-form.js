/* ---------- launch page: calculation ---------- */
let mode = "snapshot";
function setMode(m) {
  mode = m;
  $$("#modecards .mc").forEach((b) => {
    b.classList.toggle("on", b.dataset.v === m);
    b.setAttribute("aria-checked", b.dataset.v === m);
  });
  const p = m === "pathway";
  $("#tabtrans").style.display = p ? "" : "none";
  $("#subyear").style.display = p ? "none" : "";
  $("#sublimit").style.display = p ? "" : "none";
  $("#yearsbox").style.display = p ? "" : "none";
  if (typeof systemUI === "function" && SYSTABS.includes(block)) systemUI();
  if (typeof flowsUI === "function" && block === "flows") flowsUI();
  $("#budgetbox").style.display = p ? "" : "none";
  $("#capyearsbox").style.display = p ? "" : "none";
  $("#capnone").style.display = p ? "" : "none";
  $("#capnote").textContent = p
    ? "Default data: a cap of 37,816 kt CO2-eq per year in 2035, 2040 and 2045 and a cap of 0 (net zero) in 2050. A cap you add for a year replaces the default one."
    : "There is no emission cap by default. The cap applies to the emissions of the selected year.";
  if (!p && typeof renderChanges === "function") {
    const lost = budget || caps.some((c) => c.op === "none") || Object.keys(trans).length;
    trans = {};
    syncTrans();
    if (block === "transition") showTab("costs");
    budget = "";
    setBudgetSeg("");
    caps = caps
      .filter((c) => c.op !== "none")
      .map((c) => ({ ...c, years: null, desc: capDesc({ ...c, years: null }) }));
    if (capOp === "none") {
      capOp = "set";
      $$("#capopseg button").forEach((b) => b.classList.toggle("on", b.dataset.v === "set"));
      capUnit();
    }
    if (lost) toast("Pathway-only emission settings were removed.");
  }
  if (!p && typeof demands !== "undefined")
    demands = demands
      .filter((c) => c.years === null || c.years.includes(+$("#year").value))
      .map((c) => ({ ...c, years: null, desc: c.desc.replace(/ \([0-9, ]+\)$/, "") }));
  if (typeof demandUI === "function" && block === "demand") demandUI();
  if (typeof renderChanges === "function") renderChanges();
  if (typeof updateRef === "function") updateRef(true);
  if (typeof layerNote === "function") layerNote(); // the reference of the layer may be computed for one calculation and not the other
}
$$("#modecards .mc").forEach((b) => (b.onclick = () => setMode(b.dataset.v)));
$("#year").onchange = () => {
  renderChanges();
  if (typeof demandUI === "function" && $("#pane-demand").style.display !== "none") demandUI();
  if (typeof updateRef === "function") updateRef(true);
};
$("#limit").oninput = () => {
  $("#o_limit").textContent = $("#limit").value + " min";
  if (typeof renderChanges === "function") renderChanges();
};

/* ---------- launch page: scenario builder ---------- */
const PARAMS = {},
  HINTS = {}; // from the schema (schema.py): one entry per parameter offered in the forms
SCHEMA.params.forEach((p) => {
  if (p.applies === "system") return; // the settings of the whole model (system.js)
  const b = (PARAMS[p.tab] = PARAMS[p.tab] || { tech: [], res: [] });
  b[p.applies].push([p.name, p.title, p.unit, p.op, p.ops || ["mult", "set"], p.vmin ?? 0, p.vmax ?? 1e7]);
  HINTS[p.name] = p.hint;
});
const PRESETS = [
  ["Gas price x1.5", { param: "c_op", scope: "item", target: "NG_EHP", op: "mult", value: 1.5 }],
  ["Onshore wind 30 % cheaper", { param: "c_inv", scope: "item", target: "WIND_ONSHORE", op: "mult", value: 0.7 }],
  ["Rooftop PV 30 % cheaper", { param: "c_inv", scope: "item", target: "PV_ROOF", op: "mult", value: 0.7 }],
  ["No nuclear", { param: "f_max", scope: "item", target: "NUCLEAR", op: "set", value: 0 }],
];
const YEARS = SCHEMA.years,
  FUTURE = SCHEMA.future; // 2020 and 2025 are historical: they cannot be changed in a pathway
let NAMES = {};
const labelOf = (id) => (NAMES[id] && NAMES[id].label) || id;
let CAT = null,
  block = "costs",
  kind = "tech",
  op = "mult",
  changes = [],
  selYears = new Set(FUTURE),
  flash = -1;
let budget = "",
  caps = [],
  capOp = "set",
  capYears = new Set([2050]),
  trans = {},
  demands = [],
  DEM = null,
  dYears = new Set(FUTURE);
/* ---- transition parameters of the pathway: pace of renovation and spending per 5-year phase ---- */
/* The scenario being built is held in five variables, declared above: `changes` (costs, limits, technical, flows, system: one entry each),
   `caps` and `budget` (emissions), `trans` (transition), `demands`. Everything that has to treat them together goes through these functions:
   scenarioReset() here, renderChanges() (the box), runBody() and applyScenario() (the request and the scenario file), jobDescs() (a past run). */
function scenarioReset() {
  demands = [];
  changes = [];
  caps = [];
  budget = "";
  trans = {};
  syncTrans();
  setBudgetSeg("");
}
const TR = SCHEMA.transition.map((t) => {
  const pct = t.unit === "pct";
  return [
    t.name,
    t.title,
    t.help,
    t.unit,
    pct ? Math.round(t.min * 1000) / 10 : t.min,
    pct ? Math.round(t.max * 1000) / 10 : t.max,
  ];
});
const trInfo = (k) => TR.find((t) => t[0] === k);
const trRef = (k) => (REF && REF.transition ? REF.transition[k] : undefined);
function trDesc(k, v) {
  const t = trInfo(k);
  return t[3] === "pct"
    ? `${t[1]}: ${Math.round(v * 10000) / 100} % per phase`
    : `${t[1]}: ${v.toLocaleString("en-US")} ${t[3]}`;
}
function buildTransition() {
  $("#pane-transition").innerHTML =
    '<p class="hint" style="margin-bottom:6px">These parameters set how fast the system can change during the transition (pathway only). Leave a field empty to keep the reference value. Above 100 %, a limit stops binding: swapping a technology counts twice in these limits.</p>' +
    TR.map(
      ([k, name, desc, unit]) =>
        `<div class="trow"><div><b>${name}</b><div class="note">${desc}</div></div><div class="tctl"><div class="tref" id="tref-${k}"></div><div class="tinp"><input type="number" id="ti-${k}" step="any" min="0" placeholder="reference" aria-label="${name}"><span class="note">${unit === "pct" ? "%" : unit}</span></div><div class="terr" id="te-${k}"></div></div></div>`
    ).join("");
  TR.forEach(([k]) => {
    $("#ti-" + k).oninput = () => onTrans(k);
  });
  showTransRefs();
}
function showTransRefs() {
  TR.forEach(([k, , , unit]) => {
    const r = trRef(k),
      el = $("#tref-" + k);
    if (!el) return;
    el.innerHTML =
      k === "max_inv_phase"
        ? "Reference: <b>no limit</b>"
        : r !== undefined
          ? `Reference: <b>${Math.round(r * 10000) / 100} %</b>`
          : "";
  });
}
function onTrans(k) {
  const [, , , unit, lo, hi] = trInfo(k),
    inp = $("#ti-" + k),
    err = $("#te-" + k),
    raw = inp.value.trim();
  err.textContent = "";
  err.classList.remove("warn");
  if (raw === "") {
    delete trans[k];
    renderChanges();
    return;
  }
  const x = parseFloat(raw);
  if (!(x >= 0)) {
    err.textContent = "Enter a number of 0 or more.";
    delete trans[k];
    renderChanges();
    return;
  }
  const v = unit === "pct" ? x / 100 : x;
  if (unit === "pct" && (x < lo || x > hi)) {
    err.textContent =
      k === "max_share_cost_phase"
        ? "Between 16.7 % and 100 %: a smaller share cannot cover the total cost."
        : `Between ${lo} % and ${hi} %.`;
    delete trans[k];
    renderChanges();
    return;
  }
  const r = trRef(k);
  if (r !== undefined && Math.abs(v - r) < 1e-9) {
    delete trans[k];
    renderChanges();
    return;
  } // same as the reference: nothing to change
  if (unit === "pct" && r && v < r * 0.5 && k !== "max_share_cost_phase") {
    err.classList.add("warn");
    err.textContent = "Much tighter than the reference: the transition may become infeasible.";
  }
  trans[k] = v;
  renderChanges();
}
function syncTrans() {
  TR.forEach(([k, , , unit]) => {
    const i = $("#ti-" + k);
    if (!i) return;
    const v = trans[k];
    i.value = v === undefined ? "" : String(unit === "pct" ? Math.round(v * 10000) / 100 : v);
    $("#te-" + k).textContent = "";
  });
}
const seg = (id, f) =>
  $$("#" + id + " button").forEach(
    (b) =>
      (b.onclick = () => {
        $$("#" + id + " button").forEach((x) => x.classList.toggle("on", x === b));
        f(b.dataset.v);
      })
  );
const pool = () => (kind === "tech" ? CAT.technologies : CAT.resources);
const opt = (v, t) => `<option value="${esc(v)}">${esc(t)}</option>`;
const curParam = () => ((PARAMS[block] || {})[kind] || []).find((p) => p[0] === $("#b-param").value);
function fillParam() {
  $("#b-param").innerHTML = ((PARAMS[block] || {})[kind] || []).map((p) => opt(p[0], `${p[1]} (${p[0]})`)) /* a native list cannot be italic: the name in the model follows in brackets */.join("");
  onParam();
}
let selMonths = new Set(MONTH_NAMES.map((_, i) => i + 1));
/* a parameter with one value per month (a resource price) can be changed in some months only; "c_op" when the server is older than the page */
const isMonthly = (name) => ((SCHEMA.params || []).find((x) => x.name === name) || {}).monthly || name === "c_op";
function monthsUI() {
  const on = isMonthly($("#b-param").value);
  $("#monthsbox").style.display = on ? "" : "none";
  selMonths = new Set(MONTH_NAMES.map((_, i) => i + 1));
  $("#b-months").innerHTML = MONTH_NAMES.map((m, i) => `<button class="chip sel" data-m="${i + 1}">${m}</button>`).join("");
  $$("#b-months button").forEach(
    (b) =>
      (b.onclick = () => {
        const m = +b.dataset.m;
        selMonths.has(m) ? selMonths.delete(m) : selMonths.add(m);
        b.classList.toggle("sel", selMonths.has(m));
        updateRef(true);
      })
  );
}
function onParam() {
  const p = curParam();
  if (!p) return; // nothing to change for this kind in this tab
  monthsUI();
  $$("#opseg button").forEach((b) => (b.disabled = !p[4].includes(b.dataset.v))); // some parameters only make sense as a value to set
  setOp(p[3]);
  $("#b-hint").textContent = HINTS[p[0]] || "";
}
function setOp(o) {
  op = o;
  $$("#opseg button").forEach((b) => b.classList.toggle("on", b.dataset.v === o));
  $("#b-val").value = o === "mult" ? 1 : 0;
  $("#b-val").placeholder = "";
  $("#b-val").step = o === "mult" ? 0.05 : "any";
  const cp = curParam(),
    hi = o === "mult" ? 10 : cp[6],
    lo = o === "mult" ? 0 : cp[5];
  clampField($("#b-val"), lo, hi, (m) => ($("#b-err").textContent = m));
  $("#b-unit").textContent =
    o === "mult"
      ? curParam()[0].startsWith("use_")
        ? "x the quantity used in the reference run"
        : "x the current value"
      : unitFor(curParam()[2], singleItem());
  preview();
  updateRef(true);
}
function preview() {
  const p = curParam();
  if (!p) return;
  if ($("#b-err")) $("#b-err").textContent = "";
  if (op === "set") $("#b-unit").textContent = unitFor(p[2], singleItem()); // the unit follows the technology chosen
  const v = parseFloat($("#b-val").value);
  let t = "";
  if (v >= 0) {
    if (op === "mult") {
      const rel = p[0].startsWith("use_") ? "the quantity used in the reference run" : "the current value";
      t =
        Math.abs(v - 1) < 1e-9
          ? "No change compared with " + rel + "."
          : v < 1
            ? `${Math.round((1 - v) * 100)} % lower than ${rel}.`
            : `${Math.round((v - 1) * 100)} % higher than ${rel}.`;
    } else t = v === 0 ? "Set to 0: removes it or forbids it." : `Set to ${v.toLocaleString("en-US")} ${unitFor(p[2], singleItem())}.`;
  }
  const r = refSingle();
  if (v >= 0 && op === "mult" && r != null && r !== undefined && isFinite(r) && r > 0)
    t += ` (${fmt(r)} → ${fmt(r * v)} ${unitFor(p[2], singleItem())})`;
  $("#b-prev").textContent = t;
  addState(v);
}
/* "Add to scenario" is offered once an item is chosen and the new value changes something */
function addState(v) {
  const b = $("#b-add");
  if (!b) return;
  const none = !$("#b-item").value,
    same = op === "mult" && Math.abs(v - 1) < 1e-9;
  b.disabled = none || same;
  b.title = none ? "Choose a technology or resource first" : same ? "A multiplier of 1 changes nothing: change the value first" : "";
}
/* ---- reference values (standard data, and use in the reference run) ---- */
let REF = null;
const fmt = (v) =>
  Math.abs(v) >= 100
    ? Math.round(v).toLocaleString("en-US")
    : Number(v.toPrecision(3)).toLocaleString("en-US", { maximumFractionDigits: 6 });
function refYears() {
  return mode === "snapshot" ? [+$("#year").value] : [...selYears].sort();
}
function refFor(param, item, y) {
  if (!REF) return undefined;
  if (param.startsWith("use_")) {
    const u = mode === "snapshot" ? REF.use[y] : (REF.use.pathway || {})[y];
    return u ? u[item] || 0 : undefined;
  }
  const lv = layerRef(param, item, y);
  if (lv !== undefined) return lv; // the value of the reference layer
  const d = refTable(REF, mode)[y];
  if (!d) return undefined;
  const t = d[param];
  if (t && item in t) return t[item];
  return REF.defaults[param];
}
/* the value of the active reference layer for this parameter, item and year (undefined when the layer does not change it) */
function layerRef(param, item, y) {
  if (!LAYER.cells.size) return undefined;
  if (isMonthly(param)) {
    if (![1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].some((m) => layerGet(param, [`YEAR_${y}`, item, m]) !== undefined)) return undefined;
    const a = monthlyRef(param, item, y);
    return a ? a.reduce((s, v) => s + v, 0) / 12 : undefined;
  }
  return layerGet(param, [`YEAR_${y}`, item]);
}
/* the 12 monthly reference values of a resource price for one year (absent when the reference list was built before they were kept) */
function monthlyRef(param, item, y) {
  const d = REF && refTable(REF, mode)[y],
    t = d && d.monthly && d.monthly[param];
  if (!(t && t[item] && !t[item].includes(null))) return null;
  return t[item].map((v, i) => {
    const lv = layerGet(param, [`YEAR_${y}`, item, i + 1]); // a month of the reference layer
    return lv === undefined ? v : lv;
  });
}
const singleItem = () => {
  const it = $("#b-item").value;
  return it && it !== "*" ? it : null;
};
function refList() {
  if (!PARAMS[block]) return null;
  const it = singleItem(),
    p = CAT && curParam();
  if (!it || !p || !REF) return null;
  return refYears().map((y) => [y, refFor(p[0], it, y)]);
}
function refSingle() {
  const L = refList();
  if (!L || !L.length || L.some((x) => x[1] === undefined)) return undefined;
  return L.every((x) => x[1] === L[0][1]) ? L[0][1] : undefined;
}
function updateRef(prefill) {
  const el = $("#b-ref");
  if (!el || !CAT || !PARAMS[block]) return;
  const L = refList(),
    p = curParam();
  if (!L) {
    el.textContent = REF && !singleItem() ? "Pick one item to see its reference value." : "";
    return preview();
  }
  if (L.some((x) => x[1] === undefined)) {
    el.textContent = "Reference value not available yet: it is recorded once a reference run has been computed.";
    return preview();
  }
  const f = (v) => (v === null ? "no limit" : fmt(v) + " " + unitFor(p[2], singleItem()));
  const ms = isMonthly(p[0]) && selMonths.size && selMonths.size < 12 ? [...selMonths].sort((a, b) => a - b) : null;
  if (ms && monthlyRef(p[0], singleItem(), L[0][0])) {
    // some months only: the reference of each of those months (their range when there are many), year by year
    const line = (y) => {
      const a = monthlyRef(p[0], singleItem(), y);
      if (!a) return null;
      const v = ms.map((m) => a[m - 1]);
      return ms.length <= 3 ? ms.map((m, i) => `${MONTH_NAMES[m - 1]} <b>${f(v[i])}</b>`).join(", ") : `<b>${f(Math.min(...v))}</b> to <b>${f(Math.max(...v))}</b>`;
    };
    const rows = L.map((x) => [x[0], line(x[0])]);
    el.innerHTML = rows.every((r) => r[1] === rows[0][1]) ? `Reference value: ${rows[0][1]}` : `Reference value by year: ${rows.map((r) => `${r[0]}: ${r[1]}`).join(" &middot; ")}`;
    if (prefill && op === "set") {
      const a = monthlyRef(p[0], singleItem(), L[L.length - 1][0]);
      if (a) $("#b-val").value = String(Number((ms.reduce((s, m) => s + a[m - 1], 0) / ms.length).toPrecision(6)));
    }
    return preview();
  }
  const vals = L.map((x) => x[1]),
    same = vals.every((v) => v === vals[0]);
  el.innerHTML = same
    ? `Reference value: <b>${f(vals[0])}</b>`
    : `Reference value by year: ${L.map((x) => `${x[0]}: <b>${f(x[1])}</b>`).join(" &middot; ")}`;
  const last = vals[vals.length - 1];
  if (prefill && op === "set") {
    // no limit in the reference: leave the field empty (a 0 here would forbid the technology), the user types the limit
    $("#b-val").value = last === null ? "" : String(Number(last.toPrecision(6)));
    $("#b-val").placeholder = last === null ? "no limit" : "";
  }
  preview();
}
fetch("/refvalues")
  .then((r) => r.json())
  .then((r) => {
    REF = r;
    updateRef(true);
    showTransRefs();
    budgetUI();
  })
  .catch(() => {});
const BPICK = catalogPicker({
  ids: { q: "b-search", group: "b-group", sub: "b-sub", count: "b-count", item: "b-item" },
  pool: () => pool(),
  allOption: true,
  after: () => updateRef(true),
});
const fillGroup = BPICK.groups; // called when the kind of item or the parameter changes
function target() {
  const it = $("#b-item").value;
  if (!it) return null;
  if (it !== "*") return { scope: "item", target: it, where: labelOf(it) };
  const g = $("#b-group").value,
    s = $("#b-sub").value,
    n = pool().filter((x) => x.group === g && x.sub === s).length;
  return { scope: "sub", group: g, sub: s, where: `all ${s} (${n})` };
}
function describe(c) {
  if (c.scope === "system") return sysDesc(c);
  const p = Object.values(PARAMS)
    .flatMap((b) => Object.values(b))
    .flat()
    .find((x) => x[0] === c.param);
  return (
    `${p[1]}${c.flow ? " in " + c.flow : ""} of ${c.where}: ${c.op === "mult" ? "x" + c.value + (c.param.startsWith("use_") ? " of the reference use" : "") : "set to " + c.value + " " + unitFor(p[2], c.scope === "item" ? c.target : null)}` +
    (c.years ? ` (${c.years.join(", ")})` : "") +
    (c.months ? ` in ${c.months.map((m) => MONTH_NAMES[m - 1]).join(", ")}` : "")
  );
}
/* ---- guard rails: catch the obvious mistakes before a 10 minute run ---- */
function showErr(list) {
  $("#b-err").innerHTML = list.map(esc).join("<br>");
}
/* the technologies / resources a change applies to */
function itemsOf(c) {
  if (c.scope === "item") return [c.target];
  return CAT.technologies // the parameters in conflict are all about technologies
    .filter((x) => x.group === c.group && (c.scope === "group" || x.sub === c.sub))
    .map((x) => x.id);
}
/* two parameters that limit the same thing (max production and max share): only one of them per technology and year */
function conflictOf(c) {
  const pair = (SCHEMA.conflicts || []).find((p) => p.includes(c.param)); // absent when the server is older than the page: no check
  if (!pair) return null;
  const other = pair.find((x) => x !== c.param),
    yrs = (x) => x.years || FUTURE,
    mine = new Set(itemsOf(c));
  for (const x of changes) {
    if (x.param !== other) continue;
    const it = itemsOf(x).find((i) => mine.has(i));
    if (it && yrs(x).some((y) => yrs(c).includes(y)))
      return `${labelOf(it)} already has a change of "${paramTitle(other).toLowerCase()}". It and "${paramTitle(c.param).toLowerCase()}" both limit the production of the technology: use only one of them (remove the other from your scenario first).`;
  }
  return null;
}
/* a minimum share / production on a technology whose maximum capacity is 0 cannot be met by it: the model then shuts down the whole sector to satisfy it */
function forcedZero(c) {
  if (!["fmin_perc", "out_min"].includes(c.param) || c.op !== "set" || !(c.value > 0) || !REF) return null;
  const yrs = c.years || (mode === "pathway" ? FUTURE : [+$("#year").value]);
  for (const it of itemsOf(c))
    for (const y of yrs) {
      const raisedByUser = changes.some(
        (x) => x.param === "f_max" && x.op === "set" && x.value > 0 && itemsOf(x).includes(it) && (x.years || FUTURE).includes(y)
      );
      if (!raisedByUser && refFor("f_max", it, y) === 0)
        return `${labelOf(it)} cannot produce in ${y}: its maximum capacity is 0 in the reference. A minimum on it cannot be met, so the model would shut down every technology of its sector instead. Raise its maximum capacity first (Limits tab), or choose another technology.`;
    }
  return null;
}
const paramTitle = (n) => (SCHEMA.params.find((p) => p.name === n) || { title: n }).title;
function check(c) {
  const errs = [],
    warns = [];
  const vm = c.scope === "item" && /^(.+)_(SD|MD|LD|ELD)$/.exec(c.target || "");
  if (vm && NAMES[vm[1]] && ["c_inv", "c_maint", "c_p", "ref_size"].includes(c.param))
    errs.push(`This cost is defined once for the whole vehicle: choose ${labelOf(vm[1])} instead of its distance variant.`);
  const cf = conflictOf(c);
  if (cf) errs.push(cf);
  const fz = forcedZero(c);
  if (fz) errs.push(fz);
  if (errs.length) return { errs, warns };
  if (!REF || c.scope !== "item" || c.op !== "set") return { errs, warns };
  const yrs = c.years || (mode === "pathway" ? FUTURE : [+$("#year").value]),
    name = labelOf(c.target);
  const mine = (p, y) => {
    const o = changes.find(
      (x) =>
        x.param === p &&
        x.scope === "item" &&
        x.target === c.target &&
        x.op === "set" &&
        (x.years || (mode === "pathway" ? FUTURE : [+$("#year").value])).includes(y)
    );
    return o ? o.value : undefined;
  };
  const lim = (p, y) => {
    const v = refFor(p, c.target, y);
    return v === undefined ? undefined : v;
  };
  for (const y of yrs) {
    const v = c.value;
    if (c.param === "f_max") {
      const lo = Math.max(mine("f_min", y) ?? 0, lim("f_min", y) || 0);
      if (v < lo - 1e-9) {
        errs.push(`${name}, ${y}: the maximum capacity (${fmt(v)} GW) is below the minimum capacity (${fmt(lo)} GW).`);
        break;
      }
      if (mode === "pathway" && !warns.length) {
        const ex = lim("f_max", 2025);
        if (ex != null && v < ex - 1e-9)
          warns.push(
            `In ${y}, ${name} is limited to ${fmt(v)} GW but ${fmt(ex)} GW are installed in 2025. This can only work if those units reach the end of their lifetime first.`
          );
      }
    }
    if (c.param === "f_min") {
      const hi = Math.min(mine("f_max", y) ?? Infinity, lim("f_max", y) ?? Infinity);
      if (v > hi + 1e-9) {
        errs.push(`${name}, ${y}: the minimum capacity (${fmt(v)} GW) is above the maximum capacity (${fmt(hi)} GW).`);
        break;
      }
    }
    if (c.param === "out_max") {
      const lo = Math.max(mine("out_min", y) ?? 0, lim("out_min", y) || 0);
      if (v < lo - 1e-9) {
        errs.push(
          `${name}, ${y}: the maximum production (${fmt(v)} GWh) is below the minimum production (${fmt(lo)} GWh).`
        );
        break;
      }
    }
    if (c.param === "out_min") {
      const hi = Math.min(mine("out_max", y) ?? Infinity, lim("out_max", y) ?? Infinity);
      if (v > hi + 1e-9) {
        errs.push(
          `${name}, ${y}: the minimum production (${fmt(v)} GWh) is above the maximum production (${fmt(hi)} GWh).`
        );
        break;
      }
    }
    if (c.param === "use_min") {
      const hi = mine("use_max", y);
      if (hi !== undefined && v > hi + 1e-9) {
        errs.push(`${name}, ${y}: the minimum use (${fmt(v)} GWh) is above your maximum use (${fmt(hi)} GWh).`);
        break;
      }
    }
    if (c.param === "use_max") {
      const lo = mine("use_min", y);
      if (lo !== undefined && v < lo - 1e-9) {
        errs.push(`${name}, ${y}: the maximum use (${fmt(v)} GWh) is below your minimum use (${fmt(lo)} GWh).`);
        break;
      }
    }
  }
  return { errs, warns };
}
function tryAdd(c, errBox) {
  const r = check(c);
  if (r.errs.length) {
    if (errBox) formError(errBox, r.errs.join(" "));
    else toast(esc(r.errs[0]), 9000); // the Parameters page has no place for a message next to the value
    return false;
  }
  c.warn = r.warns;
  addChange(c);
  return true;
}
function removeChange(i) {
  const c = changes[i];
  changes.splice(i, 1);
  if (c && c.scope === "system" && typeof PUBSD !== "undefined" && PUBSD.test(c.param)) changes = changes.filter((x) => !(x.auto && x.link === c.param));
}
function addChange(c) {
  c.desc = c.desc || describe(c);
  changes = changes.filter(
    (x) =>
      !(
        x.param === c.param &&
        x.scope === c.scope &&
        x.target === c.target &&
        x.group === c.group &&
        x.sub === c.sub &&
        x.flow === c.flow &&
        JSON.stringify(x.months) === JSON.stringify(c.months) &&
        JSON.stringify(x.years) === JSON.stringify(c.years)
      )
  );
  changes.push(c);
  flash = caps.length + (budget ? 1 : 0) + changes.length - 1;
  renderChanges();
}
const presetOf = (kt) => Object.values(SCHEMA.budgets).find((b) => b.kt === +kt);
const budgetDesc = (kt) =>
  `Emission budget 2020-2050: ${(+kt).toLocaleString("en-US")} kt CO2-eq` +
  (presetOf(kt) ? ` (${presetOf(kt).short})` : "");
function budgetRange() {
  // lowest budget: what 2020, 2025 and the phase after 2025 already emit; highest: the reference run, which a larger budget no longer limits
  let e = null;
  try {
    e = REF && REF.pathway_emissions;
  } catch (_) {}
  const up = (v, s) => Math.ceil(v / s) * s;
  if (!e) return { min: 420000, max: 1500000, ref: null };
  const y = e.yearly,
    lo = up(2.5 * (y["2020"] + 2 * y["2025"]), 5000);
  return { min: lo, max: 1500000, ref: e.total, lo: 2.5 * (y["2020"] + 2 * y["2025"]) };
}
function budgetUI() {
  const r = budgetRange(),
    on = budget !== "",
    v = on ? Math.min(r.max, Math.max(r.min, +budget)) : r.max,
    fm = (x) => Math.round(x).toLocaleString("en-US");
  $("#bsr").min = r.min;
  $("#bsr").max = r.max;
  $("#bsr").value = v;
  $("#bsn").min = r.min;
  $("#bsn").max = r.max;
  $("#bsn").value = on ? Math.round(budget) : "";
  $("#bsn").placeholder = "no budget";
  $("#bslider").classList.toggle("off", !on);
  $("#bsmin").textContent = fm(r.min) + " (history only)";
  $("#bsmax").textContent = r.ref
    ? fm(r.max) + " (above the reference, the budget no longer limits anything)"
    : fm(r.max);
  $("#bsnote").textContent =
    (r.ref ? `The reference scenario emits ${fm(r.ref)} kt over 2020-2050 without a budget. ` : "") +
    "A very low budget can make the model infeasible.";
}
function capDesc(c) {
  const w =
    c.op === "none"
      ? "no cap (removes the default cap)"
      : c.op === "mult"
        ? "x" + c.value + " of the reference emissions"
        : c.value.toLocaleString("en-US") + " kt CO2-eq";
  return "Emission cap" + (c.years ? " " + c.years.join(", ") : "") + ": " + w;
}
function setBudgetSeg(v) {
  $$("#budgetseg .opt").forEach((b) =>
    b.classList.toggle("on", v === "" ? b.dataset.v === "" : !!b.dataset.v && SCHEMA.budgets[b.dataset.v].kt === +v)
  );
  budgetUI();
}
function capUnit() {
  $("#cap-unit").textContent =
    capOp === "set" ? "kt CO2-eq per year" : capOp === "mult" ? "x emissions of the reference run" : "";
  $("#cap-val").style.display = capOp === "none" ? "none" : "";
  $("#cap-val").value = capOp === "mult" ? 0.5 : 0;
}
function duration() {
  return mode === "snapshot" ? "around 1 min" : "a few minutes";
}
function renderChanges() {
  const rows = [];
  if (budget)
    rows.push([
      budgetDesc(budget),
      () => {
        budget = "";
        setBudgetSeg("");
      },
      true,
    ]);
  caps.forEach((c, i) => rows.push([c.desc, () => caps.splice(i, 1), true]));
  Object.keys(trans).forEach((k) =>
    rows.push([
      trDesc(k, trans[k]),
      () => {
        delete trans[k];
        syncTrans();
      },
      true,
    ])
  );
  demands.forEach((c, i) => rows.push([c.desc, () => demands.splice(i, 1), false]));
  changes.forEach((c, i) => rows.push([c.desc, () => removeChange(i), false, c.warn]));
  $("#chn").textContent = rows.length;
  $("#sumline").textContent =
    mode === "snapshot"
      ? `Snapshot, year ${$("#year").value}`
      : `Pathway 2020 to 2050, solver limit ${$("#limit").value} min`;
  $("#chlist").innerHTML = rows.length
    ? rows
        .map(
          (r, i) =>
            `<div class="crow${i === flash ? " flash" : ""}"><span class="dot${r[2] ? " carbon" : ""}"></span><div class="ctext">${esc(r[0])}${(r[3] || []).map((w) => `<div class="cwarn">${esc(w)}</div>`).join("")}</div><button data-i="${i}" title="Remove" aria-label="Remove">&times;</button></div>`
        )
        .join("")
    : '<div class="emptysum">No change yet: this will run the reference scenario. Pick a quick start or add a change on the left.</div>';
  $$("#chlist button").forEach(
    (b) =>
      (b.onclick = () => {
        flash = -1;
        rows[+b.dataset.i][1]();
        renderChanges();
      })
  );
  if (typeof demandUI === "function" && DEM && $("#pane-demand").style.display !== "none") demandUI();
  $("#goinfo").textContent = rows.length
    ? `${rows.length} change${rows.length > 1 ? "s" : ""} · ${duration()}`
    : "The reference is instant when already computed.";
  flash = -1;
}
/* the section of the Guide that explains each tab */
const TABHELP = { costs: "g-h-costs", limits: "g-h-limits", flows: "g-h-flows", shares: "g-h-shares", demand: "g-h-demand", carbon: "g-h-emissions", transition: "g-h-transition" };
const OTHER_TABS = ["carbon", "transition", "demand", "shares", "flows"];
const SYSTABS = ["costs", "carbon", "demand", "shares"]; // the tabs that also show a setting of the whole model (system.js), chosen by the tab of the parameter in the schema
function showTab(v) {
  block = v;
  $$("#stab button").forEach((b) => {
    b.classList.toggle("on", b.dataset.v === v);
    b.setAttribute("aria-selected", b.dataset.v === v);
  });
  const hl = $("#tabhelp");
  if (hl) hl.href = "#/about/" + (TABHELP[v] || "g-params");
  $("#pane-demand").style.display = v === "demand" ? "" : "none";
  if (v === "demand") demandUI();
  $("#pane-model").style.display = OTHER_TABS.includes(v) ? "none" : "";
  $("#pane-carbon").style.display = v === "carbon" ? "" : "none";
  $("#pane-system").style.display = SYSTABS.includes(v) ? "" : "none";
  $("#pane-flows").style.display = v === "flows" ? "" : "none";
  if (v === "flows" && typeof flowsUI === "function") flowsUI();
  if (SYSTABS.includes(v) && typeof systemUI === "function") systemUI();
  $("#pane-transition").style.display = v === "transition" ? "" : "none";
  if (!OTHER_TABS.includes(v) && PARAMS[v] && !PARAMS[v][kind].length) {
    kind = kind === "tech" ? "res" : "tech"; // this tab offers parameters for one kind only
    $$("#kindseg button").forEach((b) => b.classList.toggle("on", b.dataset.v === kind));
  }
  if (!OTHER_TABS.includes(v) && PARAMS[v]) $$("#kindseg button").forEach((b) => (b.disabled = !PARAMS[v][b.dataset.v].length)); // a kind with nothing to change here cannot be chosen
  if (!OTHER_TABS.includes(v) && CAT) {
    fillParam();
    fillGroup();
  }
}
$$("#stab button").forEach((b) => (b.onclick = () => showTab(b.dataset.v)));
seg("kindseg", (v) => {
  kind = v;
  fillParam();
  fillGroup();
});
seg("opseg", (v) => setOp(v));
$("#b-param").onchange = onParam;
$("#b-item").onchange = () => updateRef(true);
$("#b-val").addEventListener("input", preview);
$("#b-val").addEventListener("keydown", (e) => {
  if (e.key === "Enter") $("#b-add").click();
});
$("#b-years").innerHTML = yearChipsHtml(YEARS, () => true, YEARS.filter((y) => y < 2030));
$$("#b-years button").forEach(
  (b) =>
    (b.onclick = () => {
      const y = +b.dataset.y;
      selYears.has(y) ? selYears.delete(y) : selYears.add(y);
      b.classList.toggle("sel", selYears.has(y));
      updateRef(false);
    })
);
$("#b-add").onclick = () => {
  const t = target();
  if (!t) return formError("b-err", "Choose a technology or resource in the list first.");
  const v = parseFloat($("#b-val").value);
  const cp = curParam();
  if (!(v >= 0)) return formError("b-err", "Enter a value of 0 or more.");
  if (op === "set" && (v < cp[5] || v > cp[6])) return formError("b-err", `Enter a value between ${cp[5]} and ${cp[6]} (${unitFor(cp[2], singleItem())}).`);
  const path = mode === "pathway",
    ys = path && selYears.size < FUTURE.length ? [...selYears].sort() : null;
  if (path && selYears.size === 0) return formError("b-err", "Select at least one year.");
  const months = isMonthly($("#b-param").value) && selMonths.size < 12 ? [...selMonths].sort((a, b) => a - b) : null;
  if (isMonthly($("#b-param").value) && !selMonths.size) return formError("b-err", "Select at least one month.");
  $("#b-err").textContent = "";
  if (!tryAdd({ param: $("#b-param").value, op, value: v, years: ys, months, ...t }, "b-err")) return;
  flashButton($("#b-add"));
};
PRESETS.forEach(([n, c]) => {
  const b = document.createElement("button");
  b.className = "chip add";
  b.textContent = n;
  b.onclick = () => tryAdd({ ...c, years: null, where: labelOf(c.target) });
  $("#presets").append(b);
});
seg("capopseg", (v) => {
  capOp = v;
  capUnit();
});
capUnit();
Object.entries(SCHEMA.budgets).forEach(([k, b]) => {
  // the IPCC budgets come from the schema, so the page and the model never disagree
  const note = b.note.charAt(0).toUpperCase() + b.note.slice(1).replace(" C ", " °C ");
  $("#budgetseg").insertAdjacentHTML("beforeend", `<button class="opt" data-v="${esc(k)}"><b>${esc(b.short)}</b><span>${b.kt.toLocaleString("en-US")} kt CO2-eq. ${esc(note)}</span></button>`);
});
$$("#budgetseg .opt").forEach(
  (b) =>
    (b.onclick = () => {
      budget = b.dataset.v ? SCHEMA.budgets[b.dataset.v].kt : "";
      setBudgetSeg(budget);
      renderChanges();
    })
);
const setBudget = (v) => {
  const r = budgetRange();
  budget = isFinite(v) && v !== "" ? Math.min(r.max, Math.max(r.min, Math.round(+v / 5000) * 5000)) : "";
  setBudgetSeg(budget);
  renderChanges();
};
$("#bsr").oninput = () => setBudget(+$("#bsr").value);
$("#bsn").onchange = () => setBudget($("#bsn").value === "" ? "" : +$("#bsn").value);
$("#cap-years").innerHTML = yearChipsHtml(YEARS, (y) => y === 2050, YEARS.filter((y) => y < 2030));
$$("#cap-years button").forEach(
  (b) =>
    (b.onclick = () => {
      const y = +b.dataset.y;
      capYears.has(y) ? capYears.delete(y) : capYears.add(y);
      b.classList.toggle("sel", capYears.has(y));
    })
);
$("#cap-add").onclick = () => {
  const v = capOp === "none" ? 0 : parseFloat($("#cap-val").value);
  $("#cap-err").textContent = "";
  if (!(v >= 0)) return formError("cap-err", "Enter a value of 0 or more.");
  const path = mode === "pathway";
  if (path && !capYears.size) return formError("cap-err", "Select at least one year.");
  const c = { op: capOp, value: v, years: path ? [...capYears].sort() : null };
  c.desc = capDesc(c);
  caps.push(c);
  flash = (budget ? 1 : 0) + caps.length - 1;
  renderChanges();
  flashButton($("#cap-add"));
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-copy]");
  if (!b) return;
  const t = b.dataset.copy,
    ok = () => toast("Copied: " + esc(t), 2500);
  (navigator.clipboard ? navigator.clipboard.writeText(t).then(ok, () => toast(esc(t))) : Promise.reject()).catch(() =>
    toast(esc(t))
  );
});
