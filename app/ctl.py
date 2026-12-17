"""Command-line client for Claude Mode. Everything heavy (measuring, charts, tables) happens here and in
the background app, so the /cm command only has to pass a few lines on. Run `ctl.py help`."""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
from i18n import t  # noqa: E402

def help_text():
    lines = [
        ("/cm help <problem>", t("describe a problem in your own words -> matching command")),
        ("/cm", t("Claude Mode on/off")),
        ("/cm on [min]", t("on (optional: ends after min minutes) · /cm off · /cm test (60 s trial)")),
        ("/cm status [min]", t("power, load, network, top apps as one image (default 15 min)")),
        ("/cm report [min]", t("everything (status + apps + energy) in ONE image")),
        ("/cm apps [min]", t("task-manager overview over time (default 30 min)")),
        ("/cm energy [days]", t("kWh, cost, savings per day (default 7)")),
        ("/cm screen", t("screenshot of all screens")),
        ("/cm kill <app>", t("close an app gracefully (e.g. /cm kill steam)")),
        ("/cm schedule 07:30 [14:00] | off", t("weekday schedule on/off")),
        ("/cm set <key> <value> · /cm config", t("change/show a setting (e.g. /cm set mode simple)")),
        ("/cm setup", t("detect hardware, let Claude look up its power draw")),
        ("/cm rc [on|off] [all|N|text]", t("Remote Control for your other chats: list, or switch on/off")),
        ("/cm switch [account] [chats]", t("switch Claude account with Hotswitch, take this chat (and others) along")),
        ("/cm log [n] · /cm settings · /cm restart", t("recent events · settings window on the PC · restart app")),
    ]
    return "\n".join(f"{c:<20} {d}" for c, d in lines)


ALIASES = {"": "toggle", "an": "on", "ein": "on", "aus": "off", "einstellungen": "settings",
           "kalibrieren": "settings", "probe": "test", "?": "help", "stats": "status", "statut": "status",
           "s": "status", "screenshot": "screen", "bild": "screen", "energie": "energy", "strom": "energy",
           "plan": "schedule", "all": "report", "alles": "report", "r": "report", "zeitplan": "schedule", "close": "kill", "hilfe": "help", "cfg": "config"}


def pythonw():
    cand = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return cand if os.path.exists(cand) else sys.executable


def spawn(script):
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    args = [pythonw(), os.path.join(common.APP_DIR, script)]
    try:  # leave the caller's job object, so the app survives when the Claude session ends
        subprocess.Popen(args, creationflags=flags | 0x01000000, close_fds=True, cwd=common.APP_DIR)
    except OSError:
        subprocess.Popen(args, creationflags=flags, close_fds=True, cwd=common.APP_DIR)


def ensure_daemon():
    if common.request("status", timeout=2) is not None:
        return True
    spawn("daemon.pyw")
    for _ in range(40):
        time.sleep(0.25)
        if common.request("status", timeout=2) is not None:
            return True
    return False


def num(args, default, lo=1, hi=None):
    try:
        v = int(float(args[0])) if args else default
    except ValueError:
        v = default
    return max(lo, min(hi, v)) if hi else max(lo, v)


def image(path):
    if path:
        print(f"IMAGE: {path}")


def assist(problem, user_input, context):
    """The script could not work out what the user meant: hand it to Claude, who can look and ask."""
    me = os.path.abspath(__file__).replace("\\", "/")
    return (f"CLAUDE-ASSIST: {problem}\nUser typed: /cm {user_input}\n{context}\n"
            "Work out from the context above what the user most likely meant. In the user's language, say in one "
            "short line what you found and ask them to confirm, naming the exact /cm command you would run "
            "(if several fit, list the 2-3 best). Run nothing yet. After they confirm, run "
            f"`python \"{me}\" <that command without /cm>` and handle its output like a /cm result.")


