"""Optional tray icon for the Claude Mode background app (needs `pystray` + Pillow; skipped if missing).

Gray dot = off, orange ring = Claude Mode on. Double-click toggles; right-click opens the menu.
"""
import os
import subprocess
import sys
import threading

import common
from i18n import t

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:
    pystray = None

NO_WINDOW = 0x08000000


def _image(on):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=(217, 119, 87, 255) if on else (130, 130, 130, 255))
    if on:
        d.ellipse((20, 20, 44, 44), fill=(30, 30, 30, 255))
    return img


class Tray:
    def __init__(self, ctrl):
        self.ctrl = ctrl
        self.state = None
        M = pystray.MenuItem
        menu = pystray.Menu(
            M(lambda _: self.title(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            M(lambda _: t("Stop Claude Mode") if ctrl.active else t("Start Claude Mode"), self.toggle, default=True),
            M(lambda _: t("Trial run (60 s)"), lambda: self.bg(ctrl.call, "test")),
            M(lambda _: t("Show report"), lambda: self.bg(self.report)),
            M(lambda _: t("Settings"), lambda: self.bg(self.settings)),
            pystray.Menu.SEPARATOR,
            M(lambda _: t("Quit app"), lambda: self.bg(ctrl.call, "quit")),
        )
        self.icon = pystray.Icon("claude-mode", _image(False), "Claude Mode", menu)

    @staticmethod
    def bg(fn, *args):
        threading.Thread(target=fn, args=args, daemon=True).start()

    def title(self):
        latest = self.ctrl.sampler.latest if self.ctrl.sampler else {}
        watts = f" · ~{latest['total_w']:.0f} W" if latest.get("total_w") else ""
        if self.ctrl.active:
            return t("Claude Mode ON since {since}", since=self.ctrl.since) + watts
        return t("Claude Mode off") + watts

    def toggle(self, *_):
        self.bg(self.ctrl.call, "toggle")

    def report(self):
        exe = sys.executable.replace("pythonw.exe", "python.exe")
        r = subprocess.run([exe, os.path.join(common.APP_DIR, "ctl.py"), "report", "60"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        for line in r.stdout.splitlines():
            if line.startswith("IMAGE: "):
                os.startfile(line[7:].strip())

    def settings(self):
        subprocess.Popen([sys.executable, os.path.join(common.APP_DIR, "settings.pyw")], creationflags=NO_WINDOW)

    def start(self):
        threading.Thread(target=self.icon.run, daemon=True).start()

    def refresh(self):
        on = self.ctrl.active
        if on != self.state:
            self.state = on
            self.icon.icon = _image(on)
        self.icon.title = self.title()[:127]

    def stop(self):
        try:
            self.icon.stop()
        except Exception:
            pass


def create(ctrl):
    if pystray is None:
        _log("tray icon off: pystray not installed")
        return None
    if not common.load_config().get("tray", True):
        return None
    try:
        icon = Tray(ctrl)
        icon.start()
        _log("tray icon started")
        return icon
    except Exception as e:
        _log(f"tray icon failed: {e!r}")
        return None


def _log(msg):
    import time
    try:
        with open(common.LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass
