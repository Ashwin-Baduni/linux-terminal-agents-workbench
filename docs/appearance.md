# Appearance

The repository contains the actual configuration files. They remain readable so you can change a preference without regenerating an archive.

| Setting | Value | Source |
|---|---|---|
| Terminal font | JetBrains Mono, 10 pt | `payload/terminal/ghostty/config` |
| Line spacing | Cell height increased by 15% | Ghostty config |
| Padding | 12 px horizontal, 8 px vertical | Ghostty config |
| Background / text | `#000000` / `#ffffff` | `payload/terminal/ghostty/themes/amoled-black` |
| Selection | `#3f3f3f` with white text | Ghostty theme |
| Accent palette | Catppuccin Mocha on pure black | Ghostty theme |
| Working / finished | `#89b4fa` / `#a6e3a1` | `payload/workspace/tmux/workspace.conf` |
| Needs you (permission, question, stuck, error) | `#ff5555` | Workspace tmux config |
| Ready / stopped | `#9698a8` / `#6c7086` | Workspace tmux config |
| Active pane border | Heavy, pure white `#ffffff`; Ghostty draws line art twice as thick (`adjust-box-thickness = 100%`) | Workspace tmux config, Ghostty config |
| Orchestrator / coder | `#cba6f7` / `#ffa891` | Workspace tmux config |
| Researcher / auditor (a relay of four) | `#6cf3dc` / `#f5c451` | Workspace tmux config and the relay strip |
| PC shutdown after the relays, and a paused relay | Pale amber `#f9e2af` | The relay strip, its label and the pane labels |
| Right-click menus | The item under the pointer rose `#ff91c8` and bold on a dark row `#1c1c1c` | Both tmux configs |
| Directory buttons | Up green, Actions rose, Close red, bold, along the bottom row | `payload/workspace/yazi-sidebar/init.lua` |
| Dialogs | Pure black, bold, rose for the chosen row and main button | `payload/workspace/dialog-theme/gtk-4.0/gtk.css` |
| GNOME style | Dark Yaru blue, blue accent | `payload/gnome-look/gsettings.json` |
| Dock | Bottom, 64 px icons, hides when appropriate | GNOME look settings |

The Super+V clipboard list uses the same colours with the same meanings. The selected copy is rose, the kind of copy is purple, and its age is green (under fifteen minutes), blue or coral. Its preview uses JetBrains Mono. Matching themes are supplied for Claude Code, bat, glow, micro and Yazi. Starship and Atuin settings are under `payload/terminal/`. Fonts are installed through Ubuntu packages; font binaries are not copied from a personal home directory.

The GNOME component contains a small list of desktop preferences. Monitor arrangement, scaling, HDR, GPU tuning, keyboard hardware, remote access, browser profiles and personal applications are outside this installer. System UI fonts remain those of the Ubuntu desktop.
