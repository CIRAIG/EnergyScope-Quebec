/* ---------- end of run: a soft chime, a system notification and a mark in the tab title ---------- */
const NOTIFY = {
  on: (() => {
    try {
      return localStorage.getItem("esqc-notify") !== "off";
    } catch (e) {
      return true;
    }
  })(),
  unseen: 0,
  told: new Set(),
  base: document.title,
};
const BELL_ON =
  '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 17V11a6 6 0 0112 0v6l1.5 2h-15zM10 21h4"/></svg>';
const BELL_OFF =
  '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 17V11a6 6 0 019-5.2M18 11v6l1.5 2H8M10 21h4M4 4l16 16"/></svg>';
function showBell() {
  $("#bell").innerHTML = NOTIFY.on ? BELL_ON : BELL_OFF;
  $("#bell").title = NOTIFY.on
    ? "Sound and notification at the end of a run: on (click to turn off)"
    : "Sound and notification at the end of a run: off (click to turn on)";
}
function askNotifyPermission() {
  try {
    if (NOTIFY.on && "Notification" in window && Notification.permission === "default")
      Notification.requestPermission();
  } catch (e) {}
}
function chime(ok) {
  try {
    const A = window.AudioContext || window.webkitAudioContext,
      c = new A();
    c.resume && c.resume();
    const t = c.currentTime;
    (ok ? [659.25, 880] : [392, 311.13]).forEach((f, i) => {
      const o = c.createOscillator(),
        g = c.createGain();
      o.type = "sine";
      o.frequency.value = f;
      o.connect(g);
      g.connect(c.destination);
      g.gain.setValueAtTime(0, t + i * 0.18);
      g.gain.linearRampToValueAtTime(0.16, t + i * 0.18 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.001, t + i * 0.18 + 0.9);
      o.start(t + i * 0.18);
      o.stop(t + i * 0.18 + 1);
    });
    setTimeout(() => c.close(), 2000);
  } catch (e) {}
}
function notifyEnd(id, name, ok, link) {
  // id: the run (told once, whichever part of the page sees the end first), name: text, ok: no error, link: hash of the results
  if (!NOTIFY.on || NOTIFY.told.has(id)) return;
  NOTIFY.told.add(id);
  chime(ok);
  if (document.hidden) {
    NOTIFY.unseen++;
    document.title = `(${NOTIFY.unseen}) ES-QC`;
    try {
      if ("Notification" in window && Notification.permission === "granted") {
        const n = new Notification(ok ? "Run finished" : "Run failed", { body: name, tag: "esqc-end" });
        n.onclick = () => {
          window.focus();
          if (link) location.hash = link;
          n.close();
        };
      }
    } catch (e) {}
  }
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    NOTIFY.unseen = 0;
    document.title = NOTIFY.base;
  }
});
$("#bell").onclick = () => {
  NOTIFY.on = !NOTIFY.on;
  try {
    localStorage.setItem("esqc-notify", NOTIFY.on ? "on" : "off");
  } catch (e) {}
  showBell();
  if (NOTIFY.on) {
    askNotifyPermission();
    chime(true);
  }
};
showBell();
