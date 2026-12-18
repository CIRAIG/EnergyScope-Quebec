/* ---------- settings of the whole model, shown in the tab they belong to (a value per year, or a profile over the 12 months) ---------- */
const SYS = SCHEMA.params.filter((p) => p.applies === "system"),
  MONTHS = MONTH_NAMES;
let sysYears = new Set(FUTURE);
/* the sentence shown in the scenario summary (also used when a scenario file is opened) */
function sysDesc(c) {
  const p = SYS.find((x) => x.name === c.param),
    v = c.value;
  if (p.index === "month")
    return `${p.title}: new monthly profile (Jan ${(v[0] * 100).toFixed(1)} %, Jul ${(v[6] * 100).toFixed(1)} %, Dec ${(v[11] * 100).toFixed(1)} %)`;
  return `${p.title}: set to ${v}${/^\d/.test(p.unit) ? "" : " " + p.unit}` + (c.years ? ` (${c.years.join(", ")})` : "");
}
const sysCur = () => SYS.find((p) => p.name === $("#sy-param").value);
const sysRef = (p) => {
  // reference values: by year ({YEAR_2030: v}) or by month ({1: v}); a profile is the same in every year
  if (!REF) return null;
  const T = refTable(REF, mode),
    y = T[mode === "snapshot" ? $("#year").value : "2030"] || T["2030"] || REF.values["2030"] || {};
  return y[p.name] || null;
};
function systemUI() {
  const path = mode === "pathway",
    list = SYS.filter((p) => p.tab === block && (path || !p.pathway_only)), // the settings that belong to the open tab
    sel = $("#sy-param"),
    keep = sel.value;
  const groups = [
    ["Economy and carbon", list.filter((p) => p.index === "year" && !p.group)],
    ["Seasonal profiles", list.filter((p) => p.index === "month")],
    ...[...new Set(list.filter((p) => p.group).map((p) => p.group))].map((g) => [g, list.filter((p) => p.group === g)]),
  ];
  $("#pane-system").style.display = list.length && SYSTABS.includes(block) ? "" : "none"; // nothing to offer here (a pathway-only setting in a snapshot)
  const mixed = block === "costs" || block === "carbon" || block === "demand"; // these tabs have a form above: say what this one is
  const one = list.length === 1; // a single setting: no list to choose from, its name is the title
  $("#sy-head").style.display = mixed || one ? "" : "none";
  $("#sy-head").innerHTML = one ? `${esc(list[0].title)} <i class="mid">${esc(list[0].name)}</i>` : block === "demand" ? "Seasonal profiles" : "";
  $("#sy-label").style.display = sel.style.display = one ? "none" : "";
  $("#pane-system").classList.toggle("sub", mixed);
  sel.innerHTML = groups
    .filter((g) => g[1].length)
    .map((g) => `<optgroup label="${esc(g[0])}">${g[1].map((p) => `<option value="${p.name}">${esc(p.title)} (${esc(p.name)})</option>`).join("")}</optgroup>`)
    .join("");
  if (list.some((p) => p.name === keep)) sel.value = keep;
  sysParam();
}
function sysParam() {
  const p = sysCur();
  if (!p) return;
  $("#sy-hint").textContent = p.hint;
  $("#sy-err").textContent = "";
  const month = p.index === "month";
  $("#sy-year").style.display = month ? "none" : "";
  $("#sy-month").style.display = month ? "" : "none";
  const ref = sysRef(p);
  if (month) {
    $("#sy-months").innerHTML = MONTHS.map(
      (m, i) => `<label>${m}<input type="number" step="0.001" min="0" max="1" data-m="${i + 1}" value="${ref && ref[i + 1] !== undefined ? +ref[i + 1].toFixed(6) : ""}" /></label>`
    ).join("");
    $$("#sy-months input").forEach((x) => {
      clampField(x, 0, 1, (m) => ($("#sy-err").textContent = m));
      x.addEventListener("input", sysSum);
    });
    sysSum();
    return;
  }
  $("#sy-unit").textContent = p.unit;
  clampField($("#sy-val"), p.vmin, p.vmax, (m) => ($("#sy-err").textContent = m));
  $("#sy-yearsbox").style.display = mode === "pathway" && !p.uniform ? "" : "none"; // a "uniform" parameter has one value for every year
  const by = mode === "pathway" && !p.uniform && REF && REF.by_year && REF.by_year[p.name]; // pathway data gives a value for each year (e.g. carbon capture limit)
  const vals = by ? Object.values(by) : ref ? Object.values(ref) : [];
  const r = vals.length ? vals[vals.length - 1] : (REF && REF.defaults[p.name]) ?? null; // the model's own default when the data gives no value
  $("#sy-ref").innerHTML = !REF
    ? ""
    : by
      ? `Reference value by year: ${FUTURE.filter((y) => y in by).map((y) => `${y}: <b>${fmt(by[y])}</b>`).join(" &middot; ")} (${esc(p.unit)})`
      : `Reference value: <b>${r === null ? "no limit" : fmt(r) + " " + esc(p.unit)}</b>`;
  $("#sy-val").value = r === null || r === undefined ? "" : String(+Number(r).toPrecision(6));
}
const sysValues = () => $$("#sy-months input").map((x) => parseFloat(x.value));
function sysSum() {
  const v = sysValues(),
    t = v.reduce((a, b) => a + (b || 0), 0),
    ok = Math.abs(t - 1) < 0.005;
  $("#sy-sum").innerHTML = `Total: <b>${t.toFixed(4)}</b> ${ok ? "" : "(the 12 values must add up to 1)"}`;
}
$("#sy-param").onchange = sysParam;
$("#sy-norm").onclick = () => {
  const v = sysValues(),
    t = v.reduce((a, b) => a + (b || 0), 0);
  if (t > 0) $$("#sy-months input").forEach((x, i) => (x.value = String(+((v[i] || 0) / t).toFixed(6))));
  sysSum();
};
$("#sy-reset").onclick = sysParam;
$("#sy-years").innerHTML = yearChipsHtml(FUTURE, () => true);
$$("#sy-years button").forEach(
  (b) =>
    (b.onclick = () => {
      const y = +b.dataset.y;
      sysYears.has(y) ? sysYears.delete(y) : sysYears.add(y);
      b.classList.toggle("sel", sysYears.has(y));
    })
);
$("#sy-add").onclick = () => {
  const p = sysCur();
  if (!p) return;
  const c = { param: p.name, scope: "system", op: "set", years: null, where: "" };
  if (p.index === "month") {
    const v = sysValues();
    if (v.some((x) => !(x >= 0))) return ($("#sy-err").textContent = "Fill in the 12 months with values of 0 or more.");
    const t = v.reduce((a, b) => a + b, 0);
    if (Math.abs(t - 1) >= 0.005) return ($("#sy-err").textContent = `The 12 values add up to ${t.toFixed(3)}: they must add up to 1 (use "Scale so they add up to 1").`);
    c.value = v;
  } else {
    const v = parseFloat($("#sy-val").value);
    if (!(v >= p.vmin && v <= p.vmax)) return ($("#sy-err").textContent = `Enter a value between ${p.vmin} and ${p.vmax} (${p.unit}).`);
    if (mode === "pathway" && !p.uniform) {
      if (!sysYears.size) return ($("#sy-err").textContent = "Select at least one year.");
      c.years = sysYears.size < FUTURE.length ? [...sysYears].sort() : null;
    }
    c.value = v;
  }
  c.desc = sysDesc(c);
  $("#sy-err").textContent = "";
  if (PUBSD.test(c.param)) dropAuto(c.param, c.years); // first the old adjustments go: the new ones start from what the user chose
  const fix = schoolbusScenario(c); // computed before the change is added
  addChange(c);
  fix.forEach(addChange);
  flashButton($("#sy-add"));
};

