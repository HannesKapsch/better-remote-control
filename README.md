<div align="center">

# ● Better Remote Control

**Keep Claude Code Remote Control on 24/7 – with a clear conscience.**

A Remote Control companion for Claude Code and the Claude Desktop app on Windows.

Your PC at home becomes a lean, screens-off Claude machine that you run entirely from your phone:
Remote Control for all your chats, account switching, live power and app charts, screenshots, timers
and schedules. One command: `/cm`.

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757)
![Works with Hotswitch](https://img.shields.io/badge/works%20with-Hotswitch-8a63d2)
![License: MIT](https://img.shields.io/badge/License-MIT-green)

</div>

<p align="center"><img src="docs/img/status.png" width="420" alt="/cm status on a phone: power draw, load, network and top apps over a school morning with Claude Mode on (simulated example data)"></p>

<p align="center"><sub><code>/cm status 360</code> on your phone – a morning with Claude Mode on since 07:45 (simulated example data)</sub></p>

## Why

Remote Control is the best way to keep working with Claude when you're not at your desk: start a task in the
morning, steer it from your phone in the breaks. But leaving the PC on all day feels wasteful – two monitors
lighting up an empty room for hours – and when you're away you can't see what's going on, switch accounts
or reach your other chats.

Better Remote Control fixes all of that from the phone:

| | |
|---|---|
| 🌙 **Claude Mode** | `/cm` – screens off, lean power plan, PC stays awake. **~40 % less power** for a typical setup, Remote Control stays connected. |
| 📡 **Remote Control for every chat** | `/cm rc on all` – switch Remote Control on for your other chats too, so you can open any of them from your phone. |
| 🔁 **Switch accounts, keep working** | `/cm switch <account>` – with [Hotswitch](https://github.com/HannesKapsch/claude-hotswitch): switches the Claude account, takes this chat (and others) along, Remote Control comes back on. Switch the account on your phone and carry on. |
| 📊 **See what's happening** | Live charts sent to your phone: power (CPU and NVIDIA GPU *measured*), load, network, per-app usage, kWh and € per day. |
| 🖥️ **Peek at the screen** | `/cm screen` – a screenshot of all screens, even while they're off. |
| ⏱️ **Timers & schedules** | `/cm on 390` ends by itself; `/cm schedule 07:30 14:00` every weekday. |
| 🧹 **Smart mode** | Someone bumps the keyboard while cleaning? Keys are swallowed (nothing lands in your chat), a short notice appears, the screens go dark again. |
| 💬 **Ask in your own words** | `/cm help <problem>` answers with the right command. |
| 🛟 **Built-in support** | Typo, unknown name or a real error? Claude takes over like a support agent: it looks things up, explains, and offers the fix. |
| 🪶 **Token-light** | Local scripts do the measuring and drawing; Claude passes on a line and one image. |

## `/cm help` – just describe what you want

```text
› /cm help I'm leaving for school, everything should keep running and turn off at 2 pm

  /cm rc on all – Remote Control on for all your chats, so you can reach each one from your phone.
  /cm on 390 – Claude Mode now (screens off, lean power plan), ends by itself after 390 min (≈ 14:00).
```

```text
› /cm help my usage limit is almost used up on this account

  /cm switch work – switches to your "work" account with Hotswitch and takes this chat along;
  then switch the account in the Claude app on your phone and continue.
```

```text
› /cm help my PC is loud, which program is to blame?

  /cm apps 30 – CPU, RAM and watts per app over the last 30 minutes.
```

## When something doesn't work, Claude takes over

`/cm` never just prints an error. If the script can't tell what you meant, or something fails, it hands the case
to Claude together with the context – your chats, accounts, settings, running programs, the log:

```text
› /cm switch alex
  There's no account named "alex" – but your account "work" shows up as "Alex · Pro".
  Switch to it with /cm switch work?

› /cm set price 30
  The setting is called price_ct (cents per kWh). Run /cm set price_ct 30?

› /cm status
  The background app isn't answering. The log shows it stopped after a Windows update;
  I've started it again – here's your status: …
```

Unclear input → Claude suggests the right command and asks before running it. A real failure → Claude
reads the log and the code, finds the cause and offers the fix; it only changes things after you say yes.

## Remote Control for all your chats

New chats can connect to Remote Control by themselves (a setting in the Claude app), but older ones stay
off – so from your phone you only see some of them. `/cm rc` shows your chats with their **live** Remote
Control state (read from the Claude app itself) and turns it on or off:

```text
› /cm rc
  RC on  · Website redesign (website)
  RC off · Weather app (weather-app)
  RC off · Physics homework (school)
  …
› /cm rc on all          → every chat reachable from the phone
› /cm rc on 5            → the 5 most recently active
› /cm rc on weather      → by title or project folder
› /cm rc on wether ap    → typo? Claude finds "Weather app" (and asks if it isn't sure)
› /cm rc off physics     → and off again
```

Claude reads and flips the switches through the Claude desktop app's own session controls – no files are
edited, and a chat that isn't open yet connects a moment later.

## Switch accounts and keep going (with Hotswitch)

Two Claude subscriptions, one usage limit reached? With [Hotswitch](https://github.com/HannesKapsch/claude-hotswitch)
installed, one command moves you over – from your phone:

```text
› /cm switch
  Accounts: personal (Alex · Pro), work (Alex · Pro) (active: personal)
› /cm switch work weather "discord bot"
```

1. Claude finds the other chats you named (by title or folder) and switches Remote Control on for them.
2. Hotswitch closes the Claude app, signs in to `work` and reopens **this chat** in that account.
3. Better Remote Control then opens the other chats you named in the new account too.
4. You switch the account in the Claude app on your phone – and continue right where you were.

The restart takes a few seconds; this chat's reply ends with the switch. Remote Control history from before
the switch stays with the old account (Claude's own safeguard).

## Claude Mode & smart mode

<p align="center"><img src="docs/img/notice.png" width="560" alt="Black screen with the notice: Claude is working on this PC, please don't press anything"></p>

`/cm` turns both screens off and keeps them off, switches to a "Claude Mode" power plan (no sleep, low idle
clocks, full power under load) and keeps the PC awake. In **smart mode** stray keys and bumps only show this
notice for a few seconds; to end Claude Mode at the PC, type the unlock word (default `claude`) – it isn't
typed anywhere. **Simple mode** wakes on any input. Ctrl+Alt+Del always works; `/cm test` ends by itself
after 60 s. Before switching on, it warns if no Claude process is running or the PC is offline, and the exit
summary tells you what it saved and whether the internet dropped while you were away.

## One image for everything

`/cm report` puts status, apps and energy side by side, so Claude sends you a single picture:

<p align="center"><img src="docs/img/report.png" alt="/cm report: status, apps and energy in one image (simulated example data)"></p>

<table>
<tr>
<td width="50%"><img src="docs/img/apps.png" alt="/cm apps: CPU share per app over time and a task-manager style table (simulated example data)"><br><sub><code>/cm apps</code> – which app used what</sub></td>
<td width="50%"><img src="docs/img/energy.png" alt="/cm energy: kWh per day, cost and savings (simulated example data)"><br><sub><code>/cm energy</code> – kWh, cost and savings per day</sub></td>
</tr>
</table>

<sub>All images in this README are rendered from simulated example data with <code>docs/make_demo.py</code>.</sub>

## All commands

`/cm` is short for `/claude-mode`.

| Command | What it does |
|---|---|
| `/cm` | toggle Claude Mode |
| `/cm on [min]` · `/cm off` · `/cm test` | on (optionally ending after N minutes) · off · 60 s trial |
| `/cm rc [on\|off] [all\|N\|text]` | list your chats' Remote Control switch, or turn it on/off |
| `/cm switch [account] [chats…]` | switch account with Hotswitch, take this chat and the named ones along |
| `/cm status [min]` | power, load, network, top apps + a "switch now?" estimate (default 15 min) |
| `/cm report [min]` | status + apps + energy in **one** image |
| `/cm apps [min]` | Task-Manager view: CPU, RAM and watts per app over time |
| `/cm energy [days]` | kWh, cost and savings per day (up to 7 days) |
| `/cm screen` | screenshot of all screens – also while they are off |
| `/cm kill <app>` | close an app gracefully (Windows, Claude and terminals are protected) |
| `/cm schedule 07:30 [14:00]` · `off` | weekday schedule (starts only once nobody has typed for 2 min) |
| `/cm set <key> <value>` · `/cm config` | change / show any setting remotely |
| `/cm setup` | detect your hardware; Claude looks up its power draw and stores it |
| `/cm help [problem]` | list commands, or describe a problem and get the right one |
| *anything unclear or failing* | Claude takes over: suggests the right command or diagnoses the error |
| `/cm log [n]` · `/cm settings` · `/cm restart` | events · settings window on the PC · restart the app |

## How power is measured

| Part | Source |
|---|---|
| CPU package | **measured** – Windows "Energy Meter" (RAPL) counter, no admin needed |
| NVIDIA GPU | **measured** – `nvidia-smi` |
| Screens | estimate – datasheet watts per screen (one value or one per screen) |
| Mainboard, RAM, drives, fans, other devices | estimate – settings, or let `/cm setup` look them up |
| Power supply losses | estimate – efficiency from the settings |

Per-app watts are each app's share of the CPU power above the idle floor. History: 7 days in
`~/.claude-mode/metrics.db`. Got a plug-in power meter? Enter the real values with `/cm set`.

## Install

Requirements: Windows 10/11, Python 3.10+ on PATH, the Claude desktop app with Claude Code.
Optional: [Hotswitch](https://github.com/HannesKapsch/claude-hotswitch) for `/cm switch`.

```powershell
git clone https://github.com/HannesKapsch/better-remote-control
cd better-remote-control
powershell -ExecutionPolicy Bypass -File install.ps1
```

The installer adds autostart and shortcuts, installs the optional packages from `requirements.txt`
(`psutil`, `matplotlib`, `Pillow`, `pystray` – without them the commands fall back to text), starts the
background app and installs the Claude Code plugin. Open a new Claude session (or run `/reload-plugins`)
and type `/cm help`.

Tray icon (gray = off, orange = Claude Mode on): double-click toggles; the menu has a trial run, the report
and the settings window (mode, unlock word, calibration, schedule, power model, language, app lists).

Language: English or German, following the Claude app's language (`/cm set lang en|de|auto`).

`uninstall.ps1` removes shortcuts, power plan and plugin; your settings stay in `~/.claude-mode`.

> **Unofficial.** Not made by or affiliated with Anthropic. `/cm rc` and `/cm switch` use the Claude desktop
> app's session controls and Hotswitch, which rely on the app's current behavior and may change with updates.

## Keywords

Claude Code Remote Control · use Claude Code from your phone · Claude Desktop Windows · keep Claude running while away · turn off monitors while Claude works · Windows power saving for AI agents · Claude Code plugin · Remote Control for all sessions · switch Claude accounts · Claude Code energy usage · AFK mode · screen off, PC awake · Claude mobile app remote coding

## Credits

Built by Hannes Kapsch together with [Claude](https://claude.com/claude-code) (Anthropic), who co-wrote the code and docs.

## License

[MIT](LICENSE) © Hannes Kapsch
