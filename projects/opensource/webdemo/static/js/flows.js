/* ---------- Flows tab: what a technology takes in (left) and gives out (right) ----------
   The model stores one number per technology and layer: negative = taken in, positive = given out, per unit of the main output.
   Here the amounts are shown without sign, in the column they belong to. An empty box keeps the reference value. */
const FLOW_NONENERGY = /^(CO2|GWP|HEAT_WASTE)/;
let flowTech = "",
  flowData = null, // {rows: [[year, layer, value]], layers: [...]} of the chosen technology
  flowTyped = {}, // layer -> text typed in its box
  flowExtra = {}, // layer -> "in" | "out": flows added by the user that the technology does not have
  flowYears = new Set(FUTURE);
const flowYearList = () => (mode === "snapshot" ? [+$("#year").value] : [...flowYears].sort());
/* unit of a layer, per unit of the technology's main output (see the data: GW, Mpkm/h, Mtkm/h, kt/h) */
const flowUnit = (l) => (/^MOB(ILITY)?_(PASSENGER|PRIVATE|PUBLIC)/.test(l) ? "Mpkm/h" : /^MOB(ILITY)?_FREIGHT/.test(l) ? "Mtkm/h" : /^(CO2|GWP)/.test(l) ? "kt/h" : "GW");
const FLOW_NAMES = { HEAT_LOW_T_DECEN: "Heat, low temperature (decentralized)", HEAT_LOW_T_DHN: "Heat, low temperature (district heating)", HEAT_WASTE: "Waste heat" };
const flowName = (l) => {
  const t = FLOW_NAMES[l] || (SCHEMA.layers && SCHEMA.layers[l]) || l.replace(/_/g, " ").toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
};
const fnum = (v) => String(+Number(v).toPrecision(4));
/* reference value (the layer on top of the model) of a flow in a year */
function flowRef(l, y) {
  const lv = layerGet("layers_in_out", [`YEAR_${y}`, flowTech, l]);
  if (lv !== undefined) return lv;
  const r = flowData.rows.find((x) => x[0] === y && x[1] === l);
  return r ? r[2] : 0;
}
/* the transport layer a vehicle gives out (MOB_PRIVATE_SD...), if any: its "efficiency" is then an energy use per km, not a percentage */
const flowMobLayer = () => {
  const l = flowData && flowData.rows.map((r) => r[1]).find((x) => /^MOB_/.test(x));
  return l || null;
};
function flowEff(y, override) {
  let out = 0,
    inp = 0;
  const layers = new Set([...flowData.rows.map((r) => r[1]), ...Object.keys(flowExtra)]);
  for (const l of layers) {
    if (FLOW_NONENERGY.test(l)) continue;
    let v = flowRef(l, y);
    if (override && flowTyped[l] !== undefined && flowTyped[l] !== "" && !isNaN(parseFloat(flowTyped[l]))) v = (flowSide(l) === "in" ? -1 : 1) * parseFloat(flowTyped[l]);
    if (/^MOB_/.test(l)) {
      if (v > 0) out += v;
    } else if (v > 0 && !flowMobLayer()) out += v;
    else if (v < 0) inp -= v;
  }
  return inp > 1e-9 && out > 1e-12 ? (flowMobLayer() ? inp / out : out / inp) : null;
}
/* "in" or "out": the column of a layer (by the sign of its reference value in the first chosen year, or by what the user chose) */
function flowSide(l) {
  if (flowExtra[l]) return flowExtra[l];
  const ys = flowYearList();
  for (const y of ys) {
    const v = flowRef(l, y);
    if (v) return v < 0 ? "in" : "out";
  }
  return "out";
}
function flowSummary(l) {
  const ys = flowYearList(),
    vs = ys.map((y) => Math.abs(flowRef(l, y)));
  const lo = Math.min(...vs),
    hi = Math.max(...vs);
  return lo === hi ? `Reference: ${fnum(lo)}` : `Reference: ${fnum(lo)} to ${fnum(hi)} (depends on the year)`;
}
/* same way of choosing as the other tabs (picker.js) */
const FPICK = catalogPicker({
  ids: { q: "fl-q", group: "fl-group", sub: "fl-sub", count: "fl-count", item: "fl-item" },
  pool: () => (CAT ? CAT.technologies : []),
  keepGroup: true,
  selected: () => flowTech,
});
const flowGroups = FPICK.groups,
  flowItems = FPICK.items;
