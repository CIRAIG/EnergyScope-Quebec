const $ = (s, r = document) => r.querySelector(s),
  $$ = (s, r = document) => [...r.querySelectorAll(s)];
const store = { jobs: {}, active: new Set() };
/* older answers of the server may contain Infinity / NaN (not valid JSON): read them as null */
Response.prototype.json = async function () {
  return JSON.parse((await this.text()).replace(/([:\[,]\s*)-?(Infinity|NaN)(?=\s*[,}\]])/g, "$1null"));
};
const cssv = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const fmtDate = (t) =>
  t
    ? new Date(t * 1000).toLocaleString("en-GB", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })
    : "";
const pad = (s) => Math.floor(s / 60) + " min " + String(Math.round(s % 60)).padStart(2, "0") + " s";
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
/* the sentences that describe what a run changed (the order of the scenario box): emissions, transition, demand, then costs / limits / ... */
function jobDescs(p) {
  p = p || {};
  return ((p.carbon && p.carbon.descs) || []).concat(
    (p.transition || []).map((t) => t.desc),
    (p.demand || []).map((t) => t.desc),
    (p.changes || []).map((c) => c.desc)
  );
}
function label(j) {
  const p = j.params || {};
  const d = jobDescs(p);
  if (d.length) return d.length > 2 ? d.slice(0, 2).join("; ") + ` (+${d.length - 2} more)` : d.join("; ");
  if (p.gas !== undefined) {
    const t = [];
    if (p.gas !== 1) t.push("gas x" + p.gas);
    if (p.wind !== 1) t.push("wind x" + p.wind);
    if (p.pv !== 1) t.push("PV x" + p.pv);
    if (p.no_nuclear) t.push("no nuclear");
    if (t.length) return t.join(", ");
  }
  return "Reference parameters";
}
const baseTitle = (j) => (j.mode === "pathway" ? "Pathway 2020-2050" : "Snapshot " + j.year);
const title = (j) => j.name || baseTitle(j); // the name given by the user, else the kind of run (the server removes < > & and quotes from names)
function delta(a, b) {
  const d = 100 * (a / b - 1),
    c = d > 0.005 ? "up" : d < -0.005 ? "down" : "";
  return `<span class="delta ${c}">${c === "up" ? "&#9650; " : c === "down" ? "&#9660; " : ""}${d >= 0 ? "+" : ""}${d.toFixed(2)} %</span>`;
}
function toast(html, ms = 7000) {
  const t = $("#toast");
  t.innerHTML = html;
  t.classList.add("show");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove("show"), ms);
}
function fmtDur(s) {
  s = Math.round(s);
  return s < 60 ? s + " s" : Math.floor(s / 60) + " min " + String(s % 60).padStart(2, "0") + " s";
}
/* computation time of a run: its own time, with the solver time and the wall-clock time of the server in the tooltip */
function runTime(j) {
  const wall = j.finished && j.started && j.finished > j.started ? j.finished - j.started : null,
    s = j.summary;
  if (s && s.seconds != null) {
    const tip = [
      s.solver_s != null ? `Solver: ${fmtDur(s.solver_s)}` : "",
      s.gap != null ? `gap ${(s.gap * 100).toFixed(2)} %` : "",
      wall != null && wall - s.seconds > 15
        ? `On the server: ${fmtDur(wall)} in all (this includes the reference computation, which was needed once)`
        : "",
    ]
      .filter(Boolean)
      .join(" · ");
    return { text: fmtDur(s.seconds), tip };
  }
  if (wall != null) return { text: fmtDur(wall), tip: "Time before the run stopped" };
  return { text: "", tip: "" };
}
function dashName(j) {
  if (j.mode !== "pathway") return null;
  if (j.folder) return j.folder;
  if (j.result && j.result.mine && j.result.mine.run) return j.result.mine.run;
  const p = j.params || {},
    none =
      !(p.changes && p.changes.length) &&
      !(p.carbon && p.carbon.descs && p.carbon.descs.length) &&
      !(p.transition && p.transition.length);
  return none ? "reference" : "run_" + j.id;
}
const MID = " " + String.fromCharCode(183) + " ";
const status = (j) =>
  j.status === "done"
    ? j.summary && j.summary.limit_hit
      ? '<span class="pill warn">time limit</span>'
      : '<span class="pill ok">optimal</span>'
    : j.status === "error"
      ? '<span class="pill bad">failed</span>'
      : j.status === "cancelled"
        ? '<span class="pill warn">stopped</span>'
        : `<span class="pill">${j.status}</span>`;

