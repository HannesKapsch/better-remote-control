"""Claude Mode settings and calibration panel (tkinter, no extra packages)."""
import ctypes
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes
from tkinter import messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import i18n  # noqa: E402
from i18n import t  # noqa: E402

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

ACCENT = "#d97757"
STARTUP_LNK = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup\Claude Mode.lnk")
NO_WINDOW = 0x08000000


def pythonw():
    cand = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return cand if os.path.exists(cand) else sys.executable


def set_autostart(on):
    if on:
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
              "$s.TargetPath=$env:TGT;$s.Arguments='\"'+$env:ARG+'\"';$s.WorkingDirectory=$env:WD;"
              "$s.Description='Claude Mode background app';$s.Save()")
        env = dict(os.environ, LNK=STARTUP_LNK, TGT=pythonw(),
                   ARG=os.path.join(common.APP_DIR, "daemon.pyw"), WD=common.APP_DIR)
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, creationflags=NO_WINDOW)
    elif os.path.exists(STARTUP_LNK):
        os.remove(STARTUP_LNK)


def ensure_daemon():
    if common.request("status", timeout=1) is None:
        subprocess.run([sys.executable, os.path.join(common.APP_DIR, "ctl.py"), "start"],
                       creationflags=NO_WINDOW, capture_output=True)


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = common.load_config()
        root.title("Claude Mode – " + t('Settings'))
        root.minsize(620, 560)
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 16), foreground=ACCENT)
        style.configure("Hint.TLabel", foreground="#666666", font=("Segoe UI", 9))
        style.configure("Status.TLabel", font=("Segoe UI Semibold", 10))

        head = ttk.Frame(root, padding=(16, 12, 16, 0))
        head.pack(fill="x")
        ttk.Label(head, text="●  Claude Mode", style="Title.TLabel").pack(side="left")
        self.status_var = tk.StringVar(value="…")
        ttk.Label(head, textvariable=self.status_var, style="Status.TLabel").pack(side="right")

        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True, padx=12, pady=10)
        self.v = {}
        self.tab_general(nb)
        self.tab_calibrate(nb)
        self.tab_power(nb)
        self.tab_apps(nb)
        self.tab_schedule(nb)

        bar = ttk.Frame(root, padding=(12, 0, 12, 12))
        bar.pack(fill="x")
        ttk.Button(bar, text=t('Save'), command=self.save).pack(side="right")
        ttk.Button(bar, text=t('Start Claude Mode now'), command=lambda: self.cmd("on")).pack(side="left")
        ttk.Button(bar, text=t('Stop'), command=lambda: self.cmd("off")).pack(side="left", padx=6)

        threading.Thread(target=ensure_daemon, daemon=True).start()
        self.poll()

    # ---------- helpers
    def var(self, key, kind=tk.StringVar):
        val = self.cfg[key]
        if isinstance(val, list):
            val = "\n".join(val)
        if key == "notice_text":
            val = (val or t(common.DEFAULT_NOTICE)).replace("\n", "\\n")
        self.v[key] = kind(value=val)
        return self.v[key]

    def row(self, parent, r, label, widget, hint=None):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", pady=4, padx=(0, 12))
        widget.grid(row=r, column=1, sticky="we", pady=4)
        if hint:
            ttk.Label(parent, text=hint, style="Hint.TLabel", wraplength=520).grid(
                row=r + 1, column=0, columnspan=2, sticky="w", pady=(0, 6))

    def page(self, nb, title):
        f = ttk.Frame(nb, padding=16)
        f.columnconfigure(1, weight=1)
        nb.add(f, text=title)
        return f

    # ---------- tabs
    def tab_general(self, nb):
        f = self.page(nb, t('General'))
        mode = self.var("mode")
        box = ttk.Frame(f)
        ttk.Radiobutton(box, text=t('Smart (only the unlock word wakes it)'), value="smart", variable=mode).pack(anchor="w")
        ttk.Radiobutton(box, text=t('Simple (any key / mouse wakes it)'), value="simple", variable=mode).pack(anchor="w")
        self.row(f, 0, t('Mode'), box,
                 t('Smart: if someone presses keys while cleaning, a short notice appears and the screens go dark again. Only the unlock word (just type it blind) or /cm ends the mode.'))
        self.row(f, 2, t('Unlock word'), ttk.Entry(f, textvariable=self.var("unlock_word")),
                 t("Letters/digits only, case doesn't matter. Just type it on the keyboard - it isn't entered anywhere."))
        self.row(f, 4, "", ttk.Checkbutton(f, text=t('Block stray input in smart mode'),
                                           variable=self.var("block_input", tk.BooleanVar)),
                 t('Keeps random keys out of your Claude chats. Ctrl+Alt+Del always works in an emergency.'))
        self.row(f, 6, t('Screens off after (s)'), ttk.Spinbox(f, from_=1, to=60, textvariable=self.var("screen_off_delay_s")))
        self.row(f, 7, t('Notice duration (s)'), ttk.Spinbox(f, from_=2, to=60, textvariable=self.var("notice_s")))
        self.row(f, 8, t('Notice text'), ttk.Entry(f, textvariable=self.var("notice_text")),
                 t('Line break with \\n.'))
        self.row(f, 10, t('Auto-AFK after (min)'), ttk.Spinbox(f, from_=0, to=600, textvariable=self.var("auto_afk_min")),
                 t('0 = off. Otherwise Claude Mode starts by itself when nobody has used keyboard/mouse for that long.'))
        self.autostart = tk.BooleanVar(value=os.path.exists(STARTUP_LNK))
        self.row(f, 12, "", ttk.Checkbutton(f, text=t('Start the app in the background with Windows'),
                                            variable=self.autostart))
        self.row(f, 13, t('Language'), ttk.Combobox(f, state="readonly", values=["auto", "en", "de"],
                                                   textvariable=self.var("lang"), width=8),
                 t('auto = Windows display language. Takes effect after saving and reopening this window.'))

    def tab_calibrate(self, nb):
        f = self.page(nb, t('Calibration'))
        thr = self.var("mouse_threshold_px", tk.IntVar)
        scale_box = ttk.Frame(f)
        ttk.Scale(scale_box, from_=5, to=300, variable=thr, orient="horizontal",
                  command=lambda _=None: thr.set(int(float(thr.get())))).pack(side="left", fill="x", expand=True)
        ttk.Label(scale_box, textvariable=thr, width=5).pack(side="left", padx=6)
        self.row(f, 0, t('Mouse threshold (px)'), scale_box,
                 t('How far the mouse must move within 1.5 s to count as use. Smaller = more sensitive.'))
        ttk.Separator(f).grid(row=2, column=0, columnspan=2, sticky="we", pady=10)
        ttk.Label(f, text=t('1. Measure bumps'), font=("Segoe UI Semibold", 10)).grid(row=3, column=0, sticky="w")
        ttk.Label(f, text=t('Click “Measure”, then bump the desk and mouse for 5 seconds the way it would happen while cleaning. The threshold is then set with a safety margin.'),
                  wraplength=520, style="Hint.TLabel").grid(row=4, column=0, columnspan=2, sticky="w")
        self.measure_var = tk.StringVar(value="")
        mb = ttk.Frame(f)
        mb.grid(row=5, column=0, columnspan=2, sticky="w", pady=6)
        self.measure_btn = ttk.Button(mb, text=t('Measure (5 s)'), command=self.measure)
        self.measure_btn.pack(side="left")
        ttk.Label(mb, textvariable=self.measure_var).pack(side="left", padx=10)

        ttk.Separator(f).grid(row=6, column=0, columnspan=2, sticky="we", pady=10)
        ttk.Label(f, text=t('2. Trial run'), font=("Segoe UI Semibold", 10)).grid(row=7, column=0, sticky="w")
        ttk.Label(f, text=t('Saves and starts Claude Mode for 60 seconds. The screens go dark. Try random keys (the notice appears, screens go dark again), then the unlock word. The trial ends by itself after 60 s.'),
                  wraplength=520, style="Hint.TLabel").grid(row=8, column=0, columnspan=2, sticky="w")
        ttk.Button(f, text=t('Start trial run (60 s)'), command=self.test_run).grid(row=9, column=0, sticky="w", pady=6)

        ttk.Separator(f).grid(row=10, column=0, columnspan=2, sticky="we", pady=10)
        ttk.Label(f, text=t('Advanced'), font=("Segoe UI Semibold", 10)).grid(row=11, column=0, sticky="w")
        self.row(f, 12, t('Turn off again every (s)'),
                 ttk.Spinbox(f, from_=15, to=600, textvariable=self.var("reblank_interval_s")),
                 t('In case some program turns the screens back on.'))

    def tab_power(self, nb):
        f = self.page(nb, t('Energy'))
        self.row(f, 0, "", ttk.Checkbutton(f, text=t('Use the “Claude Mode” power plan'),
                                           variable=self.var("power_plan", tk.BooleanVar)),
                 t('Own plan based on “Balanced”: no sleep/hibernate (Claude keeps running), low idle clocks, full power still available under load. Your previous plan is restored when it ends.'))
        self.row(f, 2, t('Min. CPU clock (%)'), ttk.Spinbox(f, from_=0, to=100, textvariable=self.var("cpu_min_percent")))
        self.row(f, 3, "CPU-Boost", ttk.Combobox(f, state="readonly", values=["efficient", "keep"],
                                                 textvariable=self.var("boost_mode")),
                 t('efficient = boosts only when really needed (saves power, barely noticeable). keep = as usual.'))
        self.row(f, 5, t('Hard disks off after (min)'), ttk.Spinbox(f, from_=0, to=120, textvariable=self.var("disk_off_min")),
                 t('Only affects HDDs; SSDs handle this themselves. 0 = never.'))
        self.row(f, 7, "", ttk.Checkbutton(f, text=t('PCIe link power saving (ASPM) maximum'),
                                           variable=self.var("pcie_aspm", tk.BooleanVar)),
                 t('Saves a few watts on the GPU/PCIe. Some network cards lose the connection with it - then Remote Control would be gone. Test with a trial run first.'))
        self.row(f, 9, "", ttk.Checkbutton(f, text=t('USB power saving (selective suspend)'),
                                           variable=self.var("usb_suspend", tk.BooleanVar)),
                 t("Don't enable it if your PC is online through a USB Wi-Fi stick."))
        ttk.Separator(f).grid(row=11, column=0, columnspan=2, sticky="we", pady=10)
        self.row(f, 12, t('Watts per screen'), ttk.Spinbox(f, from_=1, to=200, textvariable=self.var("monitor_w")),
                 t("From your monitor's datasheet (typically 15-40 W). Used for /cm status and the savings."))
        self.row(f, 15, t('Rest of PC (W)'), ttk.Spinbox(f, from_=0, to=200, textvariable=self.var("pc_rest_w")),
                 t('Mainboard, RAM, drives, fans. CPU and GPU are really measured.'))
        self.each_var = tk.StringVar(value=", ".join(str(x) for x in self.cfg.get("monitor_w_each") or []))
        self.row(f, 14, t('Watts for each screen'), ttk.Entry(f, textvariable=self.each_var))
        self.row(f, 17, t('Other devices (W)'), ttk.Spinbox(f, from_=0, to=500, textvariable=self.var("extra_w")))
        self.row(f, 18, t('PSU efficiency (%)'), ttk.Spinbox(f, from_=60, to=100, textvariable=self.var("psu_eff_percent")))
        self.row(f, 19, t('Electricity price (ct/kWh)'), ttk.Spinbox(f, from_=1, to=200, textvariable=self.var("price_ct")))
        ttk.Label(f, text=t('Realistically: most of the saving comes from the screens (15-60 W each, depending on the model). The power plan usually saves only a few watts on the PC itself. The GPU idles by itself when the screens are off.'),
                  wraplength=520, style="Hint.TLabel").grid(row=21, column=0, columnspan=2, sticky="w", pady=(12, 0))

    def tab_apps(self, nb):
        f = self.page(nb, "Apps")
        f.rowconfigure(1, weight=1)
        f.rowconfigure(4, weight=1)
        ttk.Label(f, text=t('Efficiency mode (throttled, keep running) - one .exe per line:')).grid(row=0, column=0, columnspan=2, sticky="w")
        self.eco_text = tk.Text(f, height=5, font=("Consolas", 10))
        self.eco_text.insert("1.0", "\n".join(self.cfg["eco_processes"]))
        self.eco_text.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=4)
        ttk.Label(f, text=t('e.g. steam.exe, Discord.exe, chrome.exe. Reset when Claude Mode ends.'),
                  style="Hint.TLabel").grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text=t('Close on start - one .exe per line:')).grid(row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
        self.close_text = tk.Text(f, height=5, font=("Consolas", 10))
        self.close_text.insert("1.0", "\n".join(self.cfg["close_processes"]))
        self.close_text.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=4)
        ttk.Label(f, text=t('Closed normally (like the X button). Claude, terminals, Python, Node and Windows processes are never touched.'), wraplength=520, style="Hint.TLabel").grid(row=5, column=0, columnspan=2, sticky="w")

    def tab_schedule(self, nb):
        f = self.page(nb, t('Schedule'))
        self.row(f, 0, "", ttk.Checkbutton(f, text=t('Start Claude Mode automatically on a schedule'),
                                           variable=self.var("schedule_enabled", tk.BooleanVar)),
                 t('Note: in smart mode the keyboard is locked afterwards (the unlock word helps). Starts only once nobody has typed for 2 min. Also settable with /cm schedule 07:30 14:00.'))
        box = ttk.Frame(f)
        self.day_vars = []
        for i, d in enumerate(t("Mon Tue Wed Thu Fri Sat Sun").split()):
            v = tk.BooleanVar(value=i in self.cfg["schedule_days"])
            self.day_vars.append(v)
            ttk.Checkbutton(box, text=d, variable=v).pack(side="left", padx=(0, 6))
        self.row(f, 2, t('Days'), box)
        self.row(f, 3, "Start (HH:MM)", ttk.Entry(f, textvariable=self.var("schedule_on"), width=8))
        self.row(f, 4, t('End (HH:MM)'), ttk.Entry(f, textvariable=self.var("schedule_off"), width=8),
                 t('Leave empty = stays on until you end it (unlock word or /cm).'))

    # ---------- actions
    def collect(self):
        cfg = dict(self.cfg)
        for k, var in self.v.items():
            val = var.get()
            if isinstance(common.DEFAULTS[k], bool):
                val = bool(val)
            elif isinstance(common.DEFAULTS[k], int):
                try:
                    val = int(float(val))
                except (TypeError, ValueError):
                    val = common.DEFAULTS[k]
            elif k == "notice_text":
                val = str(val).replace("\\n", "\n")
                if val == t(common.DEFAULT_NOTICE):
                    val = ""  # keep following the UI language
            cfg[k] = val

        def lines(widget):
            return [s.strip() for s in widget.get("1.0", "end").replace(",", "\n").splitlines() if s.strip()]

        cfg["eco_processes"] = lines(self.eco_text)
        cfg["close_processes"] = lines(self.close_text)
        cfg["schedule_days"] = [i for i, v in enumerate(self.day_vars) if v.get()]
        try:
            cfg["monitor_w_each"] = [int(float(x)) for x in self.each_var.get().replace(";", ",").split(",") if x.strip()]
        except ValueError:
            raise ValueError(t('Watts for each screen: separate numbers with commas, e.g. 25, 32'))
        for k in ("schedule_on", "schedule_off"):
            hm = str(cfg[k]).strip().replace(".", ":")
            if hm:
                h, _, m = hm.partition(":")
                try:
                    hm = f"{int(h):02d}:{int(m or 0):02d}"
                except ValueError:
                    raise ValueError(t("Please enter the time '{v}' as HH:MM.", v=cfg[k]))
            cfg[k] = hm
        word = "".join(c for c in str(cfg["unlock_word"]).lower() if c.isalnum())
        if len(word) < 4:
            raise ValueError(t("The unlock word needs at least 4 letters/digits."))
        cfg["unlock_word"] = word
        return cfg

    def save(self, quiet=False):
        try:
            cfg = self.collect()
        except ValueError as e:
            messagebox.showerror("Claude Mode", str(e))
            return False
        common.save_config(cfg)
        self.cfg = common.load_config()
        set_autostart(self.autostart.get())
        i18n.reset()
        r = common.request("reload", timeout=3)
        if not quiet:
            msg = (r or {}).get("message", t('Saved. (The app is not running right now.)'))
            self.status_var.set(t('Saved ✓'))
            self.root.after(1500, self.poll_once)
            if r and r.get("deferred"):
                messagebox.showinfo("Claude Mode", msg)
        return True

    def cmd(self, c):
        if c != "off" and not self.save(quiet=True):
            return
        ensure_daemon()
        r = common.request(c) or {"message": t('No answer from the app.')}
        self.status_var.set(r.get("message", "")[:70])

    def test_run(self):
        if messagebox.askokcancel(t('Trial run'), t('The screens will go dark for up to 60 seconds.\n\nThen: try random keys, then type the unlock word.\nIf needed, the trial ends by itself after 60 s.')):
            self.cmd("test")

    def measure(self):
        self.measure_btn.state(["disabled"])
        pt = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        start, end, samples = (pt.x, pt.y), time.monotonic() + 5, []
        last = start

        def step():
            nonlocal last
            p = wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
            now = time.monotonic()
            samples.append((now, abs(p.x - last[0]) + abs(p.y - last[1])))
            last = (p.x, p.y)
            # worst 1.5 s window, the same measure the background app uses
            worst = max(sum(d for ts, d in samples if t0 - 1.5 < ts <= t0) for t0, _ in samples)
            if now < end:
                self.measure_var.set(t("running … {s} s   (strongest bump: {px} px)", s=f"{end - now:0.1f}", px=worst))
                self.root.after(20, step)
            else:
                suggestion = max(20, min(300, worst * 2 + 15))
                self.v["mouse_threshold_px"].set(suggestion)
                self.measure_var.set(t("Bumps up to {px} px -> threshold set to {thr} px (don't forget to save)", px=worst, thr=suggestion))
                self.measure_btn.state(["!disabled"])

        step()

    def poll_once(self):
        def work():
            r = common.request("status", timeout=1)
            if r is None:
                text = t("App not running")
            elif r.get("active"):
                text = t("ON since {since}", since=r.get("since")) + (" (" + t("trial run") + ")" if r.get("test") else "")
            else:
                text = t("Ready (off)")
            self.root.after(0, lambda: self.status_var.set(text))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        self.poll_once()
        self.root.after(2500, self.poll)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
