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
  // success: a quick rising arpeggio (G4, C5, E5) that rings out on the last note, like a confirmation; failure: two falling notes.
  // Sine waves, slow attack and a low-pass filter keep it soft and free of clipping.
  try {
    const A = window.AudioContext || window.webkitAudioContext,
      c = new A();
    c.resume && c.resume().catch(() => {});
    const t = c.currentTime,
      lp = c.createBiquadFilter();
    lp.type = "lowpass";
    lp.frequency.value = 1800;
    lp.connect(c.destination);
    const notes = ok
      ? [
          [392, 0, 0.5],
          [523.25, 0.11, 0.5],
          [659.25, 0.22, 1.5],
        ]
      : [
          [293.66, 0, 0.9],
          [220, 0.22, 1.3],
        ];
    notes.forEach(([f, dt, len]) => {
      const at = t + dt,
        o = c.createOscillator(),
        g = c.createGain();
      o.type = "sine";
      o.frequency.value = f;
      o.connect(g);
      g.connect(lp);
      g.gain.setValueAtTime(0, at);
      g.gain.linearRampToValueAtTime(ok ? 0.13 : 0.11, at + 0.025);
      g.gain.exponentialRampToValueAtTime(0.001, at + len);
      o.start(at);
      o.stop(at + len + 0.1);
    });
    setTimeout(() => c.close().catch(() => {}), 2500);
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
