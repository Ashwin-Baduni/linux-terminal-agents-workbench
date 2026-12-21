# Appearance

The repository contains the actual configuration files. They remain readable so you can change a preference without regenerating an archive.

| Setting | Value | Source |
|---|---|---|
| Terminal font | JetBrains Mono, 10 pt | `payload/terminal/ghostty/config` |
| Line spacing | Cell height increased by 15% | Ghostty config |
| Padding | 12 px horizontal, 8 px vertical | Ghostty config |
| Background / text | `#000000` / `#ffffff` | `payload/terminal/ghostty/themes/amoled-black` |
| Selection | `#3f3f3f` with white text | Ghostty theme |
| The terminal's 16 colours | The Workspace palette, each slot with its meaning: red problem `#ff5555`, green finished `#a6e3a1`, yellow paused `#f9e2af`, blue time `#89b4fa`, magenta orchestrator, cyan researcher, white text `#e4e4e4`, grey side remarks `#9698a8`; bright red coder, bright yellow auditor, bright magenta you `#ff91c8` | Ghostty theme |
| Prompt | Directory, branch and host white; the time and how long a command took blue; the user rose; the prompt sign green after success, red after a failure | `payload/terminal/starship.toml` |
| One palette | Every colour by meaning, in one file the Workspace, the relay and the tools read; the hand-written copies (tmux labels, Ghostty theme, Claude theme) are tested against it | `payload/workspace/palette.py` |
| Clock | 24-hour everywhere: `LC_TIME=C.UTF-8` for terminals and the desktop session, GNOME's clock set to 24h, the prompt's `%H:%M` | `payload/terminal/shell/bashrc.sh`, `payload/terminal/environment.d/50-time-24h.conf`, `payload/terminal/gsettings.json` |
| Working / finished | `#89b4fa` / `#a6e3a1` | `payload/workspace/tmux/workspace.conf` |
| Needs you (permission, question, stuck, error) | `#ff5555` | Workspace tmux config |
| Ready / stopped | `#9698a8` / `#6c7086` | Workspace tmux config |
| Active pane border | Heavy, pure white `#ffffff`; Ghostty draws line art twice as thick (`adjust-box-thickness = 100%`) | Workspace tmux config, Ghostty config |
| Orchestrator / coder | `#cba6f7` / `#ffa891` | Workspace tmux config |
| Researcher / auditor (a relay of four) | `#6cf3dc` / `#f5c451` | Workspace tmux config and the relay strip |
| PC shutdown after the relays, and a paused relay | Pale amber `#f9e2af` | The relay strip, its label and the pane labels |
| Right-click menus | The item under the pointer rose `#ff91c8` and bold on a dark row `#1c1c1c` | Both tmux configs |
| Directory buttons | Up green, Actions rose, Close amber (as the dialogs' Close: it leaves things as they are, and red means needs you), bold, along the bottom row | `payload/workspace/yazi-sidebar/init.lua` |
| Dialogs | Pure black, bold; the chosen row of a list a lighter dark grey with rose words and no bar; buttons dark with a faint edge by what they do (blue go, green yes, amber hold back, purple Pin and Unpin, plain back) and rose only under the pointer; the Workspace's own list and form dialog colours role words and times inside its rows too; Workspaces ages green under a day, coral after, and a gold star in front of a pinned workspace | `payload/workspace/dialog-theme/gtk-4.0/gtk.css`, `payload/workspace/listbox.py`, `payload/workspace/pinned-star.svg` |
| GNOME style | Dark Yaru blue, blue accent | `payload/gnome-look/gsettings.json` |
| Dock | Bottom, 64 px icons, hides when appropriate | GNOME look settings |

The Super+V clipboard list uses the same colours with the same meanings. The selected copy is rose, the kind of copy is purple, and its age is green (under fifteen minutes), blue or coral. Its preview uses JetBrains Mono. Matching themes are supplied for Claude Code, bat, glow, micro and Yazi. Starship and Atuin settings are under `payload/terminal/`. Fonts are installed through Ubuntu packages; font binaries are not copied from a personal home directory.

The GNOME component contains a small list of desktop preferences. Monitor arrangement, scaling, HDR, GPU tuning, keyboard hardware, remote access, browser profiles and personal applications are outside this installer. System UI fonts remain those of the Ubuntu desktop.
