local context = ya.sync(function()
    local hovered = cx.active.current.hovered
    return tostring(cx.active.current.cwd), hovered and tostring(hovered.url) or ""
end)

local CONTROL = os.getenv("HOME") .. "/.local/bin/workspace-control"

return {
    entry = function(_, job)
        local pane = os.getenv("WORKSPACE_PANE") or os.getenv("TMUX_PANE") or ""
        if job.args[1] == "close" then
            -- The pane goes at once: yazi's own quit sits for seconds before it exits (5 s measured).
            -- Waiting for the command keeps it alive; tmux then stops yazi with its pane.
            if pane == "" or not Command(CONTROL):arg({ "action", pane, "close-pane" }):status() then
                ya.emit("quit", {})
            end
            return
        end
        if pane == "" then return end
        local folder, selected = context()
        local output, err = Command(CONTROL)
            :arg({ "sidebar", folder, selected, pane, os.getenv("WORKSPACE_YAZI_ID") or "" })
            :output()
        if not output or not output.status.success then
            ya.notify({ title = "Workspace actions", content = tostring(err or output.stderr), timeout = 5, level = "error" })
        end
    end,
}
