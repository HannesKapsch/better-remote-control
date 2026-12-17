"""Claude Mode background app.

Runs invisibly, listens on 127.0.0.1 for on/off commands (from the /claude-mode command or the
settings panel) and while Claude Mode is active:
  * turns both screens off and keeps them off,
  * switches to a lean power plan (no sleep, low idle clocks, full power still available),
  * keeps the PC awake so Claude sessions and Remote Control keep running,
  * watches keyboard and mouse: simple mode wakes up on any real input, smart mode only on the
    unlock word and shows a short "please don't touch" notice for anything else.
"""
import ctypes
import csv
import io
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import metrics  # noqa: E402
from i18n import t  # noqa: E402
import i18n  # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

try:  # real pixel coordinates for the notice windows on mixed-DPI setups
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

CREATE_NO_WINDOW = 0x08000000
WM_QUIT = 0x0012
WM_SYSCOMMAND = 0x0112
SC_MONITORPOWER = 0xF170
HWND_BROADCAST = 0xFFFF
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSEMOVE = 0x200
CLICKS = {0x201, 0x204, 0x207, 0x20A, 0x20B, 0x20E}  # L/R/M down, wheel, X down, h-wheel
LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01
ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
MOUSEEVENTF_MOVE = 0x0001
MAGIC = 0xC1A0DE  # dwExtraInfo on our own synthetic input

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.SetThreadExecutionState.restype = wintypes.DWORD
kernel32.SetThreadExecutionState.argtypes = [wintypes.DWORD]


def log(msg):
    try:
        os.makedirs(common.HOME, exist_ok=True)
        if os.path.exists(common.LOG_PATH) and os.path.getsize(common.LOG_PATH) > 512_000:
            os.replace(common.LOG_PATH, common.LOG_PATH + ".old")
        with open(common.LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def run(args):
    r = subprocess.run(args, capture_output=True, text=True, creationflags=CREATE_NO_WINDOW,
                       encoding="utf-8", errors="replace")
    return r.returncode, r.stdout


def idle_seconds():
    lii = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0.0
    return ((kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0


def monitors_off():
    # PostMessage, not SendMessage: a hung window must not block us.
    user32.PostMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2)


def monitors_on():
    # SC_MONITORPOWER -1 is unreliable on modern Windows; a 1-pixel synthetic wiggle always works.
    user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, MAGIC)
    user32.mouse_event(MOUSEEVENTF_MOVE, ctypes.c_uint32(-1).value, 0, 0, MAGIC)


def load_state():
    try:
        with open(common.STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    os.makedirs(common.HOME, exist_ok=True)
    with open(common.STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f)


# ---------------------------------------------------------------- power plan

class PowerPlan:
    USB_SUB = "2a737441-1930-4402-8d77-b2bebba308a3"
    USB_SET = "48e6b7a6-50f5-4782-a5d4-53bb8f07e226"

    @staticmethod
    def active():
        _, out = run(["powercfg", "/getactivescheme"])
        m = re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F-]{27})", out)
        return m.group(1).lower() if m else None

    @classmethod
    def build(cls, cfg):
        """(Re)create the Claude Mode plan from 'Balanced' so every run starts from clean defaults."""
        g = common.PLAN_GUID
        if cls.active() == g:
            run(["powercfg", "/setactive", common.BALANCED_GUID])
        run(["powercfg", "/delete", g])
        code, out = run(["powercfg", "/duplicatescheme", common.BALANCED_GUID, g])
        if code != 0:
            log("could not create power plan: " + out.strip())
            return False
        run(["powercfg", "/changename", g, "Claude Mode", "Screens off, PC stays awake for Claude"])
        boost = {"keep": None, "efficient": 3}.get(cfg["boost_mode"])
        settings = [
            ("SUB_SLEEP", "STANDBYIDLE", 0),        # never sleep: Claude must keep running
            ("SUB_SLEEP", "HIBERNATEIDLE", 0),
            ("SUB_VIDEO", "VIDEOIDLE", 60),         # Windows itself blanks again after 1 min as a backup
            ("SUB_PROCESSOR", "PROCTHROTTLEMIN", int(cfg["cpu_min_percent"])),
            ("SUB_PROCESSOR", "PROCTHROTTLEMAX", 100),  # full power still available when needed
            ("SUB_DISK", "DISKIDLE", int(cfg["disk_off_min"]) * 60),
        ]
        if boost is not None:
            settings.append(("SUB_PROCESSOR", "PERFBOOSTMODE", boost))
        if cfg["pcie_aspm"]:
            settings.append(("SUB_PCIEXPRESS", "ASPM", 2))
        if cfg["usb_suspend"]:
            settings.append((cls.USB_SUB, cls.USB_SET, 1))
        for sub, key, val in settings:
            for kind in ("/setacvalueindex", "/setdcvalueindex"):
                run(["powercfg", kind, g, sub, key, str(val)])
        return True

    @classmethod
    def enter(cls, cfg, state):
        prev = cls.active()
        if prev and prev != common.PLAN_GUID:
            state["prev_scheme"] = prev
            save_state(state)  # saved before switching, so a crash can be undone at next start
        if cls.build(cfg):
            run(["powercfg", "/setactive", common.PLAN_GUID])

    @staticmethod
    def leave(state):
        prev = state.get("prev_scheme") or common.BALANCED_GUID
        if run(["powercfg", "/setactive", prev])[0] != 0:
            run(["powercfg", "/setactive", common.BALANCED_GUID])