def support(problem, details=""):
    """Something failed: hand it to Claude like a support case - diagnose, explain, offer the fix."""
    me = os.path.abspath(__file__).replace("\\", "/")
    log_tail = ""
    try:
        with open(common.LOG_PATH, encoding="utf-8") as f:
            log_tail = "".join(f.readlines()[-15:])
    except OSError:
        pass
    return (f"CLAUDE-SUPPORT: {problem}\n"
            + (f"Details: {details}\n" if details else "")
            + f"App folder: {common.APP_DIR}\nCLI: {me}\nLog: {common.LOG_PATH}\nConfig: {common.CONFIG_PATH}\n"
            + (f"Last log lines:\n{log_tail}" if log_tail else "Log: empty or missing.\n")
            + "Act like a support engineer: find the cause yourself (read the log and the code, run read-only checks), "
            "then tell the user in their language, in 2-3 short lines, what went wrong and how you would fix it. "
            "Fix it only after they say yes - unless it is a harmless step like starting the app again "
            f"(`python \"{me}\" start`). If the cause is a bug in Better Remote Control, say so and offer to fix the code.")


def cmd_set(args):
    cfg = common.load_config()
    if len(args) < 2:
        return t("Usage: /cm set <key> <value>. Keys:") + " " + ", ".join(common.DEFAULTS)
    key, raw = args[0], " ".join(args[1:])
    if key not in common.DEFAULTS:
        return assist(f"unknown setting '{key}'.", "set " + " ".join(args),
                      "Settings (key = current value): " + ", ".join(f"{k}={v!r}" for k, v in cfg.items()
                                                                     if k != "unlock_word"))
    d = common.DEFAULTS[key]
    try:
        if isinstance(d, bool):
            val = raw.lower() in ("1", "true", "an", "on", "ja", "yes")
        elif isinstance(d, int):
            val = int(float(raw))
        elif isinstance(d, list):
            val = [] if raw.lower() in ("-", "none", "leer", "aus") else [s.strip() for s in raw.split(",") if s.strip()]
            if key in ("schedule_days", "monitor_w_each"):
                val = [int(float(s)) for s in val]
        else:
            val = raw.replace("\\n", "\n")
    except ValueError:
        return assist(f"invalid value for '{key}'.", "set " + " ".join(args),
                      f"{key} expects a {type(d).__name__} (current: {cfg[key]!r}).")
    if key == "mode" and val not in ("smart", "simple"):
        return t("mode is 'smart' or 'simple'.")
    if key == "lang" and val not in ("auto", "en", "de"):
        return t("lang is 'auto', 'en' or 'de'.")
    if key == "unlock_word" and len("".join(c for c in val if c.isalnum())) < 4:
        return t("The unlock word needs at least 4 letters/digits.")
    cfg[key] = val
    common.save_config(cfg)
    r = common.request("reload") or {}
    return f"{key} = {val}. " + r.get("message", "")


def cmd_schedule(args):
    cfg = common.load_config()
    days = t("Mon Tue Wed Thu Fri Sat Sun").split()
    if not args:
        if not cfg["schedule_enabled"]:
            return t("Schedule is off. Set it: /cm schedule 07:30 [14:00]")
        return (t("Schedule: {days} on at {on}", days=" ".join(days[d] for d in cfg["schedule_days"]),
                  on=cfg["schedule_on"])
                + (t(", off at {off}", off=cfg["schedule_off"]) if cfg["schedule_off"]
                   else t(", stays on until you end it")) + ".")
    if args[0] in ("off", "aus"):
        cfg["schedule_enabled"] = False
    else:
        def hm(s):
            h, _, m = s.replace(".", ":").partition(":")
            return f"{int(h):02d}:{int(m or 0):02d}"
        try:
            cfg["schedule_on"] = hm(args[0])
            cfg["schedule_off"] = hm(args[1]) if len(args) > 1 else ""
        except ValueError:
            return assist("could not read the times.", "schedule " + " ".join(args),
                          "Format: /cm schedule <start HH:MM> [<end HH:MM>] | off. Days: Mon-Fri (setting schedule_days).")
        cfg["schedule_enabled"] = True
    common.save_config(cfg)
    common.request("reload")
    return cmd_schedule([])


def cmd_kill(args):
    if not args:
        return t("Usage: /cm kill <app>, e.g. /cm kill steam")
    name = args[0] if args[0].lower().endswith(".exe") else args[0] + ".exe"
    if name.lower() in common.PROTECTED:
        return t("{name} is protected and won't be closed.", name=name)
    r = subprocess.run(["taskkill", "/IM", name], capture_output=True, text=True, creationflags=0x08000000,
                       encoding="oem", errors="replace")
    if r.returncode == 0:
        return t("{name}: close requested ({n} windows/processes).", name=name, n=r.stdout.count(chr(10)) or 1)
    import csv
    import io
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, encoding="oem",
                         errors="replace", creationflags=0x08000000).stdout
    running = sorted({row[0] for row in csv.reader(io.StringIO(out)) if row and row[0].lower() not in common.PROTECTED})
    return assist(f"no running app called {name}.", "kill " + " ".join(args),
                  "Running programs: " + ", ".join(running))


