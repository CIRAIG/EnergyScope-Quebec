/* ---- demand ---- */
const LAYER_NAMES = SCHEMA.layers;
const lname = (l) => LAYER_NAMES[l] || l.replace(/_/g, " ").toLowerCase(),
  sname = (s) => s.charAt(0) + s.slice(1).toLowerCase();
const dUnit = (l) => (l.startsWith("MOBILITY") ? "Mpkm or Mtkm" : "GWh");
const D_CATS = [
  ["Electricity", (l) => l.startsWith("ELECTRICITY"), "#00a7e1"],
  ["Heat and cooling", (l) => l.startsWith("HEAT"), "#f36b21"],
  ["Lighting", (l) => l === "LIGHTING", "#b9c81c"],
  ["Passenger mobility", (l) => l.startsWith("MOBILITY_PASSENGER"), "#0079a8"],
  ["Freight", (l) => l.startsWith("MOBILITY_FREIGHT"), "#57565c"],
];
const D_RANGE = { SD: "below 40 km", MD: "40 to 320 km", LD: "320 to 1,000 km", ELD: "above 1,000 km" },
  dRange = (l) => (l.startsWith("MOBILITY") ? D_RANGE[l.split("_").pop()] || "" : "");
let dShow = null,
  dOpen = new Set();
const dYearsKey = () => (mode === "pathway" && dYears.size < FUTURE.length ? [...dYears].sort() : null),
  sameYears = (a, b) => JSON.stringify(a) === JSON.stringify(b);
function dFmt(l, v) {
  if (l.startsWith("MOBILITY")) {
    const u = l.includes("PASSENGER") ? "pkm" : "tkm";
    return v >= 1000 ? (v / 1000).toFixed(1) + " G" + u : Math.round(v) + " M" + u;
  }
  return v >= 1000 ? (v / 1000).toFixed(1) + " TWh" : Math.round(v) + " GWh";
}
const dRefVal = (l, s) => (DEM.ref[dShow] || {})[l + "|" + s] || 0;
/* The demand changes are kept as disjoint pieces: one entry = one end use (or one sector of it) x a set of years. Reading and writing go through a table
   (sector x year -> multiplier) so that changing 2030 and then 2040 separately, or both together, always gives what the user sees. */
const D_YEARS = () => (mode === "pathway" ? FUTURE : [null]),
  D_SEL = () => (mode === "pathway" ? [...dYears].sort() : [null]);
