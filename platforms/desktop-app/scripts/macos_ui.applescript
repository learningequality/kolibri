-- Usage: osascript macos_ui.applescript find|press <label> [<label> ...]
--        osascript macos_ui.applescript dump
--        osascript macos_ui.applescript allow-local-network
on run argv
	set mode to item 1 of argv
	if mode is "allow-local-network" then return allowLocalNetwork()
	set labels to rest of argv
	tell application "System Events"
		tell (first application process whose bundle identifier is "org.learningequality.Kolibri")
			set frontmost to true
			-- VoiceOver sets AXEnhancedUserInterface on the app it reads.
			try
				set value of attribute "AXEnhancedUserInterface" to true
			end try
			set root to window 1
		end tell
	end tell
	if mode is "dump" then return describeTree(root, "")
	set el to findLabelled(root, labels, mode is "press")
	if el is missing value then
		set AppleScript's text item delimiters to ", "
		error "No element labelled " & (labels as text) number 1
	end if
	if mode is "press" then
		tell application "System Events" to click el
		return "pressed"
	end if
	return "found"
end run

-- macOS 15 asks "Allow “<app>” to find devices on local networks?" the first
-- time an app uses the local network; which process owns the alert window is
-- not documented, so every process is searched.
on allowLocalNetwork()
	tell application "System Events"
		repeat with proc in application processes
			try
				repeat with win in windows of proc
					if (value of static texts of win as text) contains "local network" then
						click button "Allow" of win
						return "allowed"
					end if
				end repeat
			end try
		end repeat
	end tell
	error "No local network alert" number 1
end allowLocalNetwork

on findLabelled(el, labels, buttonsOnly)
	if isLabelled(el, labels) and (not buttonsOnly or isButton(el)) then return el
	repeat with child in childrenOf(el)
		set found to findLabelled(contents of child, labels, buttonsOnly)
		if found is not missing value then return found
	end repeat
	return missing value
end findLabelled

on describeTree(el, indent)
	set text_ to indent & roleOf(el) & " " & labelsOf(el) & linefeed
	repeat with child in childrenOf(el)
		set text_ to text_ & describeTree(contents of child, indent & "  ")
	end repeat
	return text_
end describeTree

on childrenOf(el)
	tell application "System Events"
		try
			return UI elements of el
		end try
	end tell
	return {}
end childrenOf

on roleOf(el)
	tell application "System Events"
		try
			return role of el
		end try
	end tell
	return "?"
end roleOf

on isButton(el)
	return roleOf(el) is "AXButton"
end isButton

on labelsOf(el)
	set found to {}
	tell application "System Events"
		repeat with attr in {"AXTitle", "AXDescription", "AXValue"}
			try
				set label to value of attribute (contents of attr) of el as text
				if label is not "" and label is not "missing value" then set end of found to label
			end try
		end repeat
	end tell
	set AppleScript's text item delimiters to " | "
	return found as text
end labelsOf

on isLabelled(el, labels)
	set label to labelsOf(el)
	repeat with wanted in labels
		if label contains (contents of wanted) then return true
	end repeat
	return false
end isLabelled
