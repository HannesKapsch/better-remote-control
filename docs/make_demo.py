"""Renders the README images from SIMULATED data (no real machine data, every image is marked).

    python docs/make_demo.py

Scenario: Claude Mode on from 07:45 (school day), Claude doing builds now and then, two 25 W screens.
"""
import math
import os
import random
import sqlite3
import sys
import tempfile
import time as _time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))

import common  # noqa: E402
import metrics  # noqa: E402
import report  # noqa: E402

random.seed(7)
TODAY = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
NOW = TODAY + timedelta(hours=13, minutes=30)
CM_START = TODAY + timedelta(hours=7, minutes=45)
APPS = ["claude", "node", "chrome", "Discord", "Spotify", "explorer", "steamwebhelper", "Code"]


def build_db(path):
    db = sqlite3.connect(path)
    db.executescript(metrics.SCHEMA)
    t = NOW - timedelta(days=4)
    step = 60
    while t <= NOW:
        day_start = t.replace(hour=7, minute=45)
        day_end = t.replace(hour=14, minute=20)
        weekday = t.weekday() < 5
        cm = weekday and day_start <= t <= (NOW if t.date() == NOW.date() else day_end)
        evening = 17 <= t.hour < 22
        night = t.hour < 7 or t.hour >= 23
        if night and not cm:
            t += timedelta(seconds=step)
            continue  # PC off at night -> gap
        claude_busy = cm and (math.sin(t.timestamp() / 900) > 0.55)
        cpu = (12 if claude_busy else 2) + random.random() * 3 + (25 if evening else 0)
        gpu_util = (70 if evening else 2) + random.random() * 5
        cpu_w = 22 + cpu * 0.55
        gpu_w = (110 if evening else (9 if cm else 15)) + random.random() * 3
        screens_off = cm
        mon_w = 1.0 if screens_off else 50.0
        rest_w = 25.0
        total = (cpu_w + gpu_w + 22) / 0.85 + mon_w + 3
        saved = 49.0 if screens_off else 0.0
        db.execute("INSERT INTO samples VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (t.timestamp(), step, int(cm), int(screens_off), 2, cpu, 31 + random.random(), 9.8, gpu_util,
                    44 + gpu_util / 4, cpu_w, gpu_w, rest_w, mon_w, total, saved,
                    (40 if claude_busy else 3) + random.random() * 8, (25 if claude_busy else 2) + random.random() * 5,
                    0, 0, 18 + random.random() * 4))
        if True:
            shares = {"claude": 6 if claude_busy else 0.4, "node": 5 if claude_busy else 0.1,
                      "chrome": 8 if evening else 0.2, "Discord": 0.6, "Spotify": 0.5 if evening else 0.1,
                      "explorer": 0.2, "steamwebhelper": 3 if evening else 0.1, "Code": 0.3}
            ram = {"claude": 2300, "node": 640, "chrome": 1900, "Discord": 420, "Spotify": 310, "explorer": 330,
                   "steamwebhelper": 800, "Code": 900}
            tot = sum(shares.values())
            for a in APPS:
                c = shares[a] * (0.8 + random.random() * 0.4)
                db.execute("INSERT INTO procs VALUES (?,?,?,?,?)",
                           (t.timestamp(), a, c, ram[a], max(0.0, cpu_w - 22) * c / tot))
        t += timedelta(seconds=step)
    db.execute("INSERT INTO meta VALUES ('cpu_floor_w', '22')")
    db.commit()
    db.close()


class FakeDT(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


class FakeTime:
    @staticmethod
    def time():
        return NOW.timestamp()

    def __getattr__(self, name):
        return getattr(_time, name)


def watermark(path):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(path).convert("RGB")
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("seguisb.ttf", 22)
    except OSError:
        f = ImageFont.load_default()
    text = "SIMULATED EXAMPLE DATA"
    w = d.textlength(text, font=f)
    d.rounded_rectangle((im.width - w - 44, 18, im.width - 18, 58), 10, fill="#2a201c", outline="#d97757", width=2)
    d.text((im.width - w - 31, 25), text, fill="#efefef", font=f)
    im.save(path, optimize=True)


def notice_preview(path):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1600, 900), "black")
    d = ImageDraw.Draw(im)

    def font(name, size):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            return ImageFont.load_default()

    lines = [("●  Claude Mode", font("seguisb.ttf", 54), "#d97757", 300),
             ("Claude is working on this PC.", font("segoeui.ttf", 38), "white", 410),
             ("Please don't press anything - the screens will turn off again in a moment.", font("segoeui.ttf", 34), "white", 465),
             ("To unlock: type the unlock word  ·  or /cm in Claude", font("segoeui.ttf", 22), "#777777", 570)]
    for text, f, color, y in lines:
        d.text(((1600 - d.textlength(text, font=f)) / 2, y), text, fill=color, font=f)
    im.save(path, optimize=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    out = os.path.join(HERE, "img")
    os.makedirs(out, exist_ok=True)
    tmp = tempfile.mkdtemp()
    db_path = os.path.join(tmp, "demo.db")
    build_db(db_path)
    metrics.DB_PATH = db_path
    report.OUT_DIR = tmp
    report.datetime = FakeDT
    report.time = FakeTime()
    st = {"active": True, "since": "07:45", "screens_off": True, "net_outages": 0}
    cfg = common.load_config
    common.load_config = lambda: {**common.DEFAULTS, "lang": "en", "pc_rest_w": 22, "psu_eff_percent": 85, "extra_w": 3}
    try:
        jobs = [("status", lambda: report.status(360, st)), ("report", lambda: report.combined(360, st)),
                ("apps", lambda: report.apps(360)), ("energy", lambda: report.energy(4))]
        for name, job in jobs:
            text, p = job()
            dest = os.path.join(out, f"{name}.png")
            os.replace(p, dest)
            watermark(dest)
            print(name, "->", dest, "|", text.splitlines()[0][:90])
    finally:
        common.load_config = cfg
    notice_preview(os.path.join(out, "notice.png"))
    print("notice ->", os.path.join(out, "notice.png"))


if __name__ == "__main__":
    main()
