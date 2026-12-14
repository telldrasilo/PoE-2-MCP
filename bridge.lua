-- Executed by the official Portable Lua VM, with the release as cwd.
package.path = "./lua/?.lua;./lua/?/init.lua;./?.lua"
package.cpath = "./?.dll"
arg = {}
local json = require("dkjson")
local req = assert(json.decode(io.read("*a")))
dofile("HeadlessWrapper.lua")
assert(launch and launch.main and not launch.promptMsg, tostring(__mainObject__.promptMsg))
main.disableDevAutoSave = true

-- Never serialize the whole cyclic PoB object graph. Follow explicit data
-- keys only, with another path available at every depth boundary.
local function scalar(v)
    if type(v) == "number" and (math.abs(v) == math.huge or v ~= v) then return tostring(v) end
    if type(v) == "number" or type(v) == "boolean" or type(v) == "string" then return v end
end

local function project(t, depth, budget)
    if type(t) ~= "table" then return scalar(t) end
    if depth < 1 or budget[1] <= 0 then return "{...}" end
    local out = setmetatable({}, {__jsontype="object"})
    local keys = {}
    for k in pairs(t) do
        if (type(k) == "string" or type(k) == "number") and k ~= "__index" then
            table.insert(keys,k)
        end
    end
    -- Stable expansion boundaries for subsequent pages from a fresh VM.
    table.sort(keys,function(a,b) return tostring(a) < tostring(b) end)
    for _, k in ipairs(keys) do
        budget[1] = budget[1] - 1
        out[tostring(k)] = project(t[k], depth-1, budget)
    end
    return out
end

local function readPath(t)
    for _, k in ipairs(req.path or {}) do
        assert(type(t) == "table", "Path is not a table")
        local key = rawget(t,k) ~= nil and k or tonumber(k)
        assert(key and rawget(t,key) ~= nil, "No field: "..k)
        t = rawget(t,key)
    end
    return project(t, req.depth or 3, {5000})
end

