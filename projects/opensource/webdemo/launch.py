"""One-click launcher: starts the local server (if needed) and opens the interface in an app-style window.
    python launch.py            (or double-click Start-EnergyScope.bat / start.sh)
The window's power button (top right) stops everything."""

import json
import os
import plistlib
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def python_exe():
    """The active virtual environment, else one inside the repository, else the interpreter running this script."""
    sub = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    if os.environ.get("VIRTUAL_ENV") and (Path(os.environ["VIRTUAL_ENV"]) / sub).is_file():
        return str(Path(os.environ["VIRTUAL_ENV"]) / sub)
    for d in (".venv312", ".venv", "venv"):
        p = ROOT / d / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if p.is_file():
            return str(p)
    return sys.executable


def up(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/jobs", timeout=1)
        return True
    except Exception:
        return False


def free_port(start=8000):
    for p in range(start, start + 20):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p


def app_browser():
    """A Chromium-based browser (Edge, Chrome, Chromium) can open the page as a standalone window, without tabs or address bar."""
    cands = [shutil.which(n) for n in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser")]
    for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")):
        if base:
            cands += [
                os.path.join(base, r)
                for r in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")
            ]
    for app in (
        "Google Chrome",
        "Microsoft Edge",
        "Brave Browser",
        "Chromium",
    ):  # macOS: system-wide or per-user Applications folder
        for base in ("/Applications", str(Path.home() / "Applications")):
            cands.append(f"{base}/{app}.app/Contents/MacOS/{app}")
    cands += [shutil.which(n) for n in ("brave-browser", "brave")]
    return next((c for c in cands if c and Path(c).is_file()), None)


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows: the server runs without a console window


APP_ID = "EnergyScopeQuebec.ES-QC"


def set_window_identity(hwnd, readback=False, write=True):
    """Windows: give the window its own taskbar identity (AppUserModelID) with a relaunch command, name and icon. Without it the window belongs
    to Edge's group, and pinning it pins Edge; with it, pinning keeps ES-QC with its icon and starts this launcher. Returns the id read back.
    """
    import ctypes
    from ctypes import POINTER, Structure, byref, c_ushort, c_ulong, c_ubyte, c_void_p, WINFUNCTYPE, HRESULT

    class GUID(Structure):
        _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", c_ubyte * 8)]

    class KEY(Structure):
        _fields_ = [("g", GUID), ("pid", c_ulong)]

    class PV(Structure):
        _fields_ = [
            ("vt", c_ushort),
            ("r1", c_ushort),
            ("r2", c_ushort),
            ("r3", c_ushort),
            ("p", c_void_p),
            ("q", c_void_p),
        ]

    def guid(s):
        import uuid

        u = uuid.UUID(s)
        g = GUID()
        g.a, g.b, g.c = u.time_low, u.time_mid, u.time_hi_version
        for i, x in enumerate(u.bytes[8:]):
            g.d[i] = x
        return g

    ctypes.windll.ole32.CoInitialize(None)
    ps = c_void_p()
    ctypes.windll.shell32.SHGetPropertyStoreForWindow.argtypes = [c_void_p, POINTER(GUID), POINTER(c_void_p)]
    if (
        ctypes.windll.shell32.SHGetPropertyStoreForWindow(
            hwnd, byref(guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")), byref(ps)
        )
        != 0
        or not ps.value
    ):
        return None
    vtbl = ctypes.cast(ctypes.cast(ps.value, POINTER(c_void_p))[0], POINTER(c_void_p))
    GetValue = WINFUNCTYPE(HRESULT, c_void_p, POINTER(KEY), POINTER(PV))(vtbl[5])
    SetValue = WINFUNCTYPE(HRESULT, c_void_p, POINTER(KEY), POINTER(PV))(vtbl[6])
    Commit = WINFUNCTYPE(HRESULT, c_void_p)(vtbl[7])
    Release = WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vtbl[2])
    g = guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")
    keep = []
    py = Path(python_exe())
    pyw = py.with_name("pythonw.exe") if py.with_name("pythonw.exe").is_file() else py
    vals = [
        (5, APP_ID),
        (2, f'"{pyw}" "{HERE / "launch.py"}"'),
        (4, "ES-QC"),
        (3, f"{HERE / 'assets' / 'icon.ico'},0"),
    ]  # id, relaunch command, name, icon
    for pid, text in (vals if write else []):
        buf = ctypes.create_unicode_buffer(text)
        keep.append(buf)
        pv = PV()
        pv.vt = 31
        pv.p = ctypes.cast(buf, c_void_p).value  # VT_LPWSTR
        SetValue(ps, byref(KEY(g, pid)), byref(pv))
    if write:
        Commit(ps)
    out = None
    if readback:
        out = {}
        for pid in (5, 2, 4, 3):
            pv = PV()
            GetValue(ps, byref(KEY(g, pid)), byref(pv))
            out[pid] = ctypes.wstring_at(pv.p) if pv.p else None
    Release(ps)
    return out


def set_window_icon(title="ES-QC", seconds=40):
    """Windows: the browser shows its own low-resolution icon in the taskbar; give the app window our .ico at the exact sizes Windows asks for."""
    if os.name != "nt":
        return
    import ctypes

    u = ctypes.windll.user32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # real icon sizes on scaled screens
    except Exception:
        pass
    ico = str(HERE / "assets" / "icon.ico")

    def load(metric):
        n = u.GetSystemMetrics(metric)
        return u.LoadImageW(None, ico, 1, n, n, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE

    big, small = load(11), load(49)  # SM_CXICON, SM_CXSMICON
    t0, hwnd_done = time.time(), 0
    while time.time() - t0 < seconds:
        h = u.FindWindowW("Chrome_WidgetWin_1", title)
        if h:
            u.SendMessageW(h, 0x80, 1, big)
            u.SendMessageW(h, 0x80, 0, small)  # WM_SETICON (big, small)
            if hwnd_done == 0:
                try:
                    set_window_identity(h)
                except Exception:
                    pass
            hwnd_done += 1
            if hwnd_done >= 6:
                return  # applied a few times: the browser may reset it while the page loads
        time.sleep(1.5 if not h else 2)


def fail(msg):
    """Stop with a clear message: in a dialog on Windows (the .bat launcher has no console), else on the terminal."""
    print(msg, file=sys.stderr)
    if sys.platform == "darwin":
        try:
            subprocess.run(
                [
                    "osascript",
                    "-e",
                    f'display dialog {json.dumps(msg)} with title "EnergyScope Quebec" buttons {{"OK"}} default button "OK" with icon stop',
                ]
            )
        except Exception:
            pass
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, msg, "EnergyScope Quebec", 0x10)
        except Exception:
            pass
    sys.exit(1)


PS_SHORTCUT = r"""
param($Target, $Args2, $Dir, $Icon, $AppId)
Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices; using System.Runtime.InteropServices.ComTypes;
public class LnkAppId {
  [StructLayout(LayoutKind.Sequential, Pack = 4)] public struct PROPERTYKEY { public Guid fmtid; public uint pid; }
  [StructLayout(LayoutKind.Explicit)] public struct PROPVARIANT { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr ptr; }
  [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPropertyStore { uint GetCount(out uint c); uint GetAt(uint i, out PROPERTYKEY k); uint GetValue(ref PROPERTYKEY k, out PROPVARIANT v); uint SetValue(ref PROPERTYKEY k, ref PROPVARIANT v); uint Commit(); }
  [ComImport, Guid("00021401-0000-0000-C000-000000000046")] class CShellLink {}
  public static void SetId(string lnk, string appId) {
    var link = new CShellLink();
    ((IPersistFile)link).Load(lnk, 2);
    var ps = (IPropertyStore)link;
    var key = new PROPERTYKEY(); key.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"); key.pid = 5;
    var pv = new PROPVARIANT(); pv.vt = 31; pv.ptr = Marshal.StringToCoTaskMemUni(appId);
    ps.SetValue(ref key, ref pv); ps.Commit();
    ((IPersistFile)link).Save(lnk, true);
  }
}
"@
$d = [Environment]::GetFolderPath('Desktop'); $lnk = Join-Path $d 'ES-QC.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $Target; $s.Arguments = $Args2; $s.WorkingDirectory = $Dir; $s.IconLocation = $Icon; $s.Save()
[LnkAppId]::SetId($lnk, $AppId)
"""


def create_shortcut():
    """Windows: an "ES-QC" shortcut with the icon on the desktop (python launch.py --shortcut). It carries the same AppUserModelID as the window,
    so pinning it to the taskbar pins ES-QC (not Edge) and the running window groups with the pinned icon."""
    import tempfile

    py = Path(python_exe())
    pyw = py.with_name("pythonw.exe") if py.with_name("pythonw.exe").is_file() else py
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "mk.ps1"
        f.write_text(PS_SHORTCUT, encoding="utf-8-sig")
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(f),
                str(pyw),
                f'"{HERE / "launch.py"}"',
                str(HERE),
                f"{HERE / 'assets' / 'icon.ico'},0",
                APP_ID,
            ],
            check=True,
        )
    print("Shortcut ES-QC created on the desktop. Pin it to the taskbar from there (right-click).")


