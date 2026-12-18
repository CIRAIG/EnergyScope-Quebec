/* ---------- progress ---------- */
function timeline(j) {
  if (j.mode !== "pathway") return "";
  const L = Math.round(((j.params && j.params.limit) || +$("#limit").value * 60) / 60),
    m = (j.message || "").toLowerCase();
  const cur = j.status === "queued" ? -1 : m.includes("reference run") ? 0 : m.includes("dashboard") ? 2 : 1;
  const steps = [
    ["Reference run, needed once", "about 5 min"],
    [
      `Load data, build the model, solve (solver limit ${L} min)`,
      `the limit applies to the solver only, which starts after about 30 s`,
    ],
    ["Build the dashboard", "about 1 to 2 min"],
  ];
  const lo = Math.round(0.5 + Math.min(L, 2.5) + 1),
    hi = Math.round(0.5 + L + 2);
  return `<div class="tl">${steps.map((s, i) => `<div class="tls ${i < cur ? "done" : i === cur ? "now" : ""}"><span class="tlm">${i < cur ? "&#10003;" : i === cur ? "&#9679;" : ""}</span><div><div>${s[0]}</div><div class="note">${s[1]}</div></div></div>`).join("")}
   <div class="note" style="margin-top:6px">Typical total with this limit: ${lo} to ${hi} min, plus about 1 min if Julia has just been restarted.</div></div>`;
}
/* ---------- global run panel: every queued or running run (single runs, sensitivities, tornados), on every page ---------- */
const PANEL = { items: [], open: false, seen: new Set(), fetched: 0 };
const typical = (j) => {
  // typical total duration [s] of a run, from its kind and solver limit
  if (isSweep(j)) return null;
  if (j.mode === "snapshot") return 45;
  const L = Math.round(((j.params && j.params.limit) || 300) / 60);
  return (2 + Math.min(L, 2.5)) * 60 + ((j.message || "").toLowerCase().includes("reference run") ? 300 : 0);
};
function remaining(j) {
  const now = Date.now() / 1000;
  if (j.status !== "running" || !j.started) return "";
  if (isSweep(j)) {
    const n = ((j.params && j.params.steps) || []).length,
      d = j.n_done || 0;
    if (!d) return "estimating...";
    const left = ((now - j.started) / d) * (n - d);
    return "about " + (left < 90 ? "1 min" : Math.round(left / 60) + " min") + " left";
  }
  const left = typical(j) - (now - j.started);
  if (left <= 0) return "taking longer than usual";
  return "about " + (left < 90 ? "1 min" : Math.round(left / 60) + " min") + " left";
}
function panelProgress(j) {
  if (isSweep(j)) {
    const n = ((j.params && j.params.steps) || []).length,
      d = j.n_done || 0;
    return { txt: `Step ${Math.min(d + 1, n)} of ${n}`, pct: n ? (100 * d) / n : 0 };
  }
  const now = Date.now() / 1000;
  if (j.status !== "running" || !j.started) return { txt: "", pct: null };
  return { txt: "", pct: Math.min(95, (100 * (now - j.started)) / typical(j)) };
}
function waitInfo(j, js) {
  // what is ahead of a queued run, and about how long it will take
  const now = Date.now() / 1000,
    ahead = js.filter((x) => x !== j && x.created < j.created);
  if (!ahead.length) return "starting";
  let s = 0;
  for (const x of ahead) {
    if (isSweep(x)) {
      const n = ((x.params && x.params.steps) || []).length,
        d = x.n_done || 0,
        per =
          x.status === "running" && d
            ? (now - x.started) / d
            : x.mode === "snapshot"
              ? 45
              : (2 + Math.min(((x.params && x.params.limit) || 300) / 60, 2.5)) * 60;
      s += per * (n - d);
    } else s += x.status === "running" && x.started ? Math.max(0, typical(x) - (now - x.started)) : typical(x);
  }
  return `${ahead.length} run${ahead.length > 1 ? "s" : ""} ahead, about ${s < 90 ? "1" : Math.round(s / 60)} min before it starts`;
}
function renderPanel() {
  const box = $("#runpanel"),
    js = PANEL.items;
  if (!js.length) {
    box.style.display = "none";
    return;
  }
  box.style.display = "block";
  const now = Date.now() / 1000,
    queued = js.filter((j) => j.status === "queued");
  const jobs = js
    .map((j) => {
      const sw = isSweep(j),
        name = sw ? esc(j.name || (kindOf(j) === "tornado" ? "Tornado" : "Sensitivity")) : esc(title(j)),
        pr = panelProgress(j),
        pos = queued.indexOf(j) + 1;
      const state = j.status === "queued" ? `Waiting: ${waitInfo(j, js)}` : esc(j.message || "Running");
      const link = sw ? (kindOf(j) === "tornado" ? "#/tornado/" : "#/sens/") + j.id : "";
      return `<div class="pj"><div class="pt">${link ? `<a href="${link}" style="color:inherit"><b>${name}</b></a>` : `<b>${name}</b>`}<button class="ghost sm pstop" data-stop="${j.id}">Stop</button></div>
     <div class="pm">${esc(sw ? (j.params && j.params.what) || "" : label(j))}</div>
     <div class="pbar${pr.pct === null ? " ind" : ""}"><i style="${pr.pct === null ? "" : "width:" + pr.pct.toFixed(0) + "%"}"></i></div>
     <div class="pm">${state}${j.status === "running" ? ` &middot; ${pad(now - (j.phase_started || j.started || j.created))} in this step` : ""}</div>
     <div class="pm">${[pr.txt, j.started ? pad(now - j.started) + " elapsed" : "", remaining(j)].filter(Boolean).join(" &middot; ")}</div></div>`;
    })
    .join("");
  const j0 = js.find((x) => x.status === "running") || js[0],
    p0 = panelProgress(j0),
    n0 = isSweep(j0) ? esc(j0.name || (kindOf(j0) === "tornado" ? "Tornado" : "Sensitivity")) : esc(title(j0)); // closed: one line about the run in progress, so the panel never hides the page
  const sum = `<span class="psum">${n0}${remaining(j0) ? " &middot; " + esc(remaining(j0)) : j0.status === "queued" ? " &middot; waiting" : ""}${js.length > 1 ? ` &middot; +${js.length - 1} more` : ""}</span>`;
  box.innerHTML =
    `<div class="ph" id="phead"><span class="spin"></span>${PANEL.open ? `${js.length} run${js.length > 1 ? "s" : ""} in progress` : sum}<small>${PANEL.open ? "hide" : "details"}</small></div>` +
    (PANEL.open
      ? `<div class="pb">${jobs}</div>`
      : `<div class="pbar${p0.pct === null ? " ind" : ""}" style="margin:0 14px 11px"><i style="${p0.pct === null ? "" : "width:" + p0.pct.toFixed(0) + "%"}"></i></div>`);
}
async function panelFetch() {
  try {
    const lists = await Promise.all(["/jobs", "/sweeps", "/tornados"].map((u) => fetch(u).then((r) => r.json())));
    const all = lists.flat(),
      act = all.filter((j) => j.status === "queued" || j.status === "running").sort((a, b) => a.created - b.created);
    for (const id of PANEL.seen) {
      const j = all.find((x) => x.id === id); // finished since the last look: tell the user (single runs started here are announced by poll())
      if (j && !act.includes(j) && (j.status === "done" || j.status === "error"))
        notifyEnd(
          id,
          isSweep(j) ? j.name || "Analysis" : title(j),
          j.status === "done",
          isSweep(j) ? (kindOf(j) === "tornado" ? "#/tornado/" : "#/sens/") + j.id : "#/results/" + j.id
        );
      if (j && !act.includes(j) && isSweep(j) && j.status === "done")
        toast(
          `${esc(j.name || "Analysis")} finished <a href="${(kindOf(j) === "tornado" ? "#/tornado/" : "#/sens/") + j.id}">View results</a>`,
          12000
        );
    }
    PANEL.seen = new Set(act.map((j) => j.id));
    PANEL.items = act;
  } catch (e) {}
  renderPanel();
}
function renderCurrent() {
  panelFetch();
} // called after a run is launched or stopped: refresh at once
$("#runpanel").addEventListener("click", async (e) => {
  if (e.target.closest("#phead")) {
    PANEL.open = !PANEL.open;
    renderPanel();
    return;
  }
  const b = e.target.closest("[data-stop]");
  if (!b) return;
  const id = b.dataset.stop,
    j = PANEL.items.find((x) => x.id === id);
  if (!j) return;
  if (
    j.status === "running" &&
    !(await askConfirm("Stop this run? The calculation is abandoned and the next run will need about 1 minute to reload Julia.", "Stop it", true))
  )
    return;
  b.disabled = true;
  b.textContent = "Stopping...";
  const r = await fetch("/cancel/" + id, { method: "POST" });
  if (r.ok) {
    if (store.jobs[id]) {
      store.jobs[id].status = "cancelled";
      store.active.delete(id);
    }
    toast("Stopped");
    await panelFetch();
    route();
  } else {
    toast("This run has just finished");
    b.disabled = false;
  }
});
setInterval(panelFetch, 3000);
setInterval(renderPanel, 1000);

