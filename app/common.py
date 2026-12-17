"""Shared paths, config defaults and the tiny localhost client used by ctl.py and the settings panel."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

PORT = 47823
HEADER = "X-Claude-Mode"  # required on every request: blocks drive-by requests from web pages
HOME = os.path.join(os.path.expanduser("~"), ".claude-mode")
CONFIG_PATH = os.path.join(HOME, "config.json")
STATE_PATH = os.path.join(HOME, "state.json")
LOG_PATH = os.path.join(HOME, "claude-mode.log")
APP_DIR_FILE = os.path.join(HOME, "app_dir.txt")


def _installed_app_dir():
    """The app folder install.ps1 recorded. The plugin runs from Claude's plugin cache, but the
    background app, autostart and settings panel should always use this one copy."""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(APP_DIR_FILE, encoding="utf-8") as f:
            d = f.read().strip()
        if os.path.exists(os.path.join(d, "daemon.pyw")):
            return d
    except OSError:
        pass
    return here


APP_DIR = _installed_app_dir()

# Fixed GUID so repeated runs reuse one power plan instead of piling up copies.
PLAN_GUID = "6c1a0de5-3a1b-4c2d-9e8f-c1a0de000001"
BALANCED_GUID = "381b4222-f694-41f0-9685-ff5bb260df2e"

DEFAULT_NOTICE = "Claude is working on this PC.\nPlease don't press anything - the screens will turn off again in a moment."
_OLD_NOTICE_DE = "Claude arbeitet gerade an diesem PC.\nBitte nichts drücken – die Bildschirme gehen gleich wieder aus."

DEFAULTS = {
    "lang": "auto",               # "auto" (Windows language), "en" or "de"
    # "simple": any key / click / real mouse move ends Claude Mode.
    # "smart": only the unlock word ends it; other input shows a short notice, then screens go dark again.
    "mode": "smart",
    "unlock_word": "claude",
    "block_input": True,          # smart mode: swallow stray keys/clicks so they never reach a Claude chat
    "mouse_threshold_px": 40,     # movement within 1.5 s below this counts as a bump, not use
    "screen_off_delay_s": 3,      # wait before the screens go off (lets the command finish)
    "notice_s": 10,                # how long the "please don't touch" notice stays up
    "reblank_interval_s": 60,     # re-send "screens off" in case something woke them
    "notice_text": "",             # empty = built-in text in the UI language
    "power_plan": True,
    "cpu_min_percent": 5,
    "boost_mode": "efficient",    # "keep" = like normal, "efficient" = boost only when really needed
    "disk_off_min": 10,
    "pcie_aspm": False,           # small saving, but some network cards drop the link with it
    "usb_suspend": False,         # can suspend USB Wi-Fi sticks -> off by default
    "tray": True,                 # tray icon (needs pystray)
    "auto_afk_min": 0,            # 0 = off; otherwise start Claude Mode after N idle minutes
    "eco_processes": [],          # put these into Windows efficiency mode while active
    "close_processes": [],        # close these (gracefully) when Claude Mode starts
    # power model (CPU and NVIDIA GPU are measured; the rest is estimated - enter plug-meter values if you have them)
    "monitor_w": 25,              # watts per screen while on
    "monitor_w_each": [],         # optional: own value per screen, e.g. [25, 32]; missing ones use monitor_w
    "pc_rest_w": 30,              # mainboard, RAM, drives, fans
    "extra_w": 0,                 # other always-on devices on the same setup (speakers, lamp, hub ...)
    "psu_eff_percent": 87,        # power supply efficiency
    "price_ct": 35,               # electricity price in cent per kWh
    "sample_s": 10,               # how often the background app measures
    # schedule (off by default: smart mode locks the keyboard, so it must never start by surprise)
    "schedule_enabled": False,
    "schedule_days": [0, 1, 2, 3, 4],   # 0 = Monday
    "schedule_on": "07:30",
    "schedule_off": "",           # empty = stays on until you end it
}

# Never throttled or closed, whatever the user lists.
PROTECTED = {
    "claude.exe", "node.exe", "python.exe", "pythonw.exe", "py.exe", "pyw.exe", "powershell.exe",
    "pwsh.exe", "cmd.exe", "conhost.exe", "windowsterminal.exe", "openconsole.exe", "explorer.exe",
    "bash.exe", "git.exe", "code.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "svchost.exe",
    "lsass.exe", "services.exe", "system", "registry", "smss.exe", "wininit.exe",
}


def screens_on_w(cfg, n):
    """Watts of n screens while on: per-screen values first, monitor_w for the rest."""
    each = [float(x) for x in cfg.get("monitor_w_each") or []][:n]
    return sum(each) + (n - len(each)) * float(cfg["monitor_w"])


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    if cfg["notice_text"] == _OLD_NOTICE_DE:  # 1.0 stored the German default; let the language decide now
        cfg["notice_text"] = ""
    cfg["unlock_word"] = "".join(c for c in str(cfg["unlock_word"]).lower() if c.isalnum()) or "claude"
    return cfg


def save_config(cfg):
    os.makedirs(HOME, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: cfg.get(k, v) for k, v in DEFAULTS.items()}, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_PATH)


def request(cmd, arg="", timeout=10):
    """POST a command to the running daemon. Returns the JSON reply, or None if it is not running."""
    url = f"http://127.0.0.1:{PORT}/{cmd}" + (f"?{urllib.parse.quote(str(arg))}" if arg else "")
    req = urllib.request.Request(url, data=b"", method="POST", headers={HEADER: "1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return None
