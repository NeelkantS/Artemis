# Artemis

![Artemis answering a question, checking a fact and running a timer](screenshot.png)

A small popup helper for KDE Plasma, powered by [Claude Code](https://claude.com/claude-code). Press a shortcut and it opens next to your cursor, ready to type. There is a cat.

```
  /\_/\
 ( ^w^ ) <3
┌─U───U──────────────────┐
│ what's 18% of 2400?    │
├────────────────────────┤
│ 432                    │
└────────────────────────┘
```

Use it for quick things while you work: look something up, check a claim you highlighted, set a timer, fix a sentence, open an app, find a file.

## Requirements

- KDE Plasma 6 on Wayland. Developed on Fedora 44 with Plasma 6.7; other versions are untested. The bar is solid instead of blurred if your version lacks the `ext-background-effect-v1` protocol.
- Claude Code, installed and signed in. Artemis uses your own account and counts towards its limits.
- On Fedora:

  ```sh
  sudo dnf install python3-gobject gtk4 gtk4-layer-shell gtk3 wl-clipboard libnotify pipewire-utils kf6-kconfig ocean-sound-theme
  ```

  Optional: `localsearch` (search inside files), and the JetBrains Mono and Noto Sans fonts (the intended look).

## Install

Put the folder where you want to keep it, then run:

```sh
./install.sh
```

It installs for your user only and starts with your desktop session. To uninstall: `./install.sh remove`.

## Use

| | |
|---|---|
| **Meta+Shift+Space** | Open or close at the cursor |
| **Esc** | Close |
| `timer 10 min for pasta` | Set instantly, without using Claude |
| Highlight text, open, click **Add highlighted** | Ask about that text |

Each opening is a new chat. Change the shortcut in System Settings, under Shortcuts, KWin.

## What it may do

Without asking: search the web, read non-hidden files in your home folder, find files, set and cancel timers, and open apps. Claude Code may also run some harmless read-only commands by itself. Anything else shows the exact command with **Allow** and **Deny**.

Your questions, text you add, and files or search results Artemis reads are sent to Claude to get an answer. Timers do not survive a restart.

## Change it

- Name it calls you: `~/.config/artemis/name`
- Colours and fonts: `style.css`
- Model: `MODEL` in `artemis.py`
- Behaviour and permissions: `core.py`

Then run `systemctl --user restart artemis`. Run the tests with `python3 -m unittest`. [DESIGN.md](DESIGN.md) explains how it works.

## Licence

[MIT](LICENSE). Unofficial project, not affiliated with Anthropic.