async function poll() {
  if (poll.on) return;
  poll.on = true;
  while (store.active.size) {
    for (const id of [...store.active]) {
      let s;
      try {
        s = await (await fetch("/job/" + id)).json();
        poll.fails = 0;
      } catch (e) {
        poll.fails = (poll.fails || 0) + 1;
        if (poll.fails === 4)
          toast(
            "The page cannot read the answer of the server for this run. Reload the page: the run itself is not affected.",
            15000
          );
        continue;
      }
      if (s.status === "unknown") {
        store.active.delete(id);
        Object.assign(store.jobs[id], {
          status: "error",
          error: "The server no longer knows this run (it was restarted). Launch it again.",
        });
        toast("A run was lost: the server was restarted. Launch it again.");
        renderCurrent();
        route();
        continue;
      }
      Object.assign(store.jobs[id], s);
      if (s.status === "cancelled") {
        store.active.delete(id);
        renderCurrent();
        route();
        continue;
      }
      if (s.status === "done" || s.status === "error") {
        store.active.delete(id);
        const j = store.jobs[id],
          onrun = (location.hash || "#/run").startsWith("#/run");
        notifyEnd(id, title(j), s.status === "done", "#/results/" + id);
        if (s.status === "done") {
          if (onrun) location.hash = "#/results/" + id;
          else toast(`${title(j)} finished <a href="#/results/${id}">View results</a>`, 12000);
        } else toast(`${title(j)} failed: ${esc(s.error)}`, 12000);
        renderCurrent();
        route();
      }
    }
    await new Promise((r) => setTimeout(r, 2000));
  }
  poll.on = false;
}