INVENTORY_PS = r"""
$o=[ordered]@{}
$b=Get-CimInstance Win32_BaseBoard; $o.Mainboard="$($b.Manufacturer) $($b.Product)"
$o.CPU=(Get-CimInstance Win32_Processor).Name.Trim()
$o.GPU=((Get-CimInstance Win32_VideoController).Name -join ', ')
$o.RAM=((Get-CimInstance Win32_PhysicalMemory | % { "$($_.PartNumber.Trim()) $([math]::Round($_.Capacity/1GB))GB" }) -join ', ')
$o.Drives=((Get-PhysicalDisk | % { "$($_.FriendlyName) ($($_.MediaType))" }) -join ', ')
$o.Screens=((Get-CimInstance -Namespace root\wmi WmiMonitorID | % { (($_.ManufacturerName -ne 0|%{[char]$_}) -join '')+' '+(($_.UserFriendlyName -ne 0|%{[char]$_}) -join '') }) -join ', ')
$o.Audio=((Get-PnpDevice -PresentOnly -Class AudioEndpoint -EA 0 | ? Status -eq OK | % FriendlyName) -join ', ')
$o | ConvertTo-Json -Compress
"""


def cmd_setup():
    r = subprocess.run(["powershell", "-NoProfile", "-Command", INVENTORY_PS], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=0x08000000)
    try:
        inv = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return support("reading the hardware list failed.", (r.stderr or r.stdout).strip()[:400])
    cfg = common.load_config()
    lines = ["SETUP - detected hardware:"] + [f"- {k}: {v}" for k, v in inv.items() if v]
    lines.append(f"Current: monitor_w={cfg['monitor_w']} (per screen), monitor_w_each={cfg['monitor_w_each']}, "
                 f"pc_rest_w={cfg['pc_rest_w']} (board+RAM+drives+fans+USB, without CPU/GPU), "
                 f"extra_w={cfg['extra_w']} (other devices, e.g. speakers), psu_eff_percent={cfg['psu_eff_percent']}.")
    lines.append("SETUP-INSTRUCTIONS for Claude: use WebSearch to look up the typical power draw (idle/on) of the "
                 "screens, board, RAM, drives and audio devices. CPU and GPU are measured - don't look them up. "
                 "Then store the values with `python \"" + os.path.abspath(__file__).replace("\\", "/")
                 + "\" set <key> <value>` and show the user a short table device -> watts with sources, in their "
                 "language. Windows can't read the power supply: ask for its model if psu_eff_percent should be exact.")
    return "\n".join(lines)


def _chat_context(rows):
    return "Chats (newest first, RC switch | title): " + "; ".join(
        f"{'auto' if r.get('remoteControlUserEnabled') is None else ('on' if r['remoteControlUserEnabled'] else 'off')}"
        f" | {r.get('title') or '?'}" for r in rows[:60])