APP_SCRIPT = """#!/bin/sh
# Starts ES-QC in the background; messages go to out/webdemo/launcher.log
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.juliaup/bin:$PATH"
cd {here}
PY=python3
for d in .venv312 .venv venv; do
  if [ -x {root}/$d/bin/python ]; then PY={root}/$d/bin/python; break; fi
done
mkdir -p ../out/webdemo
nohup "$PY" launch.py >> ../out/webdemo/launcher.log 2>&1 &
"""


def make_icns(png, dest):
    """Converts a PNG into an .icns with the tools of macOS (sips, iconutil). Returns False when they are not available."""
    sizes = {
        "icon_16x16.png": 16,
        "icon_16x16@2x.png": 32,
        "icon_32x32.png": 32,
        "icon_32x32@2x.png": 64,
        "icon_128x128.png": 128,
        "icon_128x128@2x.png": 256,
    }
    try:
        with tempfile.TemporaryDirectory() as d:
            iconset = Path(d) / "icon.iconset"
            iconset.mkdir()
            for name, px in sizes.items():
                cmd = ["sips", "-z", str(px), str(px), str(png), "--out", str(iconset / name)]
                subprocess.run(cmd, check=True, capture_output=True)
            subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(dest)], check=True, capture_output=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def create_macos_app(desk):
    """macOS: ES-QC.app on the desktop, with the icon and no Terminal window. Returns its path."""
    app = desk / "ES-QC.app"
    if app.exists():
        if not (app / "Contents" / "Info.plist").is_file():
            fail(f"{app} already exists and is not an ES-QC application: remove or rename it, then try again.")
        shutil.rmtree(app)  # the application created by an earlier run of this command
    macos, resources = app / "Contents" / "MacOS", app / "Contents" / "Resources"
    macos.mkdir(parents=True)
    resources.mkdir(parents=True)
    script = macos / "ES-QC"
    script.write_text(APP_SCRIPT.format(here=shlex.quote(str(HERE)), root=shlex.quote(str(ROOT))))
    script.chmod(0o755)
    has_icon = make_icns(HERE / "assets" / "icon.png", resources / "icon.icns")
    info = {
        "CFBundleName": "ES-QC",
        "CFBundleDisplayName": "ES-QC",
        "CFBundleIdentifier": APP_ID,
        "CFBundleExecutable": "ES-QC",
        "CFBundlePackageType": "APPL",
        "CFBundleVersion": "1",
        "CFBundleShortVersionString": "1.0",
    }
    if has_icon:
        info["CFBundleIconFile"] = "icon"
    with open(app / "Contents" / "Info.plist", "wb") as fh:
        plistlib.dump(info, fh)
    app.touch()  # makes the Finder read the icon again
    return app