local function catalogue()
    local version = req.tree or latestTreeVersion
    assert(treeVersions[version], "Unknown tree version")
    local tree = main:LoadTree(version)
    local sets = {nodes=tree.nodes, classes=tree.classes, gems=data.gems, skills=data.skills,
        bases=data.itemBases, uniques={}, mods={}, config={}, data=data}
    for kind, items in pairs(data.uniques) do
        for i, item in pairs(items) do sets.uniques[kind.."/"..i] = item end
    end
    for kind, mods in pairs(data.itemMods) do
        for id, mod in pairs(mods) do sets.mods[kind.."/"..id] = mod end
    end
    for _, opt in ipairs(require("Modules.ConfigOptions")) do
        if opt.var then sets.config[opt.var] = opt end
    end
    local records = assert(sets[req.kind], "Unknown catalogue")
    if req.id then
        local record = records[req.id] or records[tonumber(req.id)]
        assert(record ~= nil, "Unknown id: "..req.id)
        return {record=readPath(record)}
    end
    local rows = {}
    for k, v in pairs(records) do
        if type(k) == "string" or type(k) == "number" then
            local id = tostring(k)
            local label = ""
            if type(v) == "string" then label = v
            elseif type(v) == "table" and req.kind ~= "data" then
                local parts = {}
                for _, key in ipairs({"name","label","type","subType","tagString","grantedEffectId","description","group","affix","ascendancyName"}) do
                    if type(v[key]) == "string" then table.insert(parts,v[key]) end
                end
                for _, s in ipairs(v.stats or v) do
                    if type(s)=="string" then table.insert(parts,s) end
                end
                local tags = {}
                for tag in pairs(v.tags or {}) do table.insert(tags,tostring(tag)) end
                table.sort(tags)
                for _,tag in ipairs(tags) do table.insert(parts,tag) end
                for _, tag in ipairs(v.modTags or {}) do table.insert(parts,tostring(tag)) end
                for _, asc in pairs(v.classes or {}) do table.insert(parts,asc.name) end
                label = table.concat(parts," ")
            end
            if (id.." "..label):lower():find(req.query:lower(),1,true) then
                table.insert(rows, {id=id, label=label})
            end
        end
    end
    table.sort(rows,function(a,b) return a.id < b.id end)
    local result = {}
    for i=req.offset+1, math.min(#rows,req.offset+req.limit) do table.insert(result,rows[i]) end
    return {total=#rows, rows=result}
end

local function checkBuild()
    assert(not launch.promptMsg, tostring(launch.promptMsg))
    assert(main.mode == "BUILD" and not main.newMode and build.targetVersion and build.calcsTab,
        "PoB could not load this build. Check version and XML.")
end

local function edit()
    if req.migrate then build.treeTab:ConvertAllToVersion(latestTreeVersion) end
    local spec = build.spec
    local function findClass(classes, name)
        for id, c in pairs(classes) do if c.name == name then return id end end
        error("Unknown class or ascendancy: "..name)
    end
    if req.class_name then spec:SelectClass(findClass(spec.tree.classes,req.class_name)) end
    if req.ascendancy then spec:SelectAscendClass(findClass(spec.curClass.classes,req.ascendancy)) end
    for _, id in ipairs(req.remove or {}) do
        local node = assert(spec.allocNodes[id], "Not allocated: "..id)
        assert(node.type ~= "ClassStart" and node.type ~= "AscendClassStart", "Use class selection")
        spec:DeallocNode(node)
    end
    for _, id in ipairs(req.allocate or {}) do
        local node = assert(spec.nodes[id], "Unknown passive: "..id)
        spec.allocMode = req.specialization
        if not node.alloc then spec:AllocNode(node) end
        assert(node.alloc, "No path to "..id)
    end
    build.buildFlag = true
    runCallback("OnFrame")
    checkBuild()
end

local function calculate()
    for _, id in ipairs(req.skills or {}) do
        assert(data.skills[id], "Unknown skill_id: "..id..". Use grantedEffectId from gems.")
    end
    if req.xml then
        main:SetMode("BUILD", false, "MCP", req.xml, req.migrate)
        runCallback("OnFrame")
    else newBuild() end
    checkBuild()
    if req.edit then edit() end
    local tab = build.calcsTab
    tab:BuildOutput()
    checkBuild()
    local env = req.mode == "CALCS" and tab.calcsEnv or tab.mainEnv
    local actor = assert(env[req.actor or "player"], "Actor unavailable")
    local skill = actor.mainSkill
    local result = {tree=build.spec.treeVersion, skill=skill and skill.activeEffect.grantedEffect.name,
        warnings=project(build.controls.warnings.lines,2,{500}), stats={}}
    for k,v in pairs(actor.output or {}) do
        if type(k)=="string" then result.stats[k]=scalar(v) end
    end
    if req.save then result.xml = assert(build:SaveDB("code"), "PoB save failed") end
    if req.detail then
        local db = actor.modDB
        local views = {output=actor.output, breakdown=actor.breakdown, mods=db.mods,
            conditions=db.conditions, multipliers=db.multipliers, skill=skill,
            items=build.itemsTab.items, config=build.configTab.input, requirements=env.requirementsTable}
        if req.detail=="sources" then
            local helpers = require("Classes.CompareCalcsHelpers")
            local rows = helpers.TabulateMods({modName=assert(req.mod,"Supply mod name"),cfg=req.cfg,modType=req.mod_type}, actor)
            for _, row in ipairs(rows) do row.sourceName=helpers.ResolveSourceName(row.mod,build) end
            views.sources=rows
        end
        result.detail=readPath(assert(views[req.detail], "Detail unavailable for this mode or actor"))
    end
    return result
end

local result = req.kind and catalogue() or calculate()
result.latestTree = latestTreeVersion
if req.kind then result.tree = req.tree or latestTreeVersion end
print("MCP_RESULT:"..assert(json.encode(result)))
