#!/bin/sh
# Shows the tab strip in every workspace that has more than one tab, and hides it in the rest (2026-12-10).
# Run by tmux hooks whenever a tab opens or closes; `tmux` here talks to the server that ran the hook.
tmux list-sessions -F '#{session_id} #{session_windows}' 2>/dev/null | while read -r session count; do
    if [ "$count" -gt 1 ]; then
        tmux set-option -t "$session" status on
    else
        tmux set-option -t "$session" status off
    fi
done