def create_shortcut_unix():
    """macOS: ES-QC.app on the desktop (double-click). Linux: ES-QC.desktop with the icon."""
    desk = Path.home() / "Desktop"
    if not desk.is_dir():
        fail(f"No Desktop folder found in {Path.home()}.")
    start = HERE / "start.sh"
    if sys.platform == "darwin":
        f = create_macos_app(desk)
    else:
        f = desk / "ES-QC.desktop"
        f.write_text(
            chr(10).join(
                [
                    "[Desktop Entry]",
                    "Type=Application",
                    "Name=ES-QC",
                    "Comment=EnergyScope Quebec",
                    f"Exec={start}",
                    f"Icon={HERE / 'assets' / 'icon.png'}",
                    "Terminal=false",
                    "Categories=Science;",
                    "",
                ]
            )
        )
        f.chmod(0o755)
    print(f"Launcher {f.name} created on the desktop.")


def main():
    if sys.stdout is None or sys.stderr is None:  # pythonw / shortcut: no console, keep the messages in a file
        log = ROOT / "projects" / "opensource" / "out" / "webdemo"
        log.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(log / "launcher.log", "a", buffering=1, encoding="utf-8")
    if "--shortcut" in sys.argv:
        if os.name != "nt":
            return create_shortcut_unix()
        return create_shortcut()
    py = python_exe()
    for package in ("plotly", "juliacall"):
        if subprocess.run([py, "-c", f"import {package}"], capture_output=True, creationflags=NO_WINDOW).returncode:
            fail(
                f"Missing Python package '{package}' for {py}.\n\n"
                f'Install the project first:  pip install -e ".[julia]"  (from {ROOT}), then  pip install plotly'
            )
    sys.path.insert(0, str(HERE / "backend"))
    from find_julia import find_julia

    jl = find_julia()
    if not jl:
        fail(
            "Julia was not found, and the model needs it."
            "\n\nInstall Julia (https://julialang.org/downloads/), then start again."
            "\nIf Julia is installed in an unusual place, set the JULIA environment variable to the full path of julia.exe."
        )
    os.environ["JULIA"] = jl
    port = int(os.environ.get("PORT", 8000))
    server = None
    if not up(port):
        port = free_port(port)
        env = dict(
            os.environ, PORT=str(port), ESQC_AUTOQUIT="2"
        )  # safety net: quits 2 min after the last page went silent (never during a run)
        server = subprocess.Popen([py, str(HERE / "server.py")], env=env, cwd=HERE, creationflags=NO_WINDOW)
        for _ in range(60):
            if up(port):
                break
            if server.poll() is not None:
                if up(port):
                    break  # another copy was already starting: use it
                fail(
                    "The server did not start. Check that port 8000 is free and that the Python packages are installed."
                )
            time.sleep(0.5)
    url = f"http://localhost:{port}"
    b = app_browser()
    if b:
        profile = (
            ROOT / "projects" / "opensource" / "out" / "webdemo" / "browser_profile"
        )  # own profile: the app window never mixes with the user's browser
        subprocess.Popen([b, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1400,900", "--no-first-run"])
    else:
        webbrowser.open(url)
    print(f"EnergyScope Quebec running on {url}  (use the power button in the window, or Ctrl+C here, to stop)")
    if b and os.name == "nt":
        import threading

        t = threading.Thread(target=set_window_icon, daemon=True)
        t.start()
        if not server:
            t.join()
    if server:
        try:
            server.wait()
        except KeyboardInterrupt:
            server.terminate()


if __name__ == "__main__":
    main()
