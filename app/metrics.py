"""Power and system sampler for Claude Mode (runs inside the background app, no matplotlib).

What is measured and what is estimated:
  * CPU package watts   - measured (Windows "Energy Meter" RAPL counter, no admin needed)
  * GPU watts           - measured (nvidia-smi), if an NVIDIA card is present
  * rest of the PC      - estimated (mainboard, RAM, drives, fans; configurable)
  * screens             - estimated (watts per screen from the settings; ~0.5 W when off)
  * wall power          - (CPU + GPU + rest) / PSU efficiency + screens
Everything lands in ~/.claude-mode/metrics.db (SQLite, 7 days).
"""
import ctypes
import os
import socket
import sqlite3
import subprocess
import threading
import time
from ctypes import wintypes

import common

try:
    import psutil
except ImportError:  # the sampler still records watts without it
    psutil = None

DB_PATH = os.path.join(common.HOME, "metrics.db")
RETENTION_S = 7 * 24 * 3600
STANDBY_SCREEN_W = 0.5
CREATE_NO_WINDOW = 0x08000000

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
  ts REAL PRIMARY KEY, dt REAL, cm INTEGER, screens_off INTEGER, screens INTEGER,
  cpu REAL, ram REAL, ram_gb REAL, gpu_util REAL, gpu_temp REAL,
  cpu_w REAL, gpu_w REAL, rest_w REAL, mon_w REAL, total_w REAL, saved_w REAL,
  net_down REAL, net_up REAL, disk_r REAL, disk_w REAL, ping_ms REAL);
CREATE TABLE IF NOT EXISTS procs (ts REAL, name TEXT, cpu REAL, ram_mb REAL, watts REAL);
CREATE INDEX IF NOT EXISTS procs_ts ON procs(ts);
CREATE TABLE IF NOT EXISTS events (ts REAL, text TEXT);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


def connect():
    os.makedirs(common.HOME, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


class _PdhValue(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("pad", wintypes.DWORD), ("value", ctypes.c_double)]


class CpuPower:
    """Reads CPU package power via PDH with the English counter path (works on German Windows)."""

    def __init__(self):
        self.ok = False
        try:
            self.pdh = ctypes.WinDLL("pdh")
            self.q, self.c = ctypes.c_void_p(), ctypes.c_void_p()
            if self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)) == 0 and \
                    self.pdh.PdhAddEnglishCounterW(self.q, r"\Energy Meter(RAPL_Package0_PKG)\Power", 0,
                                                   ctypes.byref(self.c)) == 0:
                self.pdh.PdhCollectQueryData(self.q)
                self.ok = True
        except OSError:
            pass

    def read(self):
        if not self.ok:
            return None
        self.pdh.PdhCollectQueryData(self.q)
        v = _PdhValue()
        if self.pdh.PdhGetFormattedCounterValue(self.c, 0x200, None, ctypes.byref(v)) != 0:
            return None
        return v.value / 1000.0  # mW -> W


def read_gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=power.draw,utilization.gpu,temperature.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=5, creationflags=CREATE_NO_WINDOW)
        parts = [p.strip() for p in r.stdout.strip().splitlines()[0].split(",")]
        return tuple(float(p) if p not in ("[N/A]", "") else None for p in parts[:3])
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
        return None, None, None


def ping_ms():
    t = time.perf_counter()
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=3):
            return (time.perf_counter() - t) * 1000
    except OSError:
        return -1.0


def screen_count():
    return max(1, ctypes.windll.user32.GetSystemMetrics(80))  # SM_CMONITORS


