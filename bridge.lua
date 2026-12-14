-- Adapter only: all build loading, saving and calculations belong to PoB.
-- Launched from the upstream src directory, with runtime/lua on LUA_PATH.
local input = io.read('*a')
arg = {} -- PoB interprets arg[1] as an import URL.
dofile('HeadlessWrapper.lua')
assert(launch and launch.main and not launch.promptMsg, 'PoB startup failed')
main.disableDevAutoSave = true
if input == '' then
    newBuild()
else
    loadBuildFromXML(input, 'MCP import')
end
assert(not launch.promptMsg, tostring(launch.promptMsg))
assert(main.mode == 'BUILD' and not main.newMode and build.targetVersion and build.calcsTab,
    'PoB did not load the build (possibly a version conversion is required)')
build.calcsTab:BuildOutput()
assert(not launch.promptMsg, tostring(launch.promptMsg))
local output = assert(build.calcsTab.mainOutput, 'No calculation output')
local stats = {}
for k, v in pairs(output) do
    if type(k) == 'string' then
        if type(v) == 'number' then
            if v == math.huge then stats[k] = 'Infinity'
            elseif v == -math.huge then stats[k] = '-Infinity'
            elseif v ~= v then stats[k] = 'NaN'
            else stats[k] = v end
        elseif type(v) == 'boolean' or type(v) == 'string' then stats[k] = v end
    end
end
local xml = assert(build:SaveDB('MCP export'), 'Native export failed')
local json = require('dkjson')
print('MCP_RESULT:' .. assert(json.encode({stats = stats, xml = xml})))