def cmd_rc(args):
    import sessions
    action = args[0].lower() if args and args[0].lower() in ("on", "off", "an", "aus") else ""
    action = {"an": "on", "aus": "off"}.get(action, action)
    sel = " ".join(args[1:] if action else args).strip()
    rows = sessions.current_sessions()
    if not rows:
        return t("No Claude Code sessions found on this PC.")
    if not action:
        shown = sessions.pick(rows, sel) if sel else rows[:15]
        if not shown:
            return assist(f"no chat title contains '{sel}'.", "rc " + " ".join(args), _chat_context(rows))
        lines = [t("Chats (newest first) - RC = Remote Control switch:")]
        for r in shown:
            flag = r.get("remoteControlUserEnabled")
            rc = "auto" if flag is None else ("on  " if flag else "off ")
            lines.append(f"RC {rc} · {(r.get('title') or '?')[:48]}")
        lines.append(t("auto = follows the app setting (new chats connect by themselves)."))
        lines.append(t("Switch on: /cm rc on all | /cm rc on 5 (newest 5) | /cm rc on <part of the title>"))
        return "\n".join(lines)
    targets = sessions.pick(rows, sel or "all")
    if not targets:
        return assist(f"no chat title contains '{sel}'.", "rc " + " ".join(args), _chat_context(rows))
    want = action == "on"
    # a missing flag means "app default": switch it explicitly either way (an "on" for a live link is a no-op)
    targets = [r for r in targets if r.get("remoteControlUserEnabled") is None or bool(r["remoteControlUserEnabled"]) != want]
    if not targets:
        return t("Nothing to do: all matching chats already have Remote Control {state}.", state=t(action))
    lines = [f"RC-INSTRUCTIONS: the user asked to turn Remote Control {action} for these {len(targets)} chats. "
             f"Call mcp__ccd_session_mgmt__set_remote_control once per line with enabled={str(want).lower()} "
             "(skip none, no other tools, no list_sessions). Then reply with one short line in the user's "
             "language: how many changed, and any that were refused."]
    lines += [f"{r['sessionId']} | {(r.get('title') or '?')[:60]}" for r in targets]
    return "\n".join(lines)


def cmd_switch(args):
    import sessions
    acc = sessions.hotswitch_accounts()
    if acc is None:
        return support("Hotswitch was not found or did not answer (it is needed for /cm switch).",
                       "Expected in ~/.claude/plugins/marketplaces/hotswitch/scripts or the plugin cache. "
                       "Project: github.com/HannesKapsch/claude-hotswitch")
    names = [a["name"] for a in acc.get("accounts", [])]
    if not args:
        return t("Accounts: {list} (active: {active}). Use: /cm switch <account> [other chats]",
                 list=", ".join(f"{a['name']} ({a.get('label', '')})" for a in acc["accounts"]), active=acc.get("active"))
    target = args[0]
    if target not in names:
        return assist(f"no saved account called '{target}'.", "switch " + " ".join(args),
                      "Accounts (name = shown as): " + ", ".join(f"{a['name']} = {a.get('label', '')}"
                                                                 for a in acc["accounts"]) + f"; active: {acc.get('active')}")
    if target == acc.get("active"):
        return t("'{a}' is already signed in.", a=target)
    extra = []
    rows = sessions.current_sessions()
    for sel in args[1:]:
        found = sessions.pick(rows, sel)
        if not found:
            return assist(f"no chat title contains '{sel}'.", "switch " + " ".join(args), _chat_context(rows))
        extra += [r for r in found if r not in extra]
    me = os.path.abspath(__file__).replace("\\", "/")
    lines = [
        f"SWITCH-INSTRUCTIONS: the user asked to switch the Claude account to '{target}' and take this chat"
        + (f" plus {len(extra)} other chats" if extra else "") + " along. Do exactly this:",
        "1. Call mcp__ccd_session_mgmt__get_session with session_id \"self\" and note its sessionId.",
    ]
    if extra:
        lines.append("2. Call mcp__ccd_session_mgmt__set_remote_control enabled=true for each of these "
                     "(so the switch is carried along): " + ", ".join(r["sessionId"] for r in extra))
    lines.append(f"3. Tell the user in one short line, in their language: Claude restarts now signed in as "
                 f"'{target}'; in about 30 s switch the account in the Claude app on the phone, then this chat "
                 "continues there. This chat ends here.")
    lines.append(f"4. As the very last step run: python \"{me}\" switch-go {target} <that sessionId> "
                 + " ".join(r["sessionId"] for r in extra))
    return "\n".join(lines)