# ---------------------------------------------------------------- background apps

class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
    _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]


def find_pids(names):
    wanted = {n.lower() if n.lower().endswith(".exe") else n.lower() + ".exe" for n in names}
    wanted -= common.PROTECTED
    if not wanted:
        return []
    _, out = run(["tasklist", "/FO", "CSV", "/NH"])
    pids = []
    for row in csv.reader(io.StringIO(out)):
        if len(row) > 1 and row[0].lower() in wanted:
            try:
                pids.append(int(row[1]))
            except ValueError:
                pass
    return pids


def set_eco(pid, on):
    PROCESS_SET_INFORMATION = 0x0200
    h = kernel32.OpenProcess(PROCESS_SET_INFORMATION, False, pid)
    if not h:
        return False
    try:
        st = PROCESS_POWER_THROTTLING_STATE(1, 1 if on else 0, 1 if on else 0)
        kernel32.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st))  # ProcessPowerThrottling
        kernel32.SetPriorityClass(h, 0x40 if on else 0x20)  # IDLE / NORMAL
        return True
    finally:
        kernel32.CloseHandle(h)


# ---------------------------------------------------------------- input hook

class InputHook(threading.Thread):
    """Low-level keyboard + mouse hook on its own thread. The callbacks only queue events and decide
    whether to swallow them, so they stay far below Windows' hook timeout."""

    def __init__(self, events, should_block):
        super().__init__(daemon=True)
        self.events = events
        self.should_block = should_block
        self.tid = None
        self.ready = threading.Event()
        self.swallowed_keys = set()
        self._kproc = HOOKPROC(self._kb)
        self._mproc = HOOKPROC(self._ms)
        self.hk = self.hm = None

    def _kb(self, code, wparam, lparam):
        if code == 0:
            k = KBDLLHOOKSTRUCT.from_address(lparam)
            injected = bool(k.flags & LLKHF_INJECTED)
            if not injected:
                down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                if down:
                    self.events.put(("key", k.vkCode))
                    if self.should_block():
                        self.swallowed_keys.add(k.vkCode)
                        return 1
                elif k.vkCode in self.swallowed_keys:  # only swallow key-ups whose key-down we ate
                    self.swallowed_keys.discard(k.vkCode)
                    return 1
            else:
                self.events.put(("injected", 0))
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _ms(self, code, wparam, lparam):
        if code == 0:
            m = MSLLHOOKSTRUCT.from_address(lparam)
            if m.flags & LLMHF_INJECTED or m.dwExtraInfo == MAGIC:
                if m.dwExtraInfo != MAGIC:
                    self.events.put(("injected", 0))
            else:
                self.events.put(("mouse", wparam, m.pt.x, m.pt.y))
                if self.should_block():
                    return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def run(self):
        self.tid = kernel32.GetCurrentThreadId()
        hmod = kernel32.GetModuleHandleW(None)
        self.hk = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kproc, hmod, 0)
        self.hm = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mproc, hmod, 0)
        if not self.hk or not self.hm:
            log(f"hook install failed: {ctypes.get_last_error()}")
        self.ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        for h in (self.hk, self.hm):
            if h:
                user32.UnhookWindowsHookEx(h)

    def stop(self):
        if self.tid:
            user32.PostThreadMessageW(self.tid, WM_QUIT, 0, 0)
        self.join(timeout=2)


