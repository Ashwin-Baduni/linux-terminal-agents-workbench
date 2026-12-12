-- Mouse-friendly yazi: double-click to open, and Up / Actions / Close buttons in the bottom row.
-- Single click still just selects.

-- Double-click: folders open inside yazi, files open with their app
-- (Markdown in glow, HTML in the browser, images in the image viewer, ...).
local DOUBLE_CLICK_SECONDS = 0.4
local last_click = { time = 0, url = "" }

local original_entity_click = Entity.click
function Entity:click(event, up)
	original_entity_click(self, event, up)
	if up or not event.is_left then
		return
	end
	local now, url = ya.time(), tostring(self._file.url)
	if url == last_click.url and now - last_click.time < DOUBLE_CLICK_SECONDS then
		last_click = { time = 0, url = "" }
		ya.emit(self._file.cha.is_dir and "enter" or "open", {})
	else
		last_click = { time = now, url = url }
	end
end

-- The buttons take the bottom row in place of yazi's file details, so the top row has the whole width for
-- the folder's path. In the Workspace colours: Up green, Actions rose, Close amber (a button that leaves things as
-- they are, like the dialogs' Close; red means needs you).
local BUTTONS = {
	{ label = " ↑ Up ", action = "leave", colour = "#a6e3a1" },
	{ label = " ⋯ Actions ", action = "actions", colour = "#ff91c8" },
	{ label = " ✕ Close ", action = "close", colour = "#f9e2af" },
}

function Status:redraw()
	local spans = {}
	for _, button in ipairs(BUTTONS) do
		spans[#spans + 1] = ui.Span(" ")
		spans[#spans + 1] = ui.Span(button.label):style(ui.Style():fg(button.colour):bg("#1c1c1c"):bold())
	end
	return { ui.Line(spans):area(self._area) }
end

function Status:click(event, up)
	if up or not event.is_left then
		return
	end
	local x = self._area.x
	for _, button in ipairs(BUTTONS) do
		x = x + 1
		local width = ui.Line(button.label):width()
		if event.x >= x and event.x < x + width then
			if button.action == "leave" then
				ya.emit("leave", {})
			else
				ya.emit("plugin", { "workspace", button.action })
			end
			return
		end
		x = x + width
	end
end

require("git"):setup {}