def cmd_switch_go(args):
    import sessions
    if len(args) < 2:
        return "Usage: switch-go <account> <local_session_id> [more ids]"
    target, me, more = args[0], args[1], args[2:]
    entry = sessions.find(me)
    if not entry or not entry.get("cliSessionId"):
        return support("account switch cancelled: this chat's entry was not found on disk.", f"session id: {me}")
    extra_cli = [e["cliSessionId"] for e in (sessions.find(i) for i in more) if e and e.get("cliSessionId")]
    pending = {"account": target, "resume": extra_cli, "ts": time.time()}
    os.makedirs(common.HOME, exist_ok=True)
    with open(os.path.join(common.HOME, "pending-resume.json"), "w", encoding="utf-8") as f:
        json.dump(pending, f)
    r = sessions.hotswitch_transfer(target, entry["cliSessionId"])
    if r.returncode != 0:
        return support("Hotswitch could not start the account switch.", (r.stdout + r.stderr).strip()[:600])
    return t("Switching to '{a}' - Claude restarts in a moment.", a=target)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    argv = [a for a in sys.argv[1:] if a.strip()]
    first = argv[0].lower() if argv else ""
    args = argv[1:]
    cmd = ALIASES.get(first, first)
    if cmd.isdigit():  # "/cm 30" -> status for 30 min
        cmd, args = "status", [cmd]

    if cmd == "help":
        print(help_text())
        if args:
            print(f"HELP-QUESTION: {' '.join(args)}\nAnswer only with the matching /cm command (or 2-3) from the list "
                  "above and one short sentence each on what it does and why it fits, in the user's language. "
                  "Run nothing. If none fits, say so honestly and name the closest one.")
        return 0
    if cmd == "settings":
        spawn("settings.pyw")
        print(t("Opening the settings window on the PC."))
        return 0
    if cmd == "quit":
        r = common.request("quit") if common.request("status", timeout=2) else None
        print(r["message"] if r else t("The Claude Mode app is not running."))
        return 0
    known = {"rc", "switch", "switch-go", "setup", "report", "on", "off", "toggle", "status", "test", "start", "restart", "apps", "energy", "screen", "kill",
             "set", "config", "schedule", "log"}
    if cmd not in known:
        print(assist(f"'{first}' is not a /cm command.", " ".join(argv), "Commands:\n" + help_text()))
        return 2
    if cmd == "restart":
        was = (common.request("status", timeout=2) or {}).get("active")
        if common.request("status", timeout=2):
            common.request("quit")
            time.sleep(1.5)
    if not ensure_daemon():
        print(support("the background app does not start (no answer on 127.0.0.1:47823)."))
        return 1

    if cmd == "start":
        print(t("The Claude Mode app is running."))
    elif cmd == "restart":
        if was:
            common.request("on")
        print(t("Claude Mode app restarted (Claude Mode back on).") if was else t("Claude Mode app restarted."))
    elif cmd in ("on", "off", "toggle", "test"):
        r = common.request(cmd, args[0] if cmd == "on" and args else "")
        if r is None:
            print(support(f"the background app did not answer the '{cmd}' command."))
        elif not r.get("ok", True):
            print(support(f"the '{cmd}' command failed.", r.get("message", "")))
        else:
            print(r.get("message"))
    elif cmd == "status":
        import report
        text, path = report.status(num(args, 15, 1, 7 * 24 * 60), common.request("status"))
        print(text)
        image(path)
    elif cmd == "report":
        import report
        text, path = report.combined(num(args, 60, 1, 7 * 24 * 60), common.request("status"))
        print(text)
        image(path)
    elif cmd == "apps":
        import report
        text, path = report.apps(num(args, 30, 1, 7 * 24 * 60))
        print(text)
        image(path)
    elif cmd == "energy":
        import report
        text, path = report.energy(num(args, 7, 1, 7))
        print(text)
        image(path)
    elif cmd == "screen":
        import report
        text, path = report.screenshot()
        print(text)
        image(path)
    elif cmd == "setup":
        print(cmd_setup())
    elif cmd == "rc":
        print(cmd_rc(args))
    elif cmd == "switch":
        print(cmd_switch(args))
    elif cmd == "switch-go":
        print(cmd_switch_go(args))
    elif cmd == "kill":
        print(cmd_kill(args))
    elif cmd == "set":
        print(cmd_set(args))
    elif cmd == "config":
        cfg = common.load_config()
        cfg.pop("notice_text", None)
        cfg["unlock_word"] = "****"
        print(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))
    elif cmd == "schedule":
        print(cmd_schedule(args))
    elif cmd == "log":
        import report
        print(report.events(num(args, 10, 1, 100)))
    return 0


def run():
    try:
        return main()
    except SystemExit:
        raise
    except Exception as e:
        import traceback
        tb = traceback.format_exc().strip().splitlines()
        print(support(f"/cm {' '.join(sys.argv[1:])} crashed: {e!r}", "\n".join(tb[-12:])))
        return 1


if __name__ == "__main__":
    sys.exit(run())
