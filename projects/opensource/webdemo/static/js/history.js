/* ---------- recent + history ---------- */
function jobLine(j) {
  const s = j.summary;
  return `<div class="jobrow" data-id="${j.id}"><div class="meta"><div><b>${title(j)}</b> ${status(j)}</div><div class="sm">${esc(label(j))} · ${fmtDate(j.created)}${runTime(j).text ? " · " + runTime(j).text : ""}</div></div>
   ${s ? `<div style="text-align:right"><div><b class="mono">${(s.cost / (j.mode === "pathway" ? 1e6 : 1e3)).toFixed(2)} ${j.mode === "pathway" ? "T$" : "G$"}</b></div>${delta(s.cost, s.base_cost)}</div>` : ""}</div>`;
}
function renderRecent() {
  const js = Object.values(store.jobs)
    .filter((j) => j.status === "done" || j.status === "error")
    .sort((a, b) => b.created - a.created)
    .slice(0, 5);
  $("#recent").innerHTML = js.length
    ? js.map(jobLine).join("")
    : '<div class="note" style="padding:6px 0">No run yet. Your results will appear here.</div>';
  $$("#recent .jobrow").forEach((r) => (r.onclick = () => (location.hash = "#/results/" + r.dataset.id)));
}
let hfilter = "all",
  hsel = new Set(),
  hlast = null;