const dCover = (c, y) => (c.years === null ? y === null || FUTURE.includes(y) : c.years.includes(y));
function dMult(l, sec, y) {
  const e =
    demands.find((c) => c.layer === l && c.sector === sec && dCover(c, y)) ||
    demands.find((c) => c.layer === l && c.sector === null && dCover(c, y));
  return e ? e.value : 1;
}
const dSecs = (l) => DEM.pairs.filter((p) => p[0] === l).map((p) => p[1]);
/* effective multiplier of a row over the given years: a number, or null when the years differ */
const dRefAt = (l, x, y) => (DEM.ref[String(y === null ? dShow : y)] || {})[l + "|" + x] || 0;
function dEffYear(l, s, y) {
  const secs = s === null ? dSecs(l) : [s],
    w = secs.map((x) => dRefAt(l, x, y)),
    tot = w.reduce((a, b) => a + b, 0);
  return tot ? secs.reduce((a, x, i) => a + w[i] * dMult(l, x, y), 0) / tot : dMult(l, secs[0], y);
}
function dEff(l, s) {
  const v = D_SEL().map((y) => dEffYear(l, s, y)),
    same = v.every((x) => Math.abs(x - v[0]) < 1e-9);
  const ys = mode === "pathway" ? (FUTURE.includes(+dShow) ? +dShow : undefined) : null,
    shown = ys === undefined ? 1 : dEffYear(l, s, ys);
  return { m: v.length && same ? v[0] : null, shown, mixed: !same };
}
function dSet(l, s, v) {
  const secs = dSecs(l),
    Y = D_YEARS(),
    K = D_SEL(),
    tab = {};
  secs.forEach((x) => {
    tab[x] = {};
    Y.forEach((y) => (tab[x][y] = dMult(l, x, y)));
  }); // the current state of this end use
  secs.forEach((x) => {
    if (s === null || x === s) K.forEach((y) => (tab[x][y] = v));
  }); // the new value, for the selected years only
  const mk = (sec, val, ys) => ({
    layer: l,
    sector: sec,
    value: val,
    years: ys,
    desc:
      `Demand for ${lname(l).toLowerCase()} (${sec ? sname(sec).toLowerCase() : "all sectors"}): x${Number(val.toPrecision(4))}` +
      (ys ? ` (${ys.join(", ")})` : ""),
  });
  const groups = {};
  Y.forEach((y) => {
    const sig = JSON.stringify(secs.map((x) => +tab[x][y].toFixed(6)));
    (groups[sig] = groups[sig] || []).push(y);
  }); // years that share the same values
  const out = [];
  for (const [sig, G] of Object.entries(groups)) {
    const vals = JSON.parse(sig),
      ys = mode === "pathway" && G.length < FUTURE.length ? G : null;
    if (vals.every((x) => x === vals[0])) {
      if (Math.abs(vals[0] - 1) > 1e-9) out.push(mk(null, vals[0], ys));
    } else
      secs.forEach((x, i) => {
        if (Math.abs(vals[i] - 1) > 1e-9) out.push(mk(x, vals[i], ys));
      });
  }
  demands = demands.filter((c) => c.layer !== l).concat(out);
  renderChanges();
}
function dRow(l, s, sub, secs) {
  const r = s === null ? secs.reduce((a, x) => a + dRefVal(l, x), 0) : dRefVal(l, s),
    e = dEff(l, s),
    m = e.m,
    n = r * e.shown,
    chg = e.mixed || Math.abs((m === null ? 1 : m) - 1) > 1e-9 || Math.abs(e.shown - 1) > 1e-9;
  const nm = s === null ? lname(l) : sname(s),
    mixed = e.mixed,
    path = mode === "pathway",
    snapY = +$("#year").value;
  /* one slot per year: the reference bar, and under it the modified bar when that year carries a change (2020 and 2025 are shown but cannot be changed) */
  const yr = (path ? YEARS : [snapY]).map((y) => {
    const rv = s === null ? secs.reduce((a, x) => a + dRefAt(l, x, y), 0) : dRefAt(l, s, y),
      my = path ? (FUTURE.includes(y) ? dEffYear(l, s, y) : 1) : y === snapY ? dEffYear(l, s, null) : 1;
    return { y, rv, my, nv: rv * my };
  });
  const mx = Math.max(...yr.map((c) => Math.max(c.rv, c.nv)), 1e-9);
  const slots = (max) =>
    yr
      .map((c) => {
        const ch = Math.abs(c.my - 1) > 1e-9,
          edit = path && c.y >= 2030,
          on = path ? edit && dYears.has(c.y) : c.y === snapY;
        return `<div class="dy${on ? " on" : ""}${edit ? " ed" : ""}"${edit ? ` data-cy="${c.y}"` : ""} title="${c.y}: reference ${dFmt(l, c.rv)}${ch ? " -> " + dFmt(l, c.nv) + " (x" + Number(c.my.toFixed(3)) + ")" : ""}${edit ? " (click to select this year)" : path ? " (historical year, cannot be changed)" : ""}">
     <div class="dyb"><i class="r" style="height:${((100 * c.rv) / max).toFixed(1)}%"></i>${ch ? `<i class="n" style="height:${((100 * c.nv) / max).toFixed(1)}%"></i>` : ""}</div><span>${path || on ? c.y : c.y}</span></div>`;
      })
      .join("");
  return {
    r,
    n,
    mx,
    html: (
      max
    ) => `<div class="drow${sub ? " dsub" : ""}${chg ? " chg" : ""}"><div class="dn">${!sub && secs.length > 1 ? `<button data-tg="${l}" aria-label="Show sectors" title="Show the sectors">${dOpen.has(l) ? "&#9662;" : "&#9656;"}</button>` : sub ? "" : '<span style="display:inline-block;width:16px"></span>'}${esc(nm)}${s === null && dRange(l) ? ` <small class="drange">${dRange(l)}</small>` : ""}</div>
   <div class="dyears${path ? "" : " snap"}">${slots(max)}</div>
   <div class="dval"><b>${dFmt(l, r)}</b>${Math.abs(e.shown - 1) > 1e-9 ? `<small>&rarr; ${dFmt(l, n)} (${n >= r ? "+" : ""}${(100 * (e.shown - 1)).toFixed(0)} %)</small>` : `<small>reference, ${dShow}</small>`}</div>
   <div class="dm"><button data-l="${l}" data-s="${s === null ? "" : s}" data-d="-1" aria-label="Decrease">&minus;</button><input type="number" step="0.05" min="0" max="10" value="${mixed ? "" : Number(m.toFixed(4))}" placeholder="${mixed ? "mix" : ""}" title="${mixed ? "The selected years have different multipliers: type a value to set them all" : ""}" data-l="${l}" data-s="${s === null ? "" : s}" aria-label="Multiplier for ${esc(nm)}"><button data-l="${l}" data-s="${s === null ? "" : s}" data-d="1" aria-label="Increase">+</button></div></div>`,
  };
}
function demandUI() {
  if (!DEM) {
    fetch("/demand")
      .then((r) => r.json())
      .then((d) => {
        DEM = d;
        demandUI();
      });
    return;
  }
  const path = mode === "pathway";
  if (!$("#d-show").options.length) {
    $("#d-show").innerHTML = YEARS.map((y) => opt(y, y)).join("");
    $("#d-show").onchange = () => {
      dShow = $("#d-show").value;
      demandUI();
    };
    $("#d-years").innerHTML = YEARS.map((y) =>
      y < 2030
        ? `<button class="chip" data-y="${y}" disabled title="Historical year: it cannot be changed">${y}</button>`
        : `<button class="chip sel" data-y="${y}">${y}</button>`
    ).join("");
    $$("#d-years button").forEach(
      (b) =>
        (b.onclick = () => {
          const y = +b.dataset.y;
          dYears.has(y) ? dYears.delete(y) : dYears.add(y);
          b.classList.toggle("sel", dYears.has(y));
          demandUI();
        })
    );
  }
  $("#d-showbox").style.display = path ? "" : "none";
  $("#d-yearsbox").style.display = path ? "" : "none";
  dShow = String(path ? ($("#d-show").value && dShow ? dShow : "2050") : $("#year").value);
  $("#d-show").value = dShow;
  const layers = [...new Set(DEM.pairs.map((p) => p[0]))];
  let out = "";
  for (const [cat, test, col] of D_CATS) {
    const ls = layers.filter(test);
    if (!ls.length) continue;
    const data = ls.map((l) => {
      const secs = DEM.pairs.filter((p) => p[0] === l).map((p) => p[1]);
      return { l, secs, row: dRow(l, null, false, secs) };
    });
    const max = Math.max(
      ...data.flatMap((d) =>
        [d.row.mx].concat(d.secs.length > 1 && dOpen.has(d.l) ? d.secs.map((s) => dRow(d.l, s, true, d.secs).mx) : [])
      ),
      1e-9
    );
    const tot = data.reduce((a, d) => a + d.row.r, 0),
      totn = data.reduce((a, d) => a + d.row.n, 0),
      u = ls[0];
    out +=
      `<div class="dcat" style="--c:${col}"><h4><b>${cat}</b><span>${dFmt(u, tot)}${Math.abs(totn - tot) > 1e-6 ? ` &rarr; ${dFmt(u, totn)}` : ""} in ${dShow}</span></h4>` +
      data
        .map(
          (d) =>
            d.row.html(max) +
            (d.secs.length > 1 && dOpen.has(d.l)
              ? d.secs.map((s) => dRow(d.l, s, true, d.secs).html(d.row.mx)).join("")
              : "")
        )
        .join("") +
      "</div>";
  }
  $("#d-panel").innerHTML = out;
}
$("#d-panel").addEventListener("click", (e) => {
  const cy = e.target.closest("[data-cy]");
  if (cy && mode === "pathway") {
    const y = +cy.dataset.cy;
    e.shiftKey || e.ctrlKey || e.metaKey ? (dYears.has(y) ? dYears.delete(y) : dYears.add(y)) : (dYears = new Set([y]));
    $$("#d-years button").forEach((b) => b.classList.toggle("sel", dYears.has(+b.dataset.y)));
    demandUI();
    return;
  }
  const t = e.target.closest("[data-tg]");
  if (t) {
    const l = t.dataset.tg;
    dOpen.has(l) ? dOpen.delete(l) : dOpen.add(l);
    demandUI();
    return;
  }
  const b = e.target.closest("button[data-d]");
  if (!b) return;
  if (mode === "pathway" && !dYears.size) {
    toast("Select at least one year");
    return;
  }
  const l = b.dataset.l,
    s = b.dataset.s || null,
    ef = dEff(l, s),
    cur = ef.m === null ? ef.shown : ef.m;
  dSet(l, s, Math.max(0, Math.min(10, Math.round((cur + 0.05 * +b.dataset.d) * 100) / 100)));
});
$("#d-panel").addEventListener("change", (e) => {
  const i = e.target.closest("input[data-l]");
  if (!i) return;
  if (mode === "pathway" && !dYears.size) {
    toast("Select at least one year");
    demandUI();
    return;
  }
  const v = parseFloat(i.value);
  if (!(v >= 0 && v <= 10)) {
    toast("Enter a multiplier between 0 and 10");
    demandUI();
    return;
  }
  dSet(i.dataset.l, i.dataset.s || null, v);
});
$("#d-reset").onclick = () => {
  demands = [];
  renderChanges();
};
