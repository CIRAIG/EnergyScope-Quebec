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
  const b = (PARAMS[p.tab] = PARAMS[p.tab] || { tech: [], res: [] });
  b[p.applies].push([p.name, p.title, p.unit, p.op]);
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
  $("#b-param").innerHTML = PARAMS[block][kind].map((p) => opt(p[0], p[1])).join("");
  onParam();
}
function onParam() {
  const p = curParam();
  setOp(p[3]);
  $("#b-hint").textContent = HINTS[p[0]] || "";
}
function setOp(o) {
  op = o;
  $$("#opseg button").forEach((b) => b.classList.toggle("on", b.dataset.v === o));
  $("#b-val").value = o === "mult" ? 1 : 0;
  $("#b-val").step = o === "mult" ? 0.05 : "any";
  $("#b-unit").textContent =
    o === "mult"
      ? curParam()[0].startsWith("use_")
        ? "x the quantity used in the reference run"
        : "x the current value"
      : curParam()[2];
  preview();
  updateRef(true);
}
function preview() {
  const p = curParam();
  if (!p) return;
  if ($("#b-err")) $("#b-err").textContent = "";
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
    } else t = v === 0 ? "Set to 0: removes it or forbids it." : `Set to ${v.toLocaleString("en-US")} ${p[2]}.`;
  }
  const r = refSingle();
  if (v >= 0 && op === "mult" && r != null && r !== undefined && isFinite(r) && r > 0)
    t += ` (${fmt(r)} → ${fmt(r * v)} ${p[2]})`;
  $("#b-prev").textContent = t;
}
const GROUP_FIRST = [
  "Electricity",
  "Heat",
  "Hydrogen, gas and fuels",
  "Mobility, private passenger",
  "Mobility, freight",
  "Fossil fuels and uranium",
  "Biofuels and biomass",
];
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
  const d = REF.values[y];
  if (!d) return undefined;
  const t = d[param];
  if (t && item in t) return t[item];
  return REF.defaults[param];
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
  const vals = L.map((x) => x[1]),
    same = vals.every((v) => v === vals[0]),
    f = (v) => (v === null ? "no limit" : fmt(v) + " " + p[2]);
  el.innerHTML = same
    ? `Reference value: <b>${f(vals[0])}</b>`
    : `Reference value by year: ${L.map((x) => `${x[0]}: <b>${f(x[1])}</b>`).join(" &middot; ")}`;
  const last = vals[vals.length - 1];
  if (prefill && op === "set" && last !== null) $("#b-val").value = String(Number(last.toPrecision(6)));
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
function fillGroup() {
  const gs = [...new Set(pool().map((x) => x.group))].sort((a, b) => {
    const i = GROUP_FIRST.indexOf(a),
      j = GROUP_FIRST.indexOf(b);
    return (i < 0 ? 99 : i) - (j < 0 ? 99 : j) || a.localeCompare(b);
  });
  $("#b-group").innerHTML = gs.map((g) => opt(g, g)).join("");
  fillSub();
}
function fillSub() {
  const ss = [
    ...new Set(
      pool()
        .filter((x) => x.group === $("#b-group").value)
        .map((x) => x.sub)
    ),
  ];
  $("#b-sub").innerHTML = opt("*", "All of this category") + ss.map((s) => opt(s, s)).join("");
  fillItem();
}
function fillItem() {
  const q = $("#b-search").value.trim().toLowerCase(),
    searching = q.length > 0;
  $("#b-group").disabled = $("#b-sub").disabled = searching;
  let items;
  if (searching) {
    items = pool().filter((x) => (x.id + " " + x.name).toLowerCase().includes(q));
    $("#b-item").innerHTML = items.length
      ? items.map((x) => opt(x.id, x.name + " (" + x.id + ")  ·  " + x.group)).join("")
      : '<option value="" disabled>No match</option>';
  } else {
    const sub = $("#b-sub").value;
    items = pool().filter((x) => x.group === $("#b-group").value && (sub === "*" || x.sub === sub));
    $("#b-item").innerHTML =
      (sub === "*" ? "" : opt("*", "All " + items.length + " items of this sub-category")) +
      items.map((x) => opt(x.id, x.name + " (" + x.id + ")")).join("");
  }
  if ($("#b-item").selectedIndex < 0) $("#b-item").selectedIndex = 0;
  $("#b-count").textContent = searching
    ? `${items.length} match${items.length === 1 ? "" : "es"}.`
    : `${items.length} in this selection.`;
  updateRef(true);
}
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
  const p = Object.values(PARAMS)
    .flatMap((b) => Object.values(b))
    .flat()
    .find((x) => x[0] === c.param);
  return (
    `${p[1]} of ${c.where}: ${c.op === "mult" ? "x" + c.value + (c.param.startsWith("use_") ? " of the reference use" : "") : "set to " + c.value + " " + p[2]}` +
    (c.years ? ` (${c.years.join(", ")})` : "")
  );
}
/* ---- guard rails: catch the obvious mistakes before a 10 minute run ---- */
function showErr(list) {
  $("#b-err").innerHTML = list.map(esc).join("<br>");
}
function check(c) {
  const errs = [],
    warns = [];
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
function tryAdd(c) {
  const r = check(c);
  if (r.errs.length) {
    showErr(r.errs);
    toast(esc(r.errs[0]));
    return false;
  }
  c.warn = r.warns;
  addChange(c);
  return true;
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
  return mode === "snapshot" ? "under 1 min" : "about 5 to 8 min";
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
  changes.forEach((c, i) => rows.push([c.desc, () => changes.splice(i, 1), false, c.warn]));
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
const OTHER_TABS = ["carbon", "transition", "demand"];
function showTab(v) {
  block = v;
  $$("#stab button").forEach((b) => b.classList.toggle("on", b.dataset.v === v));
  $("#pane-demand").style.display = v === "demand" ? "" : "none";
  if (v === "demand") demandUI();
  $("#pane-model").style.display = OTHER_TABS.includes(v) ? "none" : "";
  $("#pane-carbon").style.display = v === "carbon" ? "" : "none";
  $("#pane-transition").style.display = v === "transition" ? "" : "none";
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
$("#b-group").onchange = fillSub;
$("#b-sub").onchange = fillItem;
$("#b-search").oninput = fillItem;
$("#b-val").oninput = preview;
$("#b-val").addEventListener("keydown", (e) => {
  if (e.key === "Enter") $("#b-add").click();
});
$("#b-years").innerHTML = YEARS.map((y) =>
  y < 2030
    ? `<button class="chip" data-y="${y}" disabled title="Historical year: it cannot be changed">${y}</button>`
    : `<button class="chip sel" data-y="${y}">${y}</button>`
).join("");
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
  if (!t) {
    toast("Choose an item first");
    return;
  }
  const v = parseFloat($("#b-val").value);
  if (!(v >= 0)) {
    toast("Enter a value of 0 or more");
    return;
  }
  const path = mode === "pathway",
    ys = path && selYears.size < FUTURE.length ? [...selYears].sort() : null;
  if (path && selYears.size === 0) {
    toast("Select at least one year");
    return;
  }
  if (!tryAdd({ param: $("#b-param").value, op, value: v, years: ys, ...t })) return;
  const b = $("#b-add");
  b.textContent = "Added";
  setTimeout(() => (b.textContent = "Add to scenario"), 1100);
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
$("#cap-years").innerHTML = YEARS.map((y) =>
  y < 2030
    ? `<button class="chip" data-y="${y}" disabled title="Historical year: it cannot be changed">${y}</button>`
    : `<button class="chip${y === 2050 ? " sel" : ""}" data-y="${y}">${y}</button>`
).join("");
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
  if (!(v >= 0)) {
    toast("Enter a value of 0 or more");
    return;
  }
  const path = mode === "pathway";
  if (path && !capYears.size) {
    toast("Select at least one year");
    return;
  }
  const c = { op: capOp, value: v, years: path ? [...capYears].sort() : null };
  c.desc = capDesc(c);
  caps.push(c);
  flash = (budget ? 1 : 0) + caps.length - 1;
  renderChanges();
  const b = $("#cap-add");
  b.textContent = "Added";
  setTimeout(() => (b.textContent = "Add cap to scenario"), 1100);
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
