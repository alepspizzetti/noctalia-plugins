--!nonstrict
local path = noctalia.pluginDir() .. "/mousepulse.py"
local quoted = "'" .. path:gsub("'", "'\\''") .. "'"
local ok = noctalia.runStream("python3 -u " .. quoted .. " monitor", function(line)
  noctalia.log(line)
end)
if not ok then noctalia.log("MousePulse: não foi possível iniciar o monitor") end