seg("hfilter", (v) => {
  hfilter = v;
  hsel.clear();
  hlast = null;
  renderHistory();
});
function sweepStatus(j) {
  const n = ((j.params && j.params.steps) || []).length,
    d = j.n_done || 0;
  return j.status === "done"
    ? '<span class="pill ok">done</span>'
    : j.status === "error"
      ? '<span class="pill bad">failed</span>'
      : j.status === "paused"
        ? `<span class="pill warn" title="Open it and press Resume">paused ${d}/${n}</span>`
        : j.status === "cancelled"
          ? '<span class="pill warn">stopped</span>'
          : `<span class="pill">${j.status} ${d}/${n}</span>`;
}
const deletable = (j) => ["done", "error", "cancelled"].concat(isSweep(j) ? ["paused"] : []).includes(j.status);
function renderHistory() {
  const js = Object.values(store.jobs)
    .concat(Object.values(store.sweeps || {}))
    .filter((j) => hfilter === "all" || kindOf(j) === hfilter)
    .sort((a, b) => b.created - a.created);
  for (const id of [...hsel]) if (!js.some((j) => j.id === id && deletable(j))) hsel.delete(id); // forget runs that are gone or filtered out
  const ids = js.filter(deletable).map((j) => j.id),
    allOn = ids.length > 0 && ids.every((i) => hsel.has(i));
  $("#hcount").textContent = js.length + " run" + (js.length === 1 ? "" : "s");
  const bulk = hsel.size
    ? `<div class="bulk"><b>${hsel.size} selected</b><button class="ghost sm" id="bulkdel" style="color:var(--bad)">Delete selected</button><button class="link" id="bulkclr">Cancel</button><span class="note">Tip: shift-click selects a range.</span></div>`
    : "";
  const day = (t) => {
    const d = new Date(t * 1000),
      n = new Date(),
      y = new Date(Date.now() - 864e5),
      same = (p, q) => p.toDateString() === q.toDateString();
    return same(d, n)
      ? "Today"
      : same(d, y)
        ? "Yesterday"
        : d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "long" });
  };
  const hour = (t) => new Date(t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  let lastDay = "";
  const rows = js
    .map((j) => {
      const s = j.summary,
        sw = isSweep(j),
        link = sw ? (kindOf(j) === "tornado" ? "#/tornado/" : "#/sens/") + j.id : "#/results/" + j.id,
        d = day(j.created);
      const head = d !== lastDay ? `<tr class="dayrow"><td colspan="7">${d}</td></tr>` : "";
      lastDay = d;
      const kind = sw
        ? `${kindOf(j) === "tornado" ? "Tornado" : "Sensitivity"} &middot; ${j.mode === "pathway" ? "Pathway" : "Snapshot " + j.year}`
        : j.name
          ? baseTitle(j)
          : "";
      const what = sw ? esc((j.params && j.params.what) || "") : esc(label(j));
      const res = s ? `${delta(s.cost, s.base_cost)}` : "";
      const again = ["done", "error", "cancelled"].includes(j.status)
        ? `<button class="ghost sm rerun" data-id="${j.id}" title="Start a new run with the same settings">Rerun</button>`
        : "";
      return (
        head +
        `<tr class="click${hsel.has(j.id) ? " picked" : ""}" data-id="${j.id}" data-href="${link}"><td>${deletable(j) ? `<input type="checkbox" class="pick" data-id="${j.id}" aria-label="Select this run"${hsel.has(j.id) ? " checked" : ""}>` : ""}</td>
    <td class="note" style="white-space:nowrap">${hour(j.created)}</td>
    <td style="max-width:520px"><b>${sw ? esc(j.name || (kindOf(j) === "tornado" ? "Tornado" : "Sensitivity")) : title(j)}</b>${kind ? `<span class="note"> &middot; ${kind}</span>` : ""}<div class="note">${what}</div>${!sw && dashName(j) ? `<div class="note"><code class="dn">${esc(dashName(j))}</code></div>` : ""}</td>
    <td>${res}</td><td class="mono" style="white-space:nowrap" title="${esc(runTime(j).tip)}">${runTime(j).text}</td>
    <td style="white-space:nowrap">${sw ? sweepStatus(j) : status(j)}</td>
    <td style="text-align:right;white-space:nowrap">${again}${deletable(j) ? ` <button class="ghost sm del" data-id="${j.id}">Delete</button>` : ""}</td></tr>`
      );
    })
    .join("");
  $("#histbox").innerHTML = js.length
    ? bulk +
      `<table class="h"><tr><th style="width:34px"><input type="checkbox" id="selall" aria-label="Select all"${allOn ? " checked" : ""}${ids.length ? "" : " disabled"}></th><th>At</th><th>Run</th><th>Cost vs reference</th><th>Time</th><th>Status</th><th></th></tr>${rows}</table>`
    : '<div class="empty"><h2>No run yet</h2><p>Launch a run to see it here.</p><a class="ghost" href="#/run">New run</a></div>';
  $$("#histbox .rerun").forEach(
    (b) =>
      (b.onclick = async () => {
        b.disabled = true;
        try {
          const r = await fetch("/rerun/" + b.dataset.id, { method: "POST" });
          const o = await r.json();
          if (!r.ok) throw 0;
          if (!o.sweep) {
            store.jobs[o.id] = await (await fetch("/job/" + o.id)).json();
            store.jobs[o.id].id = o.id;
            store.active.add(o.id);
            poll();
          }
          toast("Run restarted: follow it in the panel at the bottom right");
          await panelFetch();
          refreshJobs().then(renderHistory);
        } catch (e) {
          toast("This run could not be restarted");
          b.disabled = false;
        }
      })
  );
  $$("#histbox tr.click").forEach(
    (r) =>
      (r.onclick = (e) => {
        if (!e.target.closest(".del,.pick,.rerun")) location.hash = r.dataset.href;
      })
  );
  $$("#histbox .pick").forEach(
    (c) =>
      (c.onclick = (e) => {
        const id = c.dataset.id,
          i = ids.indexOf(id);
        if (e.shiftKey && hlast !== null && ids.includes(hlast)) {
          const [lo, hi] = [Math.min(i, ids.indexOf(hlast)), Math.max(i, ids.indexOf(hlast))];
          ids.slice(lo, hi + 1).forEach((x) => (c.checked ? hsel.add(x) : hsel.delete(x)));
        } else c.checked ? hsel.add(id) : hsel.delete(id);
        hlast = id;
        renderHistory();
      })
  );
  const sa = $("#selall");
  if (sa)
    sa.onclick = () => {
      allOn ? ids.forEach((i) => hsel.delete(i)) : ids.forEach((i) => hsel.add(i));
      renderHistory();
    };
  const bc = $("#bulkclr");
  if (bc)
    bc.onclick = () => {
      hsel.clear();
      renderHistory();
    };
  const bd = $("#bulkdel");
  if (bd)
    bd.onclick = async () => {
      const n = hsel.size;
      if (!confirm(`Delete ${n} run${n > 1 ? "s" : ""} and their dashboards? This cannot be undone.`)) return;
      bd.disabled = true;
      bd.textContent = "Deleting...";
      let ok = 0;
      for (const id of [...hsel]) {
        try {
          const r = await fetch("/delete/" + id, { method: "POST" });
          if (r.ok) {
            delete store.jobs[id];
            if (store.sweeps) delete store.sweeps[id];
            hsel.delete(id);
            ok++;
          }
        } catch (e) {}
      }
      toast(
        ok === n ? `${ok} run${ok > 1 ? "s" : ""} deleted` : `${ok} of ${n} deleted: the others could not be removed`
      );
      renderHistory();
    };
  $$("#histbox .del").forEach(
    (b) =>
      (b.onclick = async () => {
        if (!confirm("Delete this run and its dashboard?")) return;
        await fetch("/delete/" + b.dataset.id, { method: "POST" });
        delete store.jobs[b.dataset.id];
        if (store.sweeps) delete store.sweeps[b.dataset.id];
        hsel.delete(b.dataset.id);
        renderHistory();
      })
  );
}