async function refreshJobs() {
  try {
    for (const j of await (await fetch("/jobs")).json()) {
      const old = store.jobs[j.id];
      store.jobs[j.id] = Object.assign(old || {}, j);
    }
  } catch (e) {}
  try {
    store.sweeps = {};
    for (const u of ["/sweeps", "/tornados"]) for (const j of await (await fetch(u)).json()) store.sweeps[j.id] = j;
  } catch (e) {}
}
const isSweep = (j) => j.kind === "sweep",
  kindOf = (j) => (isSweep(j) ? (j.params && j.params.tornado ? "tornado" : "sens") : j.mode);
/* ---------- light / dark mode: follows the system until the user chooses ---------- */
const MOON =
  '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
const SUN =
  '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
const isDark = () =>
  document.documentElement.dataset.theme
    ? document.documentElement.dataset.theme === "dark"
    : matchMedia("(prefers-color-scheme: dark)").matches;
function showTheme() {
  $("#theme").innerHTML = isDark() ? SUN : MOON;
}
try {
  const t = localStorage.getItem("esqc-theme");
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
} catch (e) {}
$("#theme").onclick = () => {
  const t = isDark() ? "light" : "dark";
  document.documentElement.dataset.theme = t;
  try {
    localStorage.setItem("esqc-theme", t);
  } catch (e) {}
  showTheme();
  route();
};
showTheme();
/* ---------- routing ---------- */
const latestDone = () =>
  Object.values(store.jobs)
    .filter((j) => j.status === "done")
    .sort((a, b) => b.created - a.created)[0]?.id;
function route() {
  const [, page = "run", arg, arg2] = (location.hash || "#/run").split("/");
  $$(".page").forEach((p) => p.classList.toggle("on", p.id === "page-" + page));
  $$(".top nav a").forEach((a) => a.classList.toggle("on", a.id === "n-" + page));
  if (page === "results") {
    renderResults(arg || latestDone(), arg2);
    refreshJobs().then(() => {
      if ((location.hash || "").split("/")[1] === "results") renderResults(arg || latestDone(), arg2);
    });
  }
  if (page === "history") {
    refreshJobs().then(renderHistory);
    renderHistory();
  }
  if (page === "about" && arg && arg.startsWith("g-")) {
    const t = document.getElementById(arg);
    if (t) t.scrollIntoView();
  }
  if (page === "params" && window.paramsRoute) paramsRoute();
  if (page === "sens" && window.sensRoute) sensRoute(arg);
  if (page === "tornado" && window.tornadoRoute) tornadoRoute(arg);
}
addEventListener("hashchange", route);

/* A number field that cannot go outside its range: a value above the maximum is brought back to it as it is typed (a value below the
   minimum when the field is left, so that "0.05" can still be typed on the way to a minimum of 0.0001). note(msg) shows why. */
function clampField(el, lo, hi, say) {
  el.min = lo;
  el.max = hi;
  const note = say && ((m) => setTimeout(() => say(m), 0)); // after the other input handlers, which clear the message line
  const fix = (final) => {
    const v = parseFloat(el.value);
    if (isNaN(v)) return;
    if (v > hi) {
      el.value = String(hi);
      note && note(`The maximum is ${hi}.`);
    } else if (v < lo && (final || v < 0)) {
      el.value = String(lo);
      note && note(`The minimum is ${lo}.`);
    } else note && note("");
  };
  el.oninput = () => fix(false);
  el.onchange = () => fix(true);
}

/* the reference values to show: in a pathway the model loads its own data file, which overrides some values (hurdle rate, discount rate...) */
function refTable(R, m) {
  return m === "pathway" && R.values_pathway && Object.keys(R.values_pathway).length ? R.values_pathway : R.values;
}
