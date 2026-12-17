"""Read-only access to the Claude Desktop app's local Code-session entries and to Hotswitch.

Used by `/cm rc` (which sessions have Remote Control off) and `/cm switch` (switch account with Hotswitch and
take sessions along). Nothing here writes to Claude's files: turning Remote Control on/off is done by Claude
through the desktop app's own session tool, account switching by Hotswitch.
"""
import glob
import json
import os
import subprocess

LOCAL = os.environ.get("LOCALAPPDATA", "")
APPDATA = os.environ.get("APPDATA", "")
DATA_CANDIDATES = [
    os.path.join(LOCAL, "Claude-Data", "claude_pzs8sxrjxfjjc"),                                 # Store app, data moved
    os.path.join(LOCAL, "Packages", "Claude_pzs8sxrjxfjjc", "LocalCache", "Roaming", "Claude"),  # Store app
    os.path.join(APPDATA, "Claude"),                                                             # classic installer
]
HOTSWITCH_HOME = os.environ.get("HOTSWITCH_HOME") or os.path.join(os.path.expanduser("~"), ".claude-hotswitch")


def data_root():
    for d in DATA_CANDIDATES:
        if os.path.isdir(os.path.join(d, "claude-code-sessions")):
            return d
    return None


def app_locale():
    """The Claude app's language setting (e.g. 'de-DE'), or ''."""
    root = data_root()
    try:
        with open(os.path.join(root, "config.json"), encoding="utf-8") as f:
            return json.load(f).get("locale", "") or ""
    except (OSError, ValueError, TypeError):
        return ""


def _entries():
    root = data_root()
    if not root:
        return []
    out = []
    for path in glob.glob(os.path.join(root, "claude-code-sessions", "*", "*", "local_*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                e = json.load(f)
        except (OSError, ValueError):
            continue
        e["_path"] = path
        e["_account"] = path.split(os.sep)[-3]
        out.append(e)
    return out


def current_sessions():
    """Session entries of the signed-in account (the account folder with the most recent activity),
    newest first, archived ones left out."""
    entries = _entries()
    if not entries:
        return []
    newest = max(entries, key=lambda e: e.get("lastActivityAt") or 0)["_account"]
    rows = [e for e in entries if e["_account"] == newest and not e.get("isArchived")]
    return sorted(rows, key=lambda e: e.get("lastActivityAt") or 0, reverse=True)


def find(local_id):
    for e in _entries():
        if e.get("sessionId") == local_id:
            return e
    return None


def pick(rows, selector):
    """selector: 'all' | a number (most recent N) | text matched against the title | a local_ id."""
    if not selector or selector == "all":
        return rows
    if selector.isdigit():
        return rows[:int(selector)]
    if selector.startswith("local_"):
        return [r for r in rows if r.get("sessionId") == selector]
    s = selector.lower()
    return [r for r in rows if s in (r.get("title") or "").lower()]


# ---------------------------------------------------------------- Hotswitch

def hotswitch_scripts():
    home = os.path.expanduser("~")
    cands = [os.path.join(home, ".claude", "plugins", "marketplaces", "hotswitch", "scripts")]
    cands += sorted(glob.glob(os.path.join(home, ".claude", "plugins", "cache", "hotswitch", "hotswitch", "*", "scripts")),
                    reverse=True)
    for c in cands:
        if os.path.exists(os.path.join(c, "launch.ps1")) and os.path.exists(os.path.join(c, "hotswitch.ps1")):
            return c
    return None


def hotswitch_accounts():
    """{'active': name, 'accounts': [{'name', 'label'}]} or None if Hotswitch is not installed."""
    scripts = hotswitch_scripts()
    if not scripts:
        return None
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        os.path.join(scripts, "hotswitch.ps1"), "json"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=0x08000000)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def hotswitch_active():
    try:
        with open(os.path.join(HOTSWITCH_HOME, "active.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def hotswitch_transfer(account, cli_id):
    """Starts Hotswitch detached: closes Claude, switches the login, reopens this session in the new account."""
    scripts = hotswitch_scripts()
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           os.path.join(scripts, "launch.ps1"), "transfer", account, cli_id],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=0x08000000)