/* ---------- schoolbuses follow the public share ----------
   The schoolbus share is a share of the PUBLIC short-distance mobility (schoolbus transport = schoolbus share x demand x public share).
   Raising the public share would therefore raise the schoolbus transport in the same proportion. To keep the amount of schoolbus transport
   what it was, a change of the public share also rescales the schoolbus share (the same minimum or maximum, the same years). */
const PUBSD = /^share_mobility_public_(min|max)_sd$/;
/* the model needs the public short-distance share to have the same minimum and maximum: setting one sets the other to the same value */
const twinOf = (param) => param.replace(/_(min|max)_sd$/, (m, a) => (a === "min" ? "_max_sd" : "_min_sd"));
const SCHOOLBUS = (param) => param.replace("share_mobility_public_", "share_public_schoolbus_");
/* the value a run would use now for a year-indexed parameter; with `base`, without the scenario (a layer is edited on its own) */
function shareNow(param, y, base) {
  if (!base) {
    let v;
    for (const c of changes)
      if (c.param === param && c.scope === "system" && (c.years ? c.years.map(Number).includes(y) : true)) v = c.value;
    if (v !== undefined) return v;
  }
  const lv = layerGet(param, ["YEAR_" + y]);
  if (lv !== undefined) return lv;
  const t = REF && refTable(REF, mode)[y],
    r = t && t[param] && t[param]["YEAR_" + y];
  return r !== undefined && r !== null ? r : ((REF && REF.defaults[param]) ?? 0);
}
/* new values of the schoolbus share for a new public share: [{y, value}], and what could not be kept */
function schoolbusFix(param, years, newV, base) {
  const out = [],
    notes = [],
    sb = SCHOOLBUS(param);
  for (const y of years) {
    const old = shareNow(param, y, base);
    if (!(newV > 0) || !(old > 0) || old === newV) continue;
    let v = (shareNow(sb, y, base) * old) / newV;
    if (v > 1) {
      v = 1;
      notes.push(`${y}: the schoolbuses would need more than all the public transport, so their share is limited to 100 %.`);
    }
    out.push({ y, value: Number(v.toPrecision(8)) });
  }
  return { out, notes, sb };
}
/* scenario: the other limit of the public share (same value), and the changes that keep the schoolbus transport for both */
function schoolbusScenario(c) {
  if (c.scope !== "system" || !PUBSD.test(c.param)) return [];
  const twin = { param: twinOf(c.param), scope: "system", op: "set", value: c.value, years: c.years, where: "", auto: true, link: c.param },
    ys = (c.years || (mode === "pathway" ? FUTURE : [+$("#year").value])).map(Number);
  if (ys.every((y) => shareNow(twin.param, y, false) === c.value)) return schoolbusChanges(c); // the other limit already has this value (the user set it first)
  twin.desc = sysDesc(twin) + " (adjusted: the public short-distance share needs the same minimum and maximum)";
  return [twin, ...schoolbusChanges(c), ...schoolbusChanges(twin).map((x) => ({ ...x, link: c.param }))];
}
/* the changes that keep the schoolbus transport, for a change of one limit of the public share (none when the user set the schoolbus share too) */
function schoolbusChanges(c) {
  const years = (c.years || (mode === "pathway" ? FUTURE : [+$("#year").value])).map(Number),
    f = schoolbusFix(c.param, years, c.value, false),
    byValue = new Map();
  for (const { y, value } of f.out) {
    if (changes.some((x) => !x.auto && x.param === f.sb && x.scope === "system" && (x.years ? x.years.map(Number).includes(y) : true))) continue; // the user chose it
    (byValue.get(value) || byValue.set(value, []).get(value)).push(y);
  }
  if (f.notes.length) toast(esc(f.notes[0]), 9000);
  return [...byValue].map(([value, ys]) => {
    const x = { param: f.sb, scope: "system", op: "set", value, years: mode === "pathway" && ys.length < FUTURE.length ? ys : null, where: "", auto: true, link: c.param };
    x.desc = sysDesc(x) + " (adjusted so that the schoolbus transport stays the same)";
    return x;
  });
}
function dropAuto(param, years) {
  const ys = (years || FUTURE).map(Number);
  changes = changes.filter((x) => !(x.auto && x.link === param && (x.years ? x.years.map(Number).some((y) => ys.includes(y)) : true)));
}
/* layer: the schoolbus cells that keep the schoolbus transport, for new public cells [{p, k, v}] */
function schoolbusCells(cells) {
  const out = [],
    notes = [],
    have = new Set(cells.map((c) => c.p + "|" + JSON.stringify(c.k))),
    all = [];
  for (const c of cells) {
    if (!PUBSD.test(c.p)) continue;
    all.push(c);
    const t = { p: twinOf(c.p), k: c.k, v: c.v }; // the other limit, with the same value (unless it is among the cells too)
    if (!have.has(t.p + "|" + JSON.stringify(t.k))) {
      all.push(t);
      out.push(t);
    }
  }
  for (const c of all) {
    const y = +String(c.k[0]).slice(5),
      f = schoolbusFix(c.p, [y], c.v, true);
    f.out.forEach((o) => out.push({ p: f.sb, k: [`YEAR_${o.y}`], v: o.value }));
    notes.push(...f.notes);
  }
  if (notes.length) toast(esc(notes[0]), 9000);
  return out;
}