# ---------------------------------------------------------------- notice overlay (tk main thread)

MONITORENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                     ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)


def monitor_rects():
    rects = []

    def cb(hmon, hdc, prc, data):
        r = prc.contents
        rects.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    return rects or [(0, 0, 1920, 1080)]


class Overlay:
    def __init__(self, root):
        self.root = root
        self.windows = []

    def show(self, text, sub):
        if self.windows:
            return
        for x, y, w, h in monitor_rects():
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.configure(bg="black")
            win.geometry(f"{w}x{h}+{x}+{y}")
            win.attributes("-topmost", True)
            frame = tk.Frame(win, bg="black")
            frame.place(relx=0.5, rely=0.5, anchor="center")
            tk.Label(frame, text="●  Claude Mode", fg="#d97757", bg="black",
                     font=("Segoe UI Semibold", 30)).pack(pady=(0, 18))
            tk.Label(frame, text=text, fg="white", bg="black", justify="center",
                     font=("Segoe UI", 20)).pack()
            tk.Label(frame, text=sub, fg="#777777", bg="black",
                     font=("Segoe UI", 12)).pack(pady=(28, 0))
            win.config(cursor="none")
            self.windows.append(win)

    def hide(self):
        for w in self.windows:
            w.destroy()
        self.windows = []


# ---------------------------------------------------------------- controller

