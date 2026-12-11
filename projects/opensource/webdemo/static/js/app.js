/* ---------- start ---------- */
(async () => {
  try {
    for (const j of await (await fetch("/jobs")).json()) {
      store.jobs[j.id] = j;
      if (j.status === "queued" || j.status === "running") store.active.add(j.id);
    }
  } catch (e) {}
  if (store.active.size) poll();
  panelFetch();
  route();
})();

async function heartbeat() {
  try {
    await fetch("/ping");
  } catch (e) {}
}
async function diskCheck() {
  try {
    const s = await (await fetch("/status")).json(),
      b = document.getElementById("diskwarn");
    const st = document.getElementById("stalewarn"),
      L = s.stale || [];
    st.style.display = L.length ? "" : "none";
    if (L.length)
      st.innerHTML =
        "The model data changed since " +
        L.map(esc).join(" and ") +
        " " +
        (L.length > 1 ? "were" : "was") +
        " built, so the lists of technologies and reference values may be out of date. Developers: run " +
        L.map(
          (f) => "<code>python " + (f === "catalog.json" ? "build_catalog.py" : "build_refvalues.py") + "</code>"
        ).join(" and ") +
        " in the webdemo folder.";
    b.style.display = s.warn ? "" : "none";
    if (s.warn)
      b.textContent =
        "Saved results use " +
        s.data_gb.toFixed(1) +
        " GB (warning above " +
        s.limit_gb +
        " GB). Delete old runs in History, or empty " +
        s.folder +
        " to free space.";
  } catch (e) {}
}
addEventListener("beforeunload", (e) => {
  if (PANEL.items.length) {
    e.preventDefault();
    e.returnValue = "";
  }
}); // a calculation is running: closing the window would hide it (it keeps running)
addEventListener("pagehide", () => {
  try {
    navigator.sendBeacon("/bye");
  } catch (e) {}
}); // closing the window stops the application (after a short grace, and never during a run)
setInterval(heartbeat, 15000);
diskCheck();
setInterval(diskCheck, 600000);
document.getElementById("quit").onclick = async () => {
  if (!confirm("Quit EnergyScope Quebec? Your history is saved.")) return;
  let r = await fetch("/shutdown", { method: "POST" });
  if (r.status === 409) {
    const n = (await r.json()).jobs;
    if (!confirm(n + " run(s) still in progress will be lost. Quit anyway?")) return;
    r = await fetch("/shutdown", { method: "POST", headers: { "X-Force": "1" } });
  }
  document.body.innerHTML =
    '<div style="font:16px system-ui;padding:60px;text-align:center">EnergyScope Quebec has been stopped. You can close this window.</div>';
  setTimeout(() => window.close(), 800);
};
