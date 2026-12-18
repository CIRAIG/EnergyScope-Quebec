$("#chclear").onclick = () => {
  scenarioReset();
  renderChanges();
};
$("#limit").oninput();
setMode("snapshot");
renderChanges();
buildTransition();
fetch("/catalog")
  .then((r) => r.json())
  .then((c) => {
    CAT = c;
    TLAYER = c.layers || {};
    TINFRA = new Set(c.infra || []);
    NAMES = {};
    c.technologies.concat(c.resources).forEach((x) => (NAMES[x.id] = x));
    if (window.paramsNamesReady) paramsNamesReady();
    if (!OTHER_TABS.includes(block)) {
      fillParam();
      fillGroup();
    }
  });

function runBody() {
  return {
    mode,
    name: $("#runname").value.trim(),
    year: $("#year").value,
    limit_min: $("#limit").value,
    save_results: $("#saveres").checked,
    layer: LAYER.name || null, // the reference values of the layer (Parameters page)
    carbon: {
      budget: null,
      budget_kt: mode === "pathway" && budget ? budget : null,
      caps: caps.map((c) => ({ op: c.op, value: c.value, years: mode === "pathway" ? c.years : null })),
    },
    changes: changes.map((c) => ({
      param: c.param,
      scope: c.scope,
      target: c.target,
      group: c.group,
      sub: c.sub,
      op: c.op,
      value: c.value,
      years: mode === "pathway" ? c.years : null,
      months: c.months || null,
      flow: c.flow || null,
    })),
    transition: mode === "pathway" ? Object.keys(trans).map((k) => ({ param: k, value: trans[k] })) : [],
    demand: demands.map((c) => ({
      layer: c.layer,
      sector: c.sector,
      value: c.value,
      years: mode === "pathway" ? c.years : null,
    })),
  };
}
$("#go").onclick = async () => {
  askNotifyPermission();
  const body = runBody();
  $("#go").disabled = true;
  try {
    const r = await fetch("/run", { method: "POST", body: JSON.stringify(body) });
    const j = await r.json();
    if (j.error) {
      toast(esc(j.error));
      return;
    }
    store.jobs[j.id] = {
      id: j.id,
      status: "queued",
      mode,
      name: body.name,
      folder: j.folder,
      year: +body.year,
      params: {
        layer: LAYER.name ? { name: LAYER.name, n: LAYER.cells.size } : null,
        changes: changes.map((c) => ({ desc: c.desc })),
        carbon: { descs: (budget ? [budgetDesc(budget)] : []).concat(caps.map((c) => c.desc)) },
        transition: mode === "pathway" ? Object.keys(trans).map((k) => ({ desc: trDesc(k, trans[k]) })) : [],
        demand: demands.map((c) => ({ desc: c.desc })),
      },
      created: Date.now() / 1000,
      message: "Queued",
    };
    $("#runname").value = "";
    store.active.add(j.id);
    poll();
    renderCurrent();
  } finally {
    $("#go").disabled = false;
  }
};