class Controller(threading.Thread):
    """Owns all state. Runs on one long-lived thread, so SetThreadExecutionState stays in force."""

    def __init__(self, ui_queue):
        super().__init__(daemon=True)
        self.q = queue.Queue()
        self.ui = ui_queue
        self.cfg = common.load_config()
        self.active = False
        self.since = None
        self.armed_at = None          # input before this moment is ignored (lets the command finish)
        self.blanked = False
        self.notice_until = None
        self.reblank_at = None
        self.last_blank = 0.0
        self.test_until = None
        self.hook = None
        self.keybuf = ""
        self.last_key = 0.0
        self.moves = []               # (time, distance) for the 1.5 s movement window
        self.anchor = (0, 0)
        self.last_pt = None
        self.eco_pids = []
        self.reason = ""
        self.last_afk_check = 0.0
        self.timer_until = None       # wall-clock end for "/cm on 90"
        self.started_wall = None
        self.sched_done = {}          # "on"/"off" -> date it last fired
        self.sampler = None
        self.net_outages = 0
        self.recover_from_crash()

    # -- public API (any thread)
    def call(self, cmd, arg="", timeout=15):
        box, done = {}, threading.Event()
        self.q.put(("cmd", (cmd, arg), box, done))
        done.wait(timeout)
        return box.get("result", {"ok": False, "message": t("Timed out.")})

    # -- helpers
    def recover_from_crash(self):
        st = load_state()
        if st.get("active"):
            log("found unfinished Claude Mode from a previous run - restoring power plan")
            PowerPlan.leave(st)
            for pid in st.get("eco_pids", []):
                set_eco(pid, False)
            save_state({})

    def block_now(self):
        return (self.active and self.cfg["mode"] == "smart" and self.cfg["block_input"]
                and self.armed_at is not None and time.monotonic() >= self.armed_at)

    def status(self):
        return {
            "ok": True,
            "active": self.active,
            "mode": self.cfg["mode"],
            "since": self.since,
            "screens_off": self.active and self.blanked and not self.notice_until,
            "test": self.test_until is not None,
            "last_exit_reason": self.reason,
            "auto_afk_min": self.cfg["auto_afk_min"],
            "timer_until": time.strftime("%H:%M", time.localtime(self.timer_until)) if self.timer_until else None,
            "schedule": (f"{self.cfg['schedule_on']}-{self.cfg['schedule_off'] or '-'}"
                         if self.cfg["schedule_enabled"] else None),
            "now": self.sampler.latest if self.sampler else {},
            "net_outages": self.net_outages,
        }

    def activate(self, test=False, auto=False, minutes=None, source=""):
        if self.active:
            return {"ok": True, "message": t("Claude Mode is already on."), **self.status()}
        self.cfg = common.load_config()
        c = self.cfg
        state = {"active": True}
        save_state(state)
        if c["power_plan"]:
            PowerPlan.enter(c, state)
        kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        if c["close_processes"]:
            for name in c["close_processes"]:
                if name.lower() not in common.PROTECTED:
                    run(["taskkill", "/IM", name if name.lower().endswith(".exe") else name + ".exe"])
        self.eco_pids = []
        for pid in find_pids(c["eco_processes"]):
            if set_eco(pid, True):
                self.eco_pids.append(pid)
        state["eco_pids"] = self.eco_pids
        save_state(state)

        now = time.monotonic()
        self.active = True
        self.since = time.strftime("%H:%M")
        self.armed_at = now + max(1.0, float(c["screen_off_delay_s"]))
        self.blanked = False
        self.notice_until = None
        self.reblank_at = None
        self.test_until = now + 60 if test else None
        self.timer_until = time.time() + minutes * 60 if minutes else None
        self.started_wall = time.time()
        self.keybuf, self.moves, self.last_pt = "", [], None
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        self.anchor = (pt.x, pt.y)
        self.hook = InputHook(self.q, self.block_now)
        self.hook.start()
        self.hook.ready.wait(2)
        log(f"ON ({c['mode']}{', test' if test else ''}{', auto-afk' if auto else ''}{', ' + source if source else ''})")
        metrics.log_event(t("Claude Mode on") + (f" ({source})" if source else ""))
        delay = int(c["screen_off_delay_s"])
        warn = self.preflight()
        msg = t("Claude Mode is on ({mode} mode). Screens go off in {delay} s, power plan 'Claude Mode' "
                "active, PC stays awake.", mode=t("smart") if c["mode"] == "smart" else t("simple"), delay=delay)
        if test:
            msg += " " + t("Trial run: ends by itself after 60 s.")
        if self.timer_until:
            msg += " " + t("Ends automatically at {time}.", time=time.strftime('%H:%M', time.localtime(self.timer_until)))
        if warn:
            msg += " " + t("WARNING:") + " " + warn
        return {"ok": True, "message": msg, **self.status()}

    def deactivate(self, reason):
        if not self.active:
            return {"ok": True, "message": t("Claude Mode is already off."), **self.status()}
        if self.hook:
            self.hook.stop()
            self.hook = None
        self.ui.put(("hide",))
        st = load_state()
        if self.cfg["power_plan"]:
            PowerPlan.leave(st)
        for pid in self.eco_pids:
            set_eco(pid, False)
        self.eco_pids = []
        kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        save_state({})
        self.active = False
        self.test_until = self.notice_until = self.reblank_at = self.timer_until = None
        self.reason = reason
        monitors_on()
        hours = (time.time() - (self.started_wall or time.time())) / 3600
        n = metrics.screen_count()
        kwh = hours * max(0.0, common.screens_on_w(self.cfg, n) - n * metrics.STANDBY_SCREEN_W) / 1000
        ct = kwh * float(self.cfg["price_ct"])
        summary = t("Ran {dur} h, screens saved about {energy} ≈ {money}.",
                    dur=f"{int(hours)}:{int(hours * 60) % 60:02d}",
                    energy=f"{kwh * 1000:.0f} Wh" if kwh < 1 else f"{kwh:.2f} kWh",
                    money=f"{ct:.0f} ct" if ct < 100 else f"{ct / 100:.2f} €")
        if self.net_outages:
            summary += " " + t("Internet was down {n}×.", n=self.net_outages)
        self.net_outages = 0
        log(f"OFF ({reason}) {summary}")
        metrics.log_event(t("Claude Mode off ({reason}).", reason=reason) + " " + summary)
        return {"ok": True, "message": t("Claude Mode is off ({reason}).", reason=reason) + " " + summary, **self.status()}

    def preflight(self):
        """Things that would make Claude unreachable while the screens are dark."""
        problems = []
        _, out = run(["tasklist", "/FI", "IMAGENAME eq claude.exe", "/FO", "CSV", "/NH"])
        if "claude.exe" not in out.lower():
            problems.append(t("No Claude process is running - Remote Control can't reach this PC."))
        if metrics.ping_ms() < 0:
            problems.append(t("No internet."))
        return " ".join(problems)

    def note_net(self, text):
        if self.active and text == "net_down":
            self.net_outages += 1

    def blank(self):
        pt = wintypes.POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            self.anchor = (pt.x, pt.y)
        monitors_off()
        self.blanked = True
        self.last_blank = time.monotonic()
        self.reblank_at = None

    def show_notice(self):
        now = time.monotonic()
        if not self.notice_until:
            self.ui.put(("show", self.cfg["notice_text"] or t(common.DEFAULT_NOTICE),
                         t("To unlock: type the unlock word  ·  or /cm in Claude")))
        self.notice_until = now + float(self.cfg["notice_s"])

    # -- input handling
    def on_key(self, vk):
        now = time.monotonic()
        if now < self.armed_at:
            return
        if self.cfg["mode"] == "simple":
            self.deactivate(t("key pressed"))
            return
        ch = chr(vk).lower() if (0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A) else ""
        if now - self.last_key > 8:
            self.keybuf = ""
        self.last_key = now
        word = self.cfg["unlock_word"]
        self.keybuf = (self.keybuf + ch)[-len(word):] if ch else ""
        if self.keybuf == word:
            self.deactivate(t("unlock word typed"))
            return
        self.show_notice()

    def on_mouse(self, msg, x, y):
        now = time.monotonic()
        if now < self.armed_at:
            self.last_pt = (x, y)
            return
        smart = self.cfg["mode"] == "smart"
        if msg in CLICKS:
            if smart:
                self.show_notice()
            else:
                self.deactivate(t("mouse click"))
            return
        if msg != WM_MOUSEMOVE:
            return
        if self.block_now():  # cursor is pinned, so the hook point is the raw step from the anchor
            dist = abs(x - self.anchor[0]) + abs(y - self.anchor[1])
        else:
            lx, ly = self.last_pt or (x, y)
            dist = abs(x - lx) + abs(y - ly)
            self.last_pt = (x, y)
        self.moves = [(t, d) for t, d in self.moves if now - t < 1.5] + [(now, dist)]
        if sum(d for _, d in self.moves) >= int(self.cfg["mouse_threshold_px"]):
            self.moves = []
            if smart:
                self.show_notice()
            else:
                self.deactivate(t("mouse moved"))
        elif self.blanked and not self.notice_until:
            # a bump below the threshold may still have woken the screens: quietly blank again
            self.reblank_at = self.reblank_at or now + 2

    # -- loop
    def schedule_tick(self):
        c = self.cfg
        if not c["schedule_enabled"]:
            return
        lt = time.localtime()
        today, hm = time.strftime("%Y-%m-%d", lt), time.strftime("%H:%M", lt)
        # Start window: from the set time for up to 60 min, and only once nobody has typed for 2 min,
        # so the schedule never locks the keyboard in the middle of someone using the PC.
        on_min = int(c["schedule_on"][:2]) * 60 + int(c["schedule_on"][3:5]) if len(c["schedule_on"]) >= 5 else -1
        now_min = lt.tm_hour * 60 + lt.tm_min
        if (lt.tm_wday in c["schedule_days"] and 0 <= now_min - on_min <= 60
                and self.sched_done.get("on") != today and idle_seconds() >= 120):
            self.sched_done["on"] = today
            if not self.active:
                self.activate(source=t("schedule"))
        if c["schedule_off"] and hm == c["schedule_off"] and self.sched_done.get("off") != today:
            self.sched_done["off"] = today
            if self.active:
                self.deactivate(t("schedule"))

    def tick(self):
        now = time.monotonic()
        self.schedule_tick()
        if self.timer_until and time.time() >= self.timer_until and self.active:
            self.deactivate(t("timer ended"))
            return
        if not self.active:
            afk = int(self.cfg.get("auto_afk_min") or 0)
            if afk > 0 and now - self.last_afk_check > 5:
                self.last_afk_check = now
                if idle_seconds() >= afk * 60:
                    self.activate(auto=True, source="Auto-AFK")
            return
        if not self.blanked and now >= self.armed_at:
            self.blank()
        if self.notice_until and now >= self.notice_until:
            self.notice_until = None
            self.ui.put(("hide",))
            self.blank()
        if self.reblank_at and now >= self.reblank_at and not self.notice_until:
            self.blank()
        if (self.blanked and not self.notice_until
                and now - self.last_blank >= max(15, int(self.cfg["reblank_interval_s"]))):
            self.blank()
        if self.test_until and now >= self.test_until:
            self.deactivate(t("trial run ended"))

    def handle_cmd(self, cmd, arg=""):
        if cmd == "on":
            try:
                minutes = max(1, int(float(arg))) if arg else None
            except ValueError:
                minutes = None
            if self.active and minutes:
                self.timer_until = time.time() + minutes * 60
                return {"ok": True, "message": t("Timer set: ends at {time}.", time=time.strftime(
                    "%H:%M", time.localtime(self.timer_until))), **self.status()}
            return self.activate(minutes=minutes)
        if cmd == "test":
            return self.activate(test=True)
        if cmd == "off":
            return self.deactivate(t("ended by command"))
        if cmd == "off-user":
            return self.deactivate(t("key pressed"))
        if cmd == "toggle":
            return self.deactivate(t("ended by command")) if self.active else self.activate()
        if cmd == "status":
            return self.status()
        if cmd == "reload":
            i18n.reset()
            if not self.active:
                self.cfg = common.load_config()
            else:  # keep the running session's mode, take everything else (schedule, power model, ...)
                mode, word, block = self.cfg["mode"], self.cfg["unlock_word"], self.cfg["block_input"]
                self.cfg = common.load_config()
                self.cfg.update(mode=mode, unlock_word=word, block_input=block)
            return {"ok": True, "message": t("Settings loaded.") + (
                " " + t("Mode and unlock word apply from the next start of Claude Mode.") if self.active else ""),
                "deferred": self.active}
        if cmd == "screens-off":
            monitors_off()
            return {"ok": True, "message": t("Screens off (without Claude Mode).")}
        if cmd == "quit":
            if self.active:
                self.deactivate(t("app closed"))
            r = {"ok": True, "message": t("Claude Mode app closed.")}
            self.ui.put(("quit",))
            return r
        return {"ok": False, "message": t("Unknown command: {cmd}", cmd=cmd)}

    def run(self):
        while True:
            try:
                item = self.q.get(timeout=0.25)
            except queue.Empty:
                item = None
            try:
                if item:
                    kind = item[0]
                    if kind == "cmd":
                        _, (cmd, arg), box, done = item
                        box["result"] = self.handle_cmd(cmd, arg)
                        done.set()
                    elif self.active and kind == "key":
                        self.on_key(item[1])
                    elif self.active and kind == "mouse":
                        self.on_mouse(*item[1:])
                    elif self.active and kind == "injected" and self.blanked:
                        # Claude (computer use) or another tool sent input: let it work, blank again later
                        self.reblank_at = time.monotonic() + 10
                self.tick()
            except Exception as e:  # never let one bad event kill the controller
                log(f"error: {e!r}")
                if item and item[0] == "cmd":
                    item[2]["result"] = {"ok": False, "message": t("Error: {e}", e=e)}
                    item[3].set()


