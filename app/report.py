"""Renders the Claude Mode reports as PNGs (phone-friendly, dark) plus a compact text line.

Only ctl.py imports this, so the always-on background app never loads matplotlib.
"""
import os
import sqlite3
import time
from datetime import datetime

import common
import metrics
from i18n import t

OUT_DIR = os.path.join(common.HOME, "reports")
KEEP = 30

# Dark reference palette (validated categorical order), text inks, surfaces.
BG, PANEL, GRID = "#191919", "#202020", "#2e2e2e"
TEXT, TEXT2 = "#efefef", "#9c9c9c"
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23"]
OTHER = "#6b6b6b"
ACCENT = "#d97757"  # Claude Mode spans


def _db():
    if not os.path.exists(metrics.DB_PATH):
        return None
    db = sqlite3.connect(metrics.DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def _out(name):
    os.makedirs(OUT_DIR, exist_ok=True)
    files = sorted((f for f in os.listdir(OUT_DIR) if f.endswith(".png")),
                   key=lambda f: os.path.getmtime(os.path.join(OUT_DIR, f)))
    for f in files[:-KEEP]:
        try:
            os.remove(os.path.join(OUT_DIR, f))
        except OSError:
            pass
    return os.path.join(OUT_DIR, f"{name}-{datetime.now():%Y%m%d-%H%M%S}.png")


def _bucket(rows, keys, max_points=300):
    """Average rows into at most max_points time buckets (long ranges stay light and readable)."""
    if not rows:
        return []
    span = rows[-1]["ts"] - rows[0]["ts"]
    width = max(span / max_points, 1e-9)
    out, cur, start = [], [], None
    for r in rows:
        if start is None or r["ts"] - start >= width:
            if cur:
                out.append(_avg(cur, keys))
            cur, start = [], r["ts"]
        cur.append(r)
    if cur:
        out.append(_avg(cur, keys))
    return out


def _gaps(b, keys, limit_s):
    """Insert NaN rows where samples are missing (PC asleep, app stopped) so charts show a gap, not a slope."""
    out = []
    for prev, cur in zip([None] + b[:-1], b):
        if prev and cur["ts"] - prev["ts"] > limit_s:
            gap = {k: float("nan") for k in keys}
            gap.update(ts=prev["ts"] + 1, cm=0)
            out.append(gap)
        out.append(cur)
    return out


def _avg(group, keys):
    d = {"ts": group[len(group) // 2]["ts"]}
    for k in keys:
        vals = [g[k] for g in group if g[k] is not None]
        d[k] = sum(vals) / len(vals) if vals else None
    d["cm"] = max(g["cm"] for g in group)
    return d


def _fmt_dur(seconds):
    m = int(seconds // 60)
    return f"{m // 60}:{m % 60:02d} h" if m >= 60 else f"{m} min"


def _energy(rows, key):
    return sum((r[key] or 0) * (r["dt"] or 0) for r in rows) / 3600  # Wh


def _setup_mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG,
        "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "text.color": TEXT,
        "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.grid": True, "grid.color": GRID,
        "grid.linewidth": 0.8, "font.family": "Segoe UI", "font.size": 12,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.titlesize": 14, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "axes.titlecolor": TEXT, "legend.frameon": False, "legend.fontsize": 11,
    })
    return plt


def _time_axis(ax, minutes):
    import matplotlib.dates as mdates
    loc = mdates.AutoDateLocator(minticks=4, maxticks=7)
    ax.xaxis.set_major_locator(loc)
    fmt = mdates.ConciseDateFormatter(loc, show_offset=False)
    fmt.formats = ["%Y", "%b", "%d.", "%H:%M", "%H:%M", "%H:%M:%S"]
    fmt.zero_formats = ["", "%Y", t("%b %d"), t("%b %d"), "%H:%M", "%H:%M"]
    ax.xaxis.set_major_formatter(fmt)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)


def _legend_top(ax, ncol):
    ax.legend(loc="lower right", bbox_to_anchor=(1, 1.0), ncol=ncol, handlelength=1.2, columnspacing=1.0,
              borderaxespad=0.2)


def _money(eur):
    return f"{eur * 100:.0f} ct" if eur < 1 else f"{eur:.2f} €"


def _kwh(k):
    return f"{k * 1000:.0f} Wh" if k < 1 else f"{k:.2f} kWh"


def _shade_cm(ax, xs, cms):
    start = None
    for x, c in zip(xs + [None], cms + [0]):
        if c and start is None:
            start = x
        elif not c and start is not None:
            ax.axvspan(start, x or xs[-1], color=ACCENT, alpha=0.13, lw=0)
            start = None


def _kpis(fig, y, items):
    n = len(items)
    for i, (value, label) in enumerate(items):
        x = 0.05 + i * (0.92 / n)
        fig.text(x, y, value, fontsize=24, fontweight="bold", color=TEXT, va="top")
        fig.text(x, y - 0.03, label, fontsize=11, color=TEXT2, va="top")


def _status_line(st):
    if st is None:
        return t("App not running")
    if st.get("active"):
        bits = [t("Claude Mode ON since {since}", since=st.get("since")),
                t("screens off") if st.get("screens_off") else t("screens on")]
        if st.get("timer_until"):
            bits.append(t("ends {time}", time=st["timer_until"]))
        return " · ".join(bits)
    return t("Claude Mode off") + (" · " + t("last: {reason}", reason=st["last_exit_reason"])
                                   if st.get("last_exit_reason") else "")


def _today_saved(db):
    t0 = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    r = db.execute("SELECT SUM(saved_w*dt)/3600, SUM(total_w*dt)/3600, SUM(CASE WHEN cm THEN dt END) "
                   "FROM samples WHERE ts >= ?", (t0,)).fetchone()
    return (r[0] or 0) / 1000, (r[1] or 0) / 1000, r[2] or 0


def latest_procs(db, n=8):
    ts = db.execute("SELECT MAX(ts) FROM procs").fetchone()[0]
    if not ts:
        return []
    return db.execute("SELECT name, cpu, ram_mb, watts FROM procs WHERE ts = ? ORDER BY cpu DESC, ram_mb DESC "
                      "LIMIT ?", (ts, n)).fetchall()


# ---------------------------------------------------------------- recommendation

def _idle_min():
    import ctypes
    from ctypes import wintypes

    class LII(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    lii = LII(ctypes.sizeof(LII), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0
    return ((ctypes.windll.kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 60000


def recommendation(last, st, cfg):
    """Short verdict: what Claude Mode would save right now (screens only - the power plan adds a few W more)."""
    screens = last["screens"] or 1
    per = (common.screens_on_w(cfg, screens) - screens * metrics.STANDBY_SCREEN_W) / screens
    total = last["total_w"] or 1
    price = float(cfg["price_ct"])
    if st and st.get("active"):
        if st.get("net_outages"):
            return t("Heads-up: the internet was down {n}× since the start - Remote Control couldn't reach "
                     "the PC then.", n=st["net_outages"])
        if st.get("screens_off"):
            would = (last["total_w"] or 0) + screens * per
            return t("Claude Mode is saving ~{w} W right now (−{pct} %).", w=f"{screens * per:.0f}",
                     pct=f"{screens * per / would * 100:.0f}")
        return t("Claude Mode is on, but the screens are on right now.")
    save = screens * per
    pct = save / total * 100
    day_ct = save * 7 / 1000 * price  # a 7 h school day
    idle = _idle_min()
    verdict = (t("Recommendation: switch on - nobody has used the PC for {m} min.", m=f"{idle:.0f}") if idle >= 5
               else t("Worth it as soon as you leave."))
    return t("With Claude Mode ~{new} W instead of {old} W (−{pct} %, {w} W, ≈ {ct} ct per 7 h day).",
             new=f"{total - save:.0f}", old=f"{total:.0f}", pct=f"{pct:.0f}", w=f"{save:.0f}",
             ct=f"{day_ct:.0f}") + " " + verdict


# ---------------------------------------------------------------- status

def status(minutes, st, image=True):
    cfg = common.load_config()
    db = _db()
    head = _status_line(st)
    if db is None:
        return head + " | " + t("No measurements yet (the app measures every 10 s)."), None
    t0 = time.time() - minutes * 60
    rows = db.execute("SELECT * FROM samples WHERE ts >= ? ORDER BY ts", (t0,)).fetchall()
    if len(rows) < 3:
        return head + " | " + t("Not enough data for {m} min yet - please wait a moment.", m=minutes), None
    last = rows[-1]
    wh = _energy(rows, "total_w")
    avg_w = wh / max(1e-9, sum(r["dt"] or 0 for r in rows) / 3600)
    saved_kwh, used_kwh, cm_s = _today_saved(db)
    price = float(cfg["price_ct"]) / 100
    ping = last["ping_ms"]
    ping_txt = "offline" if ping is not None and ping < 0 else (f"{ping:.0f} ms" if ping else "–")
    text = (f"{head} | " + t("now ~{w} W (CPU {cpu} W, GPU {gpu} W measured)", w=f"{last['total_w']:.0f}",
                             cpu=f"{last['cpu_w']:.0f}", gpu=f"{last['gpu_w'] or 0:.0f}")
            + " | " + t("avg {w} W, {wh} Wh in {m} min", w=f"{avg_w:.0f}", wh=f"{wh:.0f}", m=minutes)
            + " | " + t("today {e} ≈ {money}, saved {s}", e=_kwh(used_kwh), money=_money(used_kwh * price),
                        s=_kwh(saved_kwh))
            + f" | CPU {last['cpu'] or 0:.0f} %, RAM {last['ram'] or 0:.0f} %, Internet {ping_txt}")
    rec = recommendation(last, st, cfg)
    text += "\n" + rec
    if not image:
        return text, None
    try:
        plt = _setup_mpl()
    except ImportError:
        return text + "\nCLAUDE-SUPPORT: no chart image - the Python package matplotlib is missing. Offer to install it " \
            "(`python -m pip install --user matplotlib`) and ask first.", None

    keys = ["cpu_w", "gpu_w", "rest_w", "mon_w", "total_w", "cpu", "ram", "gpu_util", "net_down", "net_up"]
    b = _bucket(rows, keys)
    width = (rows[-1]["ts"] - rows[0]["ts"]) / 300
    b = _gaps(b, keys, max(3 * float(cfg["sample_s"]), 3 * width))
    xs = [datetime.fromtimestamp(r["ts"]) for r in b]
    cms = [r["cm"] for r in b]
    eff = max(0.5, float(cfg["psu_eff_percent"]) / 100)

    fig = plt.figure(figsize=(9, 16), dpi=120)
    fig.text(0.05, 0.975, "●  Claude Mode", fontsize=22, fontweight="bold", color=ACCENT, va="top")
    fig.text(0.05, 0.948, f"{head}  ·  " + t("last {m} min", m=minutes) + f"  ·  {datetime.now().strftime(t('%b %d'))} {datetime.now():%H:%M}",
             fontsize=12, color=TEXT2, va="top")
    _kpis(fig, 0.915, [(f"{last['total_w']:.0f} W", t("now (at the wall, approx.)")),
                       (f"{avg_w:.0f} W", t("avg {m} min", m=minutes)),
                       (_money(used_kwh * price), t("today ({e})", e=_kwh(used_kwh))),
                       (_kwh(saved_kwh), t("saved today"))])

    fig.text(0.05, 0.852, rec, fontsize=12, color=TEXT, va="top", wrap=True,
             bbox=dict(boxstyle="round,pad=0.6", fc="#2a201c", ec=ACCENT, lw=1))
    gs = fig.add_gridspec(4, 1, left=0.1, right=0.95, top=0.79, bottom=0.30, hspace=0.6)

    ax = fig.add_subplot(gs[0:2])
    def v(x, f=1.0):
        return float("nan") if x != x else (x or 0) * f
    layers = [("CPU", [v(r["cpu_w"], 1 / eff) for r in b]),
              ("GPU", [v(r["gpu_w"], 1 / eff) for r in b]),
              (t("Rest of PC & devices*"), [v(r["rest_w"], 1 / eff) for r in b]),
              (t("Screens*"), [v(r["mon_w"]) for r in b])]
    ax.stackplot(xs, *[v for _, v in layers], colors=SERIES[:4], labels=[n for n, _ in layers],
                 edgecolor=BG, linewidth=1.5)
    _shade_cm(ax, xs, cms)
    ax.set_title(t("Power (W)"))
    ax.set_ylim(bottom=0)
    _legend_top(ax, 4)
    _time_axis(ax, minutes)
    ax.margins(x=0)

    ax = fig.add_subplot(gs[2])
    for i, (k, name) in enumerate([("cpu", "CPU"), ("gpu_util", "GPU"), ("ram", "RAM")]):
        ys = [r[k] for r in b]
        now = next((v for v in reversed(ys) if v is not None), None)
        ax.plot(xs, ys, color=SERIES[i], lw=2, label=f"{name} {now:.0f} %" if now is not None else name)
    _legend_top(ax, 3)
    _shade_cm(ax, xs, cms)
    ax.set_ylim(0, 100)
    ax.set_title(t("Load (%)"))
    _time_axis(ax, minutes)
    ax.margins(x=0)

    ax = fig.add_subplot(gs[3])
    ax.plot(xs, [r["net_down"] for r in b], color=SERIES[0], lw=2, label="Download")
    ax.plot(xs, [r["net_up"] for r in b], color=SERIES[1], lw=2, label="Upload")
    _shade_cm(ax, xs, cms)
    ax.set_ylim(bottom=0)
    ax.set_title(t("Network (KB/s)"))
    _legend_top(ax, 2)
    _time_axis(ax, minutes)
    ax.margins(x=0)

    procs = latest_procs(db, 7)
    y = 0.235
    fig.text(0.05, y, t("Top apps now"), fontsize=14, fontweight="bold", color=TEXT)
    y -= 0.022
    for col, x, ha in (("App", 0.05, "left"), ("CPU", 0.62, "right"), ("RAM", 0.80, "right"), ("~Watt", 0.95, "right")):
        fig.text(x, y, col, fontsize=11, color=TEXT2, ha=ha)
    for p in procs:
        y -= 0.019
        fig.text(0.05, y, p["name"][:34], fontsize=12, color=TEXT)
        fig.text(0.62, y, f"{p['cpu']:.1f} %", fontsize=12, color=TEXT, ha="right")
        fig.text(0.80, y, f"{p['ram_mb']:.0f} MB", fontsize=12, color=TEXT, ha="right")
        fig.text(0.95, y, f"{p['watts']:.1f}", fontsize=12, color=TEXT, ha="right")

    foot = (f"GPU {last['gpu_temp'] or 0:.0f} °C  ·  Internet {ping_txt}  ·  RAM {last['ram_gb'] or 0:.1f} GB  ·  "
            + t("Claude Mode today {d}", d=_fmt_dur(cm_s)))
    floor = db.execute("SELECT v FROM meta WHERE k='cpu_floor_w'").fetchone()
    if floor:
        foot += "  ·  " + t("CPU idle floor ~{w} W", w=f"{float(floor[0]):.0f}")
    fig.text(0.05, 0.03, foot, fontsize=11, color=TEXT2)
    fig.text(0.05, 0.012, t("CPU/GPU measured · * estimated (settings -> Energy) · PSU losses included · "
                            "orange area = Claude Mode"), fontsize=9, color=TEXT2)
    path = _out("status")
    fig.savefig(path)
    plt.close(fig)
    return text, path


# ---------------------------------------------------------------- apps

def apps(minutes):
    db = _db()
    if db is None:
        return t("No measurements yet."), None
    t0 = time.time() - minutes * 60
    rows = db.execute("SELECT ts, name, cpu, ram_mb, watts FROM procs WHERE ts >= ? ORDER BY ts", (t0,)).fetchall()
    if not rows:
        return t("No app data for {m} min yet (measured every 30 s).", m=minutes), None
    stamps = sorted({r["ts"] for r in rows})
    tot = {}
    for r in rows:
        acc = tot.setdefault(r["name"], [0.0, 0.0, 0.0])
        acc[0] += r["cpu"] / len(stamps)
        acc[1] = max(acc[1], r["ram_mb"])
        acc[2] += r["watts"] / len(stamps)
    ranked = sorted(tot.items(), key=lambda kv: kv[1][0], reverse=True)
    text = t("Top apps avg {m} min:", m=minutes) + " " + ", ".join(
        f"{n} {v[0]:.1f} % CPU/{v[1]:.0f} MB" for n, v in ranked[:6])
    try:
        plt = _setup_mpl()
    except ImportError:
        return text, None
    top = [n for n, _ in ranked[:5]]
    other = t("Other")
    series = {n: [] for n in top + [other]}
    by_ts = {}
    for r in rows:
        by_ts.setdefault(r["ts"], []).append(r)
    for ts in stamps:
        vals = {n: 0.0 for n in series}
        for r in by_ts[ts]:
            vals[r["name"] if r["name"] in top else other] += r["cpu"]
        for n in series:
            series[n].append(vals[n])
    xs = [datetime.fromtimestamp(ts) for ts in stamps]

    fig = plt.figure(figsize=(9, 13), dpi=120)
    fig.text(0.05, 0.975, "●  Claude Mode · Apps", fontsize=22, fontweight="bold", color=ACCENT, va="top")
    fig.text(0.05, 0.945, t("Task-manager overview · last {m} min", m=minutes) + f" · {datetime.now().strftime(t('%b %d'))} {datetime.now():%H:%M}",
             fontsize=12, color=TEXT2, va="top")
    ax = fig.add_axes([0.1, 0.58, 0.85, 0.3])
    ax.stackplot(xs, *series.values(), colors=SERIES[:len(top)] + [OTHER], labels=list(series),
                 edgecolor=BG, linewidth=1.5)
    ax.set_title(t("CPU share per app (%)"))
    ax.set_ylim(bottom=0)
    ax.legend(loc="upper left", ncol=3, bbox_to_anchor=(0, -0.1))
    _shade_cm(ax, xs, [0] * len(xs))
    _time_axis(ax, minutes)
    ax.margins(x=0)

    y = 0.47
    fig.text(0.05, y, t("Average of the last {m} min", m=minutes), fontsize=14, fontweight="bold")
    y -= 0.025
    for col, x, ha in (("App", 0.05, "left"), (t("CPU avg"), 0.6, "right"), ("RAM max", 0.79, "right"), (t("~Watt avg"), 0.95, "right")):
        fig.text(x, y, col, fontsize=11, color=TEXT2, ha=ha)
    for n, v in ranked[:16]:
        y -= 0.024
        fig.text(0.05, y, n[:34], fontsize=12)
        fig.text(0.6, y, f"{v[0]:.1f} %", fontsize=12, ha="right")
        fig.text(0.79, y, f"{v[1]:.0f} MB", fontsize=12, ha="right")
        fig.text(0.95, y, f"{v[2]:.1f}", fontsize=12, ha="right")
    fig.text(0.05, 0.015, t("Watts per app = share of the CPU power above the idle floor (estimate, without GPU)"),
             fontsize=9, color=TEXT2)
    path = _out("apps")
    fig.savefig(path)
    plt.close(fig)
    return text, path


# ---------------------------------------------------------------- energy (days)

def energy(days):
    cfg = common.load_config()
    price = float(cfg["price_ct"]) / 100
    db = _db()
    if db is None:
        return t("No measurements yet."), None
    t0 = time.time() - days * 86400
    rows = db.execute(
        "SELECT date(ts,'unixepoch','localtime') d, SUM(total_w*dt)/3600000, SUM(saved_w*dt)/3600000, "
        "SUM(CASE WHEN cm THEN dt ELSE 0 END)/3600.0, SUM(dt)/3600.0 FROM samples WHERE ts >= ? GROUP BY d ORDER BY d",
        (t0,)).fetchall()
    if not rows:
        return t("No measurements yet."), None
    used = sum(r[1] for r in rows)
    saved = sum(r[2] for r in rows)
    text = (t("Last {d} days: {e} ≈ {money} used (measured time), Claude Mode saved {s} ≈ {smoney}.", d=days,
              e=_kwh(used), money=_money(used * price), s=_kwh(saved), smoney=_money(saved * price)) + " "
            + ", ".join(f"{datetime.strptime(r[0], '%Y-%m-%d').strftime(t('%b %d'))}: {_kwh(r[1])}, CM {r[3]:.1f} h"
                        for r in rows[-7:]))
    try:
        plt = _setup_mpl()
    except ImportError:
        return text, None
    wd = t("Mon Tue Wed Thu Fri Sat Sun").split()
    labels = [f"{wd[d.weekday()]} {d.strftime(t('%d'))}" for d in (datetime.strptime(r[0], "%Y-%m-%d") for r in rows)]
    slots = max(7, len(rows)) - 0.5
    fig = plt.figure(figsize=(9, 11), dpi=120)
    fig.text(0.05, 0.975, "●  Claude Mode · " + t("Energy"), fontsize=22, fontweight="bold", color=ACCENT, va="top")
    fig.text(0.05, 0.945, t("last {d} days · price {p} ct/kWh", d=days, p=cfg["price_ct"]), fontsize=12, color=TEXT2, va="top")
    _kpis(fig, 0.9, [(_kwh(used), t("used")), (_money(used * price), t("cost")),
                      (_kwh(saved), t("saved")), (_money(saved * price), t("saved"))])
    ax = fig.add_axes([0.1, 0.47, 0.85, 0.33])
    xs = range(len(rows))
    ax.bar(xs, [r[1] for r in rows], color=SERIES[0], width=0.6, label=t("used"))
    ax.bar(xs, [r[2] for r in rows], bottom=[r[1] for r in rows], color=SERIES[2], width=0.6,
           label=t("saved (would have been used without Claude Mode)"), edgecolor=BG, linewidth=2)
    ax.set_xticks(list(xs), labels, rotation=0 if len(rows) <= 8 else 45)
    ax.set_title(t("kWh per day"))
    ax.set_xlim(-0.5, slots)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", bbox_to_anchor=(0, -0.12))
    ax.grid(axis="x", visible=False)
    ax = fig.add_axes([0.1, 0.08, 0.85, 0.22])
    ax.bar(xs, [r[3] for r in rows], color=ACCENT, width=0.6)
    ax.set_xticks(list(xs), labels, rotation=0 if len(rows) <= 8 else 45)
    ax.set_title(t("Hours in Claude Mode"))
    ax.set_xlim(-0.5, slots)
    ax.set_ylim(0, max(1, max(r[3] for r in rows) * 1.15))
    ax.set_axisbelow(True)
    ax.grid(axis="x", visible=False)
    path = _out("energy")
    fig.savefig(path)
    plt.close(fig)
    return text, path


# ---------------------------------------------------------------- screenshot

def screenshot():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # full-resolution grab on scaled displays
    except Exception:
        pass
    try:
        from PIL import ImageGrab
    except ImportError:
        return ("CLAUDE-SUPPORT: no screenshot - the Python package Pillow is missing. Offer to install it "
                "(`python -m pip install --user Pillow`) and ask first."), None
    img = ImageGrab.grab(all_screens=True)
    if img.width > 2400:
        img = img.resize((2400, int(img.height * 2400 / img.width)))
    path = _out("screen")
    img.save(path, optimize=True)
    return t("Screenshot of all screens ({w}×{h}).", w=img.width, h=img.height), path


def events(n):
    db = _db()
    if db is None:
        return t("No events yet.")
    rows = db.execute("SELECT ts, text FROM events ORDER BY ts DESC LIMIT ?", (n,)).fetchall()
    return "\n".join(f"{datetime.fromtimestamp(r[0]).strftime(t('%b %d'))} {datetime.fromtimestamp(r[0]):%H:%M}  {r[1]}"
                     for r in reversed(rows)) or t("No events yet.")


# ---------------------------------------------------------------- combined

def combined(minutes, st):
    """Status + apps + energy side by side in ONE image, so only one file has to be sent."""
    parts = [status(minutes, st), apps(max(minutes, 30)), energy(7)]
    texts = [txt for txt, _ in parts]
    paths = [p for _, p in parts if p]
    if not paths:
        return " | ".join(texts), None
    try:
        from PIL import Image
    except ImportError:
        return " | ".join(texts), paths[0]
    imgs = [Image.open(p).convert("RGB") for p in paths]
    h = max(i.height for i in imgs)
    sheet = Image.new("RGB", (sum(i.width for i in imgs), h), BG)
    x = 0
    for i in imgs:
        sheet.paste(i, (x, 0))
        x += i.width
    for p in paths:
        try:
            os.remove(p)
        except OSError:
            pass
    path = _out("report")
    sheet.save(path, optimize=True)
    return texts[0], path