class Sampler(threading.Thread):
    """Samples every few seconds on its own thread, so a slow nvidia-smi never delays input handling."""

    def __init__(self, get_state, on_event=None):
        super().__init__(daemon=True)
        self.get_state = get_state            # -> (cm_active, screens_off)
        self.on_event = on_event
        self.latest = {}
        self.stop_flag = threading.Event()

    def run(self):
        try:
            self._run()
        except Exception as e:  # never take the daemon down
            try:
                with open(common.LOG_PATH, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + f"sampler stopped: {e!r}\n")
            except OSError:
                pass

    def _run(self):
        db = connect()
        cpu_pw = CpuPower()
        procs = {}
        last_net = last_disk = None
        last_t = time.monotonic()
        last_ping, ping_val, n = 0.0, None, 0
        last_prune = 0.0
        recent_cpu_w = []
        if psutil:
            psutil.cpu_percent(None)
            last_net, last_disk = psutil.net_io_counters(), psutil.disk_io_counters()
        while not self.stop_flag.wait(max(5, int(common.load_config().get("sample_s", 10)))):
            cfg = common.load_config()
            now_m = time.monotonic()
            # cap: after sleep/hibernate one sample must not be billed for the whole night
            dt = min(now_m - last_t, 3 * max(5, int(cfg.get("sample_s", 10))))
            last_t = now_m
            ts = time.time()
            cm, screens_off = self.get_state()
            cpu = ram = ram_gb = None
            net_down = net_up = disk_r = disk_w = None
            if psutil:
                cpu = psutil.cpu_percent(None)
                vm = psutil.virtual_memory()
                ram, ram_gb = vm.percent, vm.used / 2 ** 30
                net, disk = psutil.net_io_counters(), psutil.disk_io_counters()
                if last_net and dt > 0:
                    net_down = (net.bytes_recv - last_net.bytes_recv) / dt / 1024
                    net_up = (net.bytes_sent - last_net.bytes_sent) / dt / 1024
                if last_disk and disk and dt > 0:
                    disk_r = (disk.read_bytes - last_disk.read_bytes) / dt / 2 ** 20
                    disk_w = (disk.write_bytes - last_disk.write_bytes) / dt / 2 ** 20
                last_net, last_disk = net, disk
            cpu_w = cpu_pw.read()
            if cpu_w is None:  # no RAPL counter: rough estimate from load
                cpu_w = 12 + 0.6 * (cpu or 0)
            gpu_w, gpu_util, gpu_temp = read_gpu()
            screens = screen_count()
            on_w = common.screens_on_w(cfg, screens)
            mon_w = screens * STANDBY_SCREEN_W if screens_off else on_w
            saved_w = on_w - screens * STANDBY_SCREEN_W if screens_off else 0.0
            rest_w = float(cfg["pc_rest_w"])
            eff = max(0.5, min(1.0, float(cfg["psu_eff_percent"]) / 100))
            # extra devices are counted inside rest_w's column via total only; stored separately below
            extra_w = float(cfg.get("extra_w", 0))
            total_w = (cpu_w + (gpu_w or 0) + rest_w) / eff + mon_w + extra_w
            rest_w += extra_w * eff  # chart shows rest at the wall (rest_w / eff), so this keeps the stack == total

            if now_m - last_ping >= 60:
                last_ping = now_m
                new_ping = ping_ms()
                if cm and self.on_event and (new_ping < 0) != (ping_val is not None and ping_val < 0):
                    self.on_event("net_down" if new_ping < 0 else "net_up")
                ping_val = new_ping

            db.execute("INSERT OR REPLACE INTO samples VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (ts, dt, int(cm), int(screens_off), screens, cpu, ram, ram_gb, gpu_util, gpu_temp,
                        cpu_w, gpu_w, rest_w, mon_w, total_w, saved_w, net_down, net_up, disk_r, disk_w,
                        ping_val))
            n += 1
            recent_cpu_w = (recent_cpu_w + [cpu_w])[-360:]   # ~1 h
            if psutil and n % 3 == 1:
                floor = min(recent_cpu_w)
                db.execute("INSERT OR REPLACE INTO meta VALUES ('cpu_floor_w', ?)", (f"{floor:.1f}",))
                self._sample_procs(db, ts, procs, max(0.0, cpu_w - floor))
            if now_m - last_prune > 3600:
                last_prune = now_m
                cut = ts - RETENTION_S
                for t in ("samples", "procs", "events"):
                    db.execute(f"DELETE FROM {t} WHERE ts < ?", (cut,))
            db.commit()
            self.latest = {"total_w": total_w, "cpu_w": cpu_w, "gpu_w": gpu_w, "cpu": cpu, "ram": ram,
                           "ping_ms": ping_val, "screens": screens}

    def _sample_procs(self, db, ts, procs, cpu_w):
        """cpu_w here is only the part above the idle floor, split by each app's CPU share."""
        ncpu = psutil.cpu_count() or 1
        agg, seen = {}, set()
        for p in psutil.process_iter(["name", "memory_info"]):
            seen.add(p.pid)
            if p.pid not in procs:
                procs[p.pid] = p
                try:
                    p.cpu_percent(None)  # first call only primes the counter
                except psutil.Error:
                    pass
                continue
            try:
                c = procs[p.pid].cpu_percent(None) / ncpu
                name = (p.info["name"] or "?").removesuffix(".exe")
                mem = p.info["memory_info"].rss / 2 ** 20 if p.info["memory_info"] else 0
            except psutil.Error:
                continue
            if name in ("System Idle Process", "Idle"):
                continue
            a = agg.setdefault(name, [0.0, 0.0])
            a[0] += c
            a[1] += mem
        for pid in list(procs):
            if pid not in seen:
                del procs[pid]
        total_cpu = sum(v[0] for v in agg.values()) or 1
        top = sorted(agg.items(), key=lambda kv: (kv[1][0], kv[1][1]), reverse=True)[:12]
        top_ram = sorted(agg.items(), key=lambda kv: kv[1][1], reverse=True)[:6]
        rows = {name: v for name, v in top + top_ram}
        db.executemany("INSERT INTO procs VALUES (?,?,?,?,?)",
                       [(ts, name, v[0], v[1], cpu_w * v[0] / total_cpu if v[0] > 0 else 0.0)
                        for name, v in rows.items()])


def log_event(text):
    try:
        db = connect()
        db.execute("INSERT INTO events VALUES (?,?)", (time.time(), text))
        db.commit()
        db.close()
    except sqlite3.Error:
        pass