# ---------------------------------------------------------------- http + main

def make_handler(ctrl):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.headers.get(common.HEADER) != "1":
                self.send_error(403)
                return
            path, _, arg = self.path.strip("/").partition("?")
            from urllib.parse import unquote
            result = ctrl.call(path, unquote(arg))
            body = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.send_error(405)

        def log_message(self, *args):
            pass

    return Handler


class ResumeWatcher(threading.Thread):
    """After `/cm switch`: once Hotswitch has restarted Claude in the target account, open the other chats the
    user wanted to take along (claude://resume imports them into that account)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.path = os.path.join(common.HOME, "pending-resume.json")

    def run(self):
        import sessions
        ready_since = None
        while True:
            time.sleep(5)
            try:
                if not os.path.exists(self.path):
                    ready_since = None
                    continue
                with open(self.path, encoding="utf-8") as f:
                    p = json.load(f)
                if time.time() - p.get("ts", 0) > 900:
                    os.remove(self.path)
                    log("pending resume dropped (switch did not finish within 15 min)")
                    continue
                _, out = run(["tasklist", "/FI", "IMAGENAME eq claude.exe", "/FO", "CSV", "/NH"])
                ready = sessions.hotswitch_active() == p.get("account") and "claude.exe" in out.lower()
                if not ready or time.time() - p.get("ts", 0) < 20:
                    ready_since = None
                    continue
                ready_since = ready_since or time.time()
                if time.time() - ready_since < 20:  # let the app finish starting and open this chat first
                    continue
                os.remove(self.path)
                for cli in p.get("resume", []):
                    os.startfile(f"claude://resume?session={cli}")
                    time.sleep(4)
                msg = t("Account switch to '{a}' done, {n} more chats opened.", a=p.get("account"), n=len(p.get("resume", [])))
                log(msg)
                metrics.log_event(msg)
            except Exception as e:
                log(f"resume watcher: {e!r}")


class ExclusiveServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR would let a second instance bind the same port -> two input hooks.
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    try:
        server = ExclusiveServer(("127.0.0.1", common.PORT), None)
    except OSError:
        return  # already running
    os.makedirs(common.HOME, exist_ok=True)
    if not os.path.exists(common.CONFIG_PATH):
        common.save_config(common.DEFAULTS)
    ui_q = queue.Queue()
    ctrl = Controller(ui_q)
    server.RequestHandlerClass = make_handler(ctrl)
    ctrl.sampler = metrics.Sampler(
        lambda: (ctrl.active, ctrl.active and ctrl.blanked and not ctrl.notice_until),
        on_event=lambda key: (log(key), metrics.log_event(t("Internet down") if key == "net_down" else t("Internet back")),
                              ctrl.note_net(key)))
    ctrl.sampler.start()
    ctrl.start()
    ResumeWatcher().start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log(f"daemon started (pid {os.getpid()})")

    root = tk.Tk()
    root.withdraw()
    overlay = Overlay(root)
    import tray as tray_mod
    tray = tray_mod.create(ctrl)
    ticks = [0]

    def pump():
        try:
            while True:
                op = ui_q.get_nowait()
                if op[0] == "show":
                    overlay.show(op[1], op[2])
                elif op[0] == "hide":
                    overlay.hide()
                elif op[0] == "quit":
                    if tray:
                        tray.stop()
                    root.after(300, root.destroy)
        except queue.Empty:
            pass
        ticks[0] += 1
        if tray and ticks[0] % 40 == 0:  # every ~2 s
            try:
                tray.refresh()
            except Exception:
                pass
        root.after(50, pump)

    pump()
    try:
        root.mainloop()
    finally:
        if ctrl.active:
            ctrl.call("off")
        server.shutdown()
        log("daemon stopped")


if __name__ == "__main__":
    main()
