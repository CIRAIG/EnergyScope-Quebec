/* ---------- scenario files: save the settings, open them again (also from a past run) ---------- */
const SC_APP = "EnergyScope-Quebec scenario";
function whereOf(c) {
  if (c.scope === "item") return labelOf(c.target);
  if (c.scope === "system") return "";
  const res = SCHEMA.params.find((p) => p.name === c.param).applies === "res",
    n = (res ? CAT.resources : CAT.technologies).filter((x) =>
      c.scope === "sub" ? x.group === c.group && x.sub === c.sub : x.group === c.group
    ).length;
  return c.scope === "sub" ? `all ${c.sub} (${n})` : `all ${c.group} (${n})`;
}
function download(name, text, type = "application/json") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  document.body.append(a);
  a.click();
  setTimeout(() => {
    URL.revokeObjectURL(a.href);
    a.remove();
  }, 500);
}
function saveScenario(b) {
  const o = { app: SC_APP, version: 1, ...b };
  delete o.save_results;
  const nm = (b.name || "").replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "") || `${b.mode}_${b.year}`;
  download(`esqc-scenario-${nm}.json`, JSON.stringify(o, null, 1));
}
async function applyScenario(s) {
  if (!CAT) {
    toast("The catalogue is still loading: try again in a moment");
    return false;
  }
  const wanted = s.layer; // the reference layer the scenario was made with: a file on this computer, which may not exist here
  s = { ...s };
  delete s.layer;
  try {
    const r = await fetch("/validate", { method: "POST", body: JSON.stringify(s) });
    if (!r.ok) {
      toast("This scenario cannot be used here: " + esc((await r.json()).error || ""), 12000);
      return false;
    }
  } catch (e) {
    toast("The server cannot be reached");
    return false;
  }
  setMode(s.mode);
  $("#year").value = String(s.year);
  $("#limit").value = s.limit_min || 5;
  $("#limit").oninput();
  const pw = s.mode === "pathway",
    cb = s.carbon || {};
  budget = pw ? cb.budget_kt || (cb.budget && SCHEMA.budgets[cb.budget] ? SCHEMA.budgets[cb.budget].kt : "") || "" : "";
  setBudgetSeg(budget);
  caps = (cb.caps || []).map((c) => {
    const o = { op: c.op, value: c.value, years: pw ? c.years : null };
    o.desc = capDesc(o);
    return o;
  });
  trans = {};
  (s.transition || []).forEach((t) => {
    trans[t.param] = t.value;
  });
  syncTrans();
  changes = (s.changes || []).map((c) => {
    const o = { ...c, years: pw ? c.years : null };
    o.where = whereOf(o);
    o.desc = describe(o);
    return o;
  });
  demands = (s.demand || []).map((c) => ({
    layer: c.layer,
    sector: c.sector || null,
    value: c.value,
    years: pw ? c.years : null,
    desc:
      `Demand for ${lname(c.layer).toLowerCase()} (${c.sector ? sname(c.sector).toLowerCase() : "all sectors"}): x${Number(c.value.toPrecision(4))}` +
      (pw && c.years ? ` (${c.years.join(", ")})` : ""),
  }));
  if (wanted && wanted !== LAYER.name) {
    if (LAYER.list.some((l) => l.name === wanted)) await layerSelect(wanted);
    else toast(`This scenario was made with the reference layer "${esc(wanted)}", which is not on this computer: the model's own reference is used.`, 12000);
  }
  $("#runname").value = s.name || "";
  renderChanges();
  if (block === "demand") demandUI();
  location.hash = "#/run";
  toast("Scenario loaded", 3000);
  return true;
}
$("#sc-save").onclick = () => saveScenario(runBody());
$("#sc-open").onclick = () => $("#sc-file").click();
$("#sc-file").onchange = async (e) => {
  const f = e.target.files[0];
  e.target.value = "";
  if (!f) return;
  let s;
  try {
    s = JSON.parse(await f.text());
  } catch (x) {
    toast("This file is not a scenario file");
    return;
  }
  if (!s || s.app !== SC_APP || !s.mode) {
    toast("This file is not an EnergyScope Quebec scenario");
    return;
  }
  await applyScenario(s);
};
