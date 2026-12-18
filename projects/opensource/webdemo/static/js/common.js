/* Helpers shared by every page (loaded first): month names, chart palette, year chips, button feedback, dialogs, accessibility state. */
const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/* the order of the categories in every list: related ones follow each other (the three kinds of mobility together), the rest alphabetically */
const GROUP_ORDER = [
  "Electricity",
  "Heat",
  "Hydrogen, gas and fuels",
  "Mobility, private passenger",
  "Mobility, public passenger",
  "Mobility, freight",
  "Storage",
  "Carbon capture and storage",
  "Industry and materials",
  "Other technologies",
  "Grids and infrastructure",
  "Fossil fuels and uranium",
  "Biofuels and biomass",
  "Electricity, hydrogen and imports",
  "Renewable flows",
  "Carbon",
  "Chemicals and plastics",
];
const byGroup = (a, b) => {
  const i = GROUP_ORDER.indexOf(a),
    j = GROUP_ORDER.indexOf(b);
  return (i < 0 ? 99 : i) - (j < 0 ? 99 : j) || a.localeCompare(b);
};
const PALETTE = ["#2a78d6", "#e8833a", "#2f9e6f", "#a04fc4", "#d6a21e", "#d6455d", "#3aa7b8", "#7a8cff", "#8a6a4b", "#5e9c2b"];

/* the buttons of a list of years; a year in `off` is shown but cannot be chosen (historical), the others are selected when `on(y)` */
function yearChipsHtml(years, on, off = []) {
  return years
    .map((y) =>
      off.includes(y)
        ? `<button class="chip" data-y="${y}" disabled title="Historical year: it cannot be changed">${y}</button>`
        : `<button class="chip${on(y) ? " sel" : ""}" data-y="${y}">${y}</button>`
    )
    .join("");
}
/* the label of a button says "Added" for a moment, then goes back to what it was */
function flashButton(b, done = "Added", ms = 1100) {
  const was = b.dataset.label || (b.dataset.label = b.textContent);
  b.textContent = done;
  clearTimeout(b._flash);
  b._flash = setTimeout(() => (b.textContent = was), ms);
}

/* a mistake in a form is written next to the form (a message that stays until the next change), not in a toast that disappears */
function formError(id, msg) {
  const e = document.getElementById(id);
  if (!e) return toast(escHtml(msg));
  e.textContent = msg;
  return false;
}

/* ---------- dialogs in the style of the page (instead of the browser's prompt / confirm) ---------- */
function dialogBox(build) {
  return new Promise((resolve) => {
    const d = document.createElement("dialog");
    d.className = "esqc-dialog";
    d.innerHTML = build.html;
    document.body.append(d);
    const done = (v) => {
      d.close();
      d.remove();
      resolve(v);
    };
    d.addEventListener("cancel", (e) => {
      e.preventDefault();
      done(build.cancel);
    });
    build.wire(d, done);
    d.showModal();
    const f = d.querySelector("input,[data-ok]");
    f && f.focus();
  });
}
const escHtml = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
/* true when the user confirms; `danger` colours the confirm button */
function askConfirm(message, okLabel = "OK", danger = false) {
  return dialogBox({
    html: `<form method="dialog"><p>${escHtml(message)}</p><div class="dlg-btns"><button type="button" class="ghost" data-no>Cancel</button><button type="button" class="primary${danger ? " danger" : ""}" data-ok>${escHtml(okLabel)}</button></div></form>`,
    cancel: false,
    wire: (d, done) => {
      d.querySelector("[data-no]").onclick = () => done(false);
      d.querySelector("[data-ok]").onclick = () => done(true);
    },
  });
}
/* the text typed by the user, or null when cancelled */
function askText(message, value = "", placeholder = "", okLabel = "OK") {
  return dialogBox({
    html: `<form method="dialog"><label>${escHtml(message)}<input type="text" class="txt" maxlength="60" value="${escHtml(value)}" placeholder="${escHtml(placeholder)}" autocomplete="off"></label><div class="dlg-btns"><button type="button" class="ghost" data-no>Cancel</button><button type="submit" class="primary" data-ok>${escHtml(okLabel)}</button></div></form>`,
    cancel: null,
    wire: (d, done) => {
      d.querySelector("[data-no]").onclick = () => done(null);
      d.querySelector("form").onsubmit = (e) => {
        e.preventDefault();
        done(d.querySelector("input").value);
      };
    },
  });
}

/* ---------- accessibility: the on / off state of the toggle buttons is also given to assistive technologies ---------- */
(() => {
  let queued = false;
  const sync = () => {
    queued = false;
    document.querySelectorAll(".seg button, .chip:not(.add)").forEach((b) => {
      if (b.closest("[role=tablist],#pp-list")) return;
      const on = b.classList.contains("on") || b.classList.contains("sel");
      if (b.getAttribute("aria-pressed") !== String(on)) b.setAttribute("aria-pressed", on);
    });
  };
  const later = () => queued || ((queued = true), requestAnimationFrame(sync));
  new MutationObserver(later).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["class"] });
  later();
})();
