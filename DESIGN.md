# Artemis: design

**Why:** quick help (timers, lookups, fact checks, small fixes) without leaving what you are doing. Big jobs stay in Claude Code. If it is slow to open it will not get used, so speed beats everything.

**Look:** dark blurred bar, ASCII cat sitting on top.

**Behaviour**
- Meta+Shift+Space opens it at the cursor, ready to type. Esc hides it. Each opening is a new chat, unless an answer is still on its way.
- Highlighted text is offered, and sent only if clicked.
- Without asking: web search, reading non-hidden files in the home folder, finding files, timers, opening apps. Everything else shows the exact action with Allow / Deny.
- Finding files checks names live, and text inside files through the desktop's LocalSearch index.
- The cat follows the stage (curious, watching, asking, broken). For answers Claude picks a mood; unknown means happy.

**Approaches considered:** native GTK app (chosen: already installed, light), Electron (heavy), terminal popup (not the clean look wanted).

**How**
- A KWin script owns the shortcut and sends the cursor position over D-Bus. Wayland apps cannot read it themselves.
- One resident GTK process holds a ready-made hidden layer-shell window and one pre-started `claude` process.
- Claude runs with none of the user's plugins, hooks or MCP servers, so it starts fast.
- Timers are systemd user timers, so they fire even if Artemis is closed.

**Not included:** chat history, screenshots, typing into other apps, settings screen.
