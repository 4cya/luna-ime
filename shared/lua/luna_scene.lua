-- 场景词库翻译器：读取用户目录 luna_scene.txt 决定当前场景，按前缀匹配 scenes/scene_<场景>.dict.yaml。

local cache = { scene = '', entries = {} }

local function read_scene()
    local f = io.open(rime_api.get_user_data_dir() .. '/luna_scene.txt', 'r')
    if not f then
        return 'default'
    end
    local name = (f:read('*l') or ''):gsub('^%s+', ''):gsub('%s+$', '')
    f:close()
    if name == '' then
        return 'default'
    end
    return name
end

local function load_entries(scene)
    local entries = {}
    local f = io.open(rime_api.get_user_data_dir() .. '/scenes/scene_' .. scene .. '.dict.yaml', 'r')
    if not f then
        return entries
    end
    local in_body = false
    for line in f:lines() do
        line = line:gsub('\r$', '')
        if line == '...' then
            in_body = true
        elseif in_body and line ~= '' and line:sub(1, 1) ~= '#' then
            local text, code, weight = line:match('^([^\t]+)\t([^\t]+)\t([%d%.]+)$')
            if text and code then
                entries[#entries + 1] = {
                    text = text,
                    code = code:gsub('%s', ''):lower(),
                    weight = tonumber(weight) or 1,
                }
            end
        end
    end
    f:close()
    return entries
end

return function(input, seg, env)
    local scene = read_scene()
    if scene == '' or scene == 'default' then
        return
    end
    if cache.scene ~= scene then
        cache.entries = load_entries(scene)
        cache.scene = scene
    end
    local key = input:gsub('%s', ''):lower()
    if key == '' then
        return
    end
    for _, entry in ipairs(cache.entries) do
        if entry.code:sub(1, #key) == key then
            local cand = Candidate('phrase', seg.start, seg._end, entry.text, '场景:' .. scene)
            cand.quality = 100000 + entry.weight
            yield(cand)
        end
    end
end