function flowsUI() {
  if (!$("#fl-group").options.length) flowGroups();
  else flowItems();
  $("#fl-yearsbox").style.display = mode === "pathway" ? "" : "none";
  flowsRender();
}
function flowsRender() {
  const box = $("#fl-body");
  if (!box) return;
  if (!flowTech || !flowData) {
    box.innerHTML = "";
    return;
  }
  if (!flowData.rows.length) {
    box.innerHTML = `<p class="note">${esc(labelOf(flowTech))} has no table of flows in the model.</p>`;
    return;
  }
  const ys = flowYearList(),
    layers = [...new Set([...flowData.rows.map((r) => r[1]), ...Object.keys(flowExtra)])]
      .filter((l) => ys.some((y) => flowRef(l, y) !== 0) || flowExtra[l])
      .sort((a, b) => (FLOW_NONENERGY.test(a) ? 1 : 0) - (FLOW_NONENERGY.test(b) ? 1 : 0) || a.localeCompare(b));
  const flow = (l, s) => {
    const cell = `<div class="fl-cell"><span class="fl-l" title="${esc(l)}">${esc(flowName(l))}</span>
        <span class="fl-inp"><input type="number" min="0" step="any" data-l="${esc(l)}" value="${esc(flowTyped[l] ?? "")}" placeholder="${esc(fnum(Math.abs(flowRef(l, ys[0] ?? 2030))))}" aria-label="${esc(l)}"><span class="fl-unit">${flowUnit(l)}</span></span>
        <span class="fl-ref">${flowExtra[l] ? "New flow" : esc(flowSummary(l))}</span></div>`;
    const arrow = `<span class="fl-arrow" aria-hidden="true"></span>`;
    return `<div class="fl-flow ${s}">${s === "in" ? cell + arrow : arrow + cell}</div>`;
  };
  const side = (s) => layers.filter((l) => flowSide(l) === s).map((l) => flow(l, s)).join("") || `<p class="note">Nothing</p>`;
  const free = flowData.layers.filter((l) => !layers.includes(l));
  box.innerHTML = `<div class="fl-rect">
      <div class="fl-col"><h4>Takes in</h4>${side("in")}</div>
      <div class="fl-tech"><div class="fl-name">${esc(labelOf(flowTech))}</div><div class="fl-id">${esc(flowTech)}</div><div class="fl-mid" id="fl-mid"></div></div>
      <div class="fl-col"><h4>Gives out</h4>${side("out")}</div>
    </div>
    <p class="note">Amounts are per unit of the technology's main output (GW, or Mpkm/h and Mtkm/h for transport). Efficiency = all energy given out / all energy taken in (CO2 and waste heat are not counted); for vehicles it is the energy used per passenger-km or tonne-km.</p>
    <p class="fl-warnnote" id="fl-warn" style="display:none">The efficiency would be above 100 %: the technology would give out more energy than it takes in. That is only right for heat pumps and similar technologies.</p>
    <details class="browse"><summary>Add a flow this technology does not have</summary>
      <div class="fl-new"><select id="fl-newl">${free.map((l) => `<option value="${esc(l)}">${esc(flowName(l))} (${esc(l)})</option>`).join("")}</select>
        <select id="fl-newd"><option value="in">takes in</option><option value="out">gives out</option></select>
        <button class="ghost sm" id="fl-newb" type="button">Add this flow</button></div>
    </details>`;
  $$("#fl-body input[data-l]").forEach((x) => {
    x.oninput = () => {
      flowTyped[x.dataset.l] = x.value;
      flowEffUpdate();
    };
    x.onkeydown = (e) => {
        if (e.key === "Enter") $("#fl-add").click(); // (no "return false": that would block every key typed in the box)
      };
  });
  $("#fl-newb").onclick = () => {
    const l = $("#fl-newl").value;
    if (!l) return;
    flowExtra[l] = $("#fl-newd").value;
    flowsRender();
  };
  flowEffUpdate();
}
function flowEffUpdate() {
  const mid = $("#fl-mid");
  if (!mid || !flowData) return;
  const y = flowYearList()[0] ?? 2030,
    mob = flowMobLayer(),
    e0 = flowEff(y, false),
    e1 = flowEff(y, true),
    unit = mob && /FREIGHT/.test(mob) ? "kWh/tkm" : "kWh/pkm", // GW per (Mpkm/h) = GWh per Mpkm = kWh per passenger-km
    fmt = (e) => (e === null ? "-" : mob ? fnum(e) + " " + unit : (e * 100).toFixed(0) + " %"),
    changed = e0 !== e1,
    bad = !mob && e1 !== null && e1 > 1.0001 && !(e0 !== null && e0 > 1.0001);
  mid.className = "fl-mid" + (bad ? " bad" : "");
  mid.innerHTML = `<span class="note">${mob ? "Energy use" : "Efficiency"}</span><b>${fmt(e1)}</b>${changed ? `<span class="note">reference ${fmt(e0)}</span>` : ""}<span class="note">in ${y}</span>`;
  $("#fl-warn").style.display = bad ? "" : "none";
}
async function flowChoose(id) {
  if (!id || !CAT || !CAT.technologies.some((t) => t.id === id)) return;
  const d = await (await fetch("/flows/" + encodeURIComponent(id))).json();
  flowTech = id;
  flowData = d;
  flowTyped = {};
  flowExtra = {};
  flowsRender();
}
$("#fl-item").onchange = () => flowChoose($("#fl-item").value);
$("#fl-years").innerHTML = yearChipsHtml(FUTURE, () => true);
$$("#fl-years button").forEach(
  (b) =>
    (b.onclick = () => {
      const y = +b.dataset.y;
      flowYears.has(y) ? flowYears.delete(y) : flowYears.add(y);
      b.classList.toggle("sel", flowYears.has(y));
      flowsRender();
    })
);
$("#fl-add").onclick = () => {
  $("#fl-err").textContent = "";
  if (!flowTech || !flowData) return formError("fl-err", "Choose a technology in the list first.");
  const path = mode === "pathway";
  if (path && !flowYears.size) return formError("fl-err", "Select at least one year.");
  const ys = path && flowYears.size < FUTURE.length ? [...flowYears].sort() : null,
    todo = Object.entries(flowTyped).filter(([, t]) => t !== "" && !isNaN(parseFloat(t)));
  if (!todo.length) return formError("fl-err", "Type a new amount in at least one box.");
  for (const [l, t] of todo) {
    const v = parseFloat(t);
    if (v < 0) return ($("#fl-err").textContent = "Amounts are entered without sign: 0 or more.");
    const c = { param: "layers_in_out", scope: "item", target: flowTech, flow: l, op: "set", value: (flowSide(l) === "in" ? -1 : 1) * v, years: ys, where: labelOf(flowTech) };
    if (!tryAdd(c, "fl-err")) return;
  }
  flowTyped = {};
  flowExtra = {};
  flowsRender();
  flashButton($("#fl-add"));
};
$("#year").addEventListener("change", () => block === "flows" && flowsRender());
