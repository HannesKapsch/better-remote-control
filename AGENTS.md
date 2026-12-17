# AGENTS.md – Better Remote Control

Windows-only companion for Claude Code Remote Control. A background Python app does the work; a Claude Code
plugin exposes it as `/cm` (alias `/claude-mode`): screens-off power saving ("Claude Mode"), Remote Control
for all chats, account switching with Hotswitch, power/app charts, screenshots, timers and schedules.

## Install (agent steps)

1. Check: Windows 10/11, `python --version` ≥ 3.10 on PATH, the Claude desktop app with Claude Code, and a
   Claude Code CLI at `claude` or `~/.local/bin/claude.exe`.
2. Clone and run the installer from a normal (non-sandboxed) PowerShell:
   ```powershell
   git clone https://github.com/HannesKapsch/better-remote-control
   cd better-remote-control
   powershell -ExecutionPolicy Bypass -File install.ps1
   ```
   It creates Startup/Start-menu/desktop shortcuts (so it must not run inside an app-private AppData
   sandbox), pip-installs `requirements.txt` (optional), starts the background app and runs
   `claude plugin marketplace add <repo>` + `claude plugin install better-remote-control@better-remote-control`.
   It also removes the old `claude-mode@claude-mode` plugin if present.
3. Verify: `python app/ctl.py status` prints a line starting with `Claude Mode`.
4. Tell the user to start a new Claude session or run `/reload-plugins`, then `/cm help`.
5. Optional, for `/cm switch`: install [Hotswitch](https://github.com/HannesKapsch/claude-hotswitch) (its own AGENTS.md).

## Use

- Slash command: `/cm [on [min]|off|test|rc [on|off] [all|N|text]|switch [account] [chats]|status [min]|report [min]|apps [min]|energy [days]|screen|kill <app>|schedule|set <key> <value>|config|setup|log|help [problem]|settings|restart]`.
- Same commands from a shell: `python app/ctl.py <command> [args]`. Output is short text in the UI language
  (English or German, config `lang`); a line `IMAGE: <path>` names a PNG to show or send to the user.
- Some outputs are instructions for the agent running the slash command, marked `RC-INSTRUCTIONS`,
  `SWITCH-INSTRUCTIONS`, `SETUP-INSTRUCTIONS`, `HELP-QUESTION`, `CLAUDE-ASSIST` (input not understood: use the
  given context, suggest the command, ask first) or `CLAUDE-SUPPORT` (something failed: diagnose from the log and
  code, explain, offer the fix, change things only after the user agrees). Follow them exactly. `rc` and `switch` use the
  Claude desktop app's session tools (`mcp__ccd_session_mgmt__set_remote_control`, `get_session`); outside the
  desktop app they cannot run.
- **Warn the user before `on`/`test`:** the screens go dark and, in smart mode, the keyboard is locked until
  the unlock word is typed (default `claude`) or `/cm off` is sent.
- **`switch` restarts the Claude app** (via Hotswitch) and ends the current turn. Only run it when the user asked.
- Local API: `POST http://127.0.0.1:47823/<command>` with header `X-Claude-Mode: 1`.

## Files

- `app/daemon.pyw` – background app (screens, power plan, input hook, sampler, tray, post-switch chat opener)
- `app/ctl.py` – CLI used by the slash command; `app/report.py` – charts (matplotlib)
- `app/sessions.py` – reads the desktop app's session list (read-only) and calls Hotswitch
- `app/metrics.py` – power/system sampler (SQLite); `app/settings.pyw` – settings window; `app/tray.py`
- `app/i18n.py`, `app/lang/de.json` – translations (English is the source text in the code)
- `commands/cm.md`, `commands/claude-mode.md` – plugin commands
- State: `~/.claude-mode/` (config.json, metrics.db, log, reports/)

## Uninstall

`powershell -ExecutionPolicy Bypass -File uninstall.ps1`
