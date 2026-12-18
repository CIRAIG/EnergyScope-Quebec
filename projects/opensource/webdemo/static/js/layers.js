/* Reference layers: your own values for the model, saved on this computer between sessions. One layer is active at a time; the
   reference values of the forms and the reference run of the next runs include it, so a multiplier is relative to the values of the layer.
   A layer is a list of cells {p: parameter, k: indices, v: value}, edited from the Parameters page. */
const LAYER = { name: null, cells: new Map(), list: [] };
const lkey = (p, k) => p + "|" + k.join("|");
const layerGet = (p, k) => {
  const c = LAYER.cells.get(lkey(p, k));
  return c ? c.v : undefined;
};
const storeGet = () => {
  try {
    return localStorage.getItem("esqc_layer");
  } catch (e) {
    return null;
  }
};
const storeSet = (n) => {
  try {
    n ? localStorage.setItem("esqc_layer", n) : localStorage.removeItem("esqc_layer");
  } catch (e) {}
};
async function layersFetchList() {
  try {
    LAYER.list = await (await fetch("/layers")).json();
  } catch (e) {
    LAYER.list = []; // an older server has no layers: the page works as before
  }
  if (!Array.isArray(LAYER.list)) LAYER.list = [];
}
async function layerSelect(name) {
  LAYER.name = null;
  LAYER.cells = new Map();
  if (name) {
    try {
      const r = await fetch("/layers/" + encodeURIComponent(name));
      if (r.ok) {
        const d = await r.json();
        LAYER.name = d.name;
        d.cells.forEach((c) => LAYER.cells.set(lkey(c.p, c.k), c));
      }
    } catch (e) {}
  }
  storeSet(LAYER.name);
  layersChanged();
  return !!LAYER.name || !name;
}
async function layerSave() {
  const cells = [...LAYER.cells.values()];
  const r = await fetch("/layers/save", { method: "POST", body: JSON.stringify({ name: LAYER.name, cells }) });
  if (!r.ok) {
    toast("The layer could not be saved: " + esc((await r.json()).error || ""), 9000);
    return false;
  }
  LAYER.list = await r.json();
  layersChanged();
  return true;
}
async function layerSet(p, k, v) {
  LAYER.cells.set(lkey(p, k), { p, k, v });
  return layerSave();
}
async function layerSetMany(cells) {
  cells.forEach((c) => LAYER.cells.set(lkey(c.p, c.k), c));
  return layerSave();
}
async function layerUnset(p, k) {
  LAYER.cells.delete(lkey(p, k));
  return layerSave();
}
async function layerUnsetMany(keys) {
  keys.forEach(([p, k]) => LAYER.cells.delete(lkey(p, k)));
  return layerSave();
}
async function layerCreate(name) {
  name = (name || "").trim();
  if (!name || !/[A-Za-z0-9]/.test(name)) return toast("Give the layer a name (letters and digits).");
  if (LAYER.list.some((l) => l.name.toLowerCase() === name.toLowerCase())) return toast("A layer with this name already exists.");
  const r = await fetch("/layers/save", { method: "POST", body: JSON.stringify({ name, cells: [] }) });
  if (!r.ok) return toast("The layer could not be created: " + esc((await r.json()).error || ""), 9000);
  LAYER.list = await r.json();
  await layerSelect(name);
  toast(`Layer "${esc(name)}" created: its values are edited on the Parameters page.`, 6000);
}
async function layerDelete() {
  if (!LAYER.name || !(await askConfirm(`Delete the layer "${LAYER.name}" and its ${LAYER.cells.size} value(s)? Runs that used it keep their results.`, "Delete", true))) return;
  const r = await fetch("/layers/delete", { method: "POST", body: JSON.stringify({ name: LAYER.name }) });
  if (r.ok) LAYER.list = await r.json();
  await layerSelect(null);
}
/* what the layer changes, and whether the reference it is compared with is already computed for the calculation chosen on the New run page */
function layerNote() {
  const n = LAYER.cells.size,
    entry = LAYER.list.find((l) => l.name === LAYER.name),
    key = typeof mode !== "undefined" && mode === "pathway" ? "pathway" : String(($("#year") || {}).value || ""),
    what = key === "pathway" ? "the pathway" : `the snapshot of ${key}`,
    done = entry && (entry.refs || []).includes(key) && entry.hash && n === entry.n,
    wait = key === "pathway" ? "about 5 min" : "about 1 min";
  let t = "";
  if (LAYER.name)
    t = !n
      ? "This layer is empty: it changes nothing yet."
      : `${n} value${n > 1 ? "s" : ""} replace the model's in every run, and the results are compared with the model with this layer. ` +
        (done
          ? `Its reference is already computed for ${what}: runs start at once.`
          : `Its reference is not computed yet for ${what}: the next run takes ${wait} longer (once per change of the layer). A run without any change computes it in advance.`);
  $$(".layer-note").forEach((e) => (e.textContent = t));
}
/* both pages show the active layer: refresh what depends on it */
function layersChanged() {
  if (typeof flowsRender === "function" && typeof flowData !== "undefined" && flowData && block === "flows") flowsRender();
  const opts =
    `<option value="">The model's own reference</option>` +
    LAYER.list.map((l) => `<option value="${esc(l.name)}"${l.name === LAYER.name ? " selected" : ""}>${esc(l.name)} (${l.name === LAYER.name ? LAYER.cells.size : l.n} values)</option>`).join("");
  $$(".layer-sel").forEach((s) => {
    s.innerHTML = opts;
    s.value = LAYER.name || "";
    s.onchange = () => layerSelect(s.value || null);
  });
  layerNote();
  const ls = $("#layer-sum"),
    ld = $("#sublayer");
  if (ls) ls.textContent = LAYER.name ? `Reference values: layer "${LAYER.name}" (${LAYER.cells.size} value${LAYER.cells.size === 1 ? "" : "s"})` : "Advanced: use your own reference values";
  if (ld && LAYER.name) ld.open = true; // a layer changes every result: it is never hidden
  $$(".layer-del").forEach((b) => (b.style.display = LAYER.name ? "" : "none"));
  if (window.updateRef) updateRef(false);
  if (window.paramsLayerChanged) paramsLayerChanged();
}
(async () => {
  await layersFetchList();
  const saved = storeGet();
  await layerSelect(saved && LAYER.list.some((l) => l.name === saved) ? saved : null);
  $$(".layer-new").forEach((b) => (b.onclick = async () => layerCreate(await askText("Name of the new layer", "", "e.g. Updated 2025 costs", "Create"))));
  $$(".layer-del").forEach((b) => (b.onclick = layerDelete));
  $("#year").addEventListener("change", layerNote);
  layerNote();
})();
