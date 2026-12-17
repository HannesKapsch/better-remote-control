---
description: Better Remote Control - screens off, power, chats, accounts (/cm help)
argument-hint: "[on|off|status [min]|report|rc|switch|help]"
allowed-tools: Bash(python:*), SendUserFile, WebSearch, mcp__ccd_session_mgmt__set_remote_control, mcp__ccd_session_mgmt__get_session
---

!`python "${CLAUDE_PLUGIN_ROOT}/app/ctl.py" $ARGUMENTS`

Pass the output above to the user in their language, short; keep the numbers; show help/config/log output as-is in a code block (but if it contains HELP-QUESTION, answer only that question as it says). If a line starts with `IMAGE: `, send that file with SendUserFile (don't Read it; if that tool is missing, give the path). No other tools - except when the output contains SETUP-INSTRUCTIONS, RC-INSTRUCTIONS or SWITCH-INSTRUCTIONS: then follow them exactly.
