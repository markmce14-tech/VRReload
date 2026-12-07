--- Explicit PZVR grip handles for the hand magazines and the single rifle rounds.
---
--- PZVR places an item held in a VR hand by its "handle" (ItemGrips.handle). With no definition for the item it
--- infers one from the mesh geometry (ItemSurface.Tree.handle): the longest axis, pointed by comparing the widths
--- of the two ends. That picked the wrong end for every magazine, so they showed upside down, and turning the mesh
--- did not help (the inferred handle turns with it). A registered, non-bundled definition is used as-is instead.
---
--- Coordinates are in the magazine mesh (models_X/weapons/firearm/VRReload_*Mag.x): mag top (feed lips) at min z,
--- bottom (base plate) at max z, front at +y. Like PZVR's own handles (Hammer: start = butt, end = head), start is
--- the end that sits at the little finger and end the one that sticks out past the thumb: start = base plate,
--- end = 3/4 of the way up, so the top quarter of the mag sticks out of the fist.
--- If a mag still shows upside down in VR, swap start and end for it (or all of them) here.
local MAGS = {
    -- item = { x, y (centre of the mag), z top, z bottom, radius }
    ['Base.9mmClip'] = { 0.0, 0.0209, -0.0136, 0.0598, 0.0129 },     -- VRReload_M9Mag
    ['Base.45Clip'] = { -0.0008, 0.0268, -0.0187, 0.0609, 0.0137 },  -- VRReload_M1911Mag
    ['Base.44Clip'] = { 0.0005, 0.0176, 0.0039, 0.0635, 0.0124 },    -- VRReload_DEagleMag (game-ready source)
    ['Base.556Clip'] = { 0.0, 0.0210, -0.0140, 0.0822, 0.0138 },     -- VRReload_M16Mag
    ['Base.M14Clip'] = { 0.0, 0.0210, -0.0140, 0.0673, 0.0174 },     -- VRReload_M14Mag
    ['Base.JS14_Clip'] = { 0.0, 0.0210, -0.0140, 0.0620, 0.0132 },   -- VRReload_Mini14Mag
}

--- Rifle rounds (models_X/WorldItems/VRReload_Round*.x): round along y, tip at max y, case base at min y.
--- Inferred handles put them wrong end up and down in the palm (VR test 2026-12-06). Handle = case base -> 30% of
--- the length, so the fist closes on the base and the rest of the round (tip away from the palm) sticks out at the
--- top of the hand, between thumb and index finger. Swap the two y values to turn a round end for end.
--- Pistol rounds (9mm, .45, .38, .357, .44) keep PZVR's own guess, which showed them the right way round.
local ROUNDS = {
    -- item = { y case base, y tip, z centre, radius }
    ['Base.3030Bullets'] = { -0.0049, 0.0469, 0.0198, 0.0050 }, -- VRReload_Round3030
    ['Base.308Bullets'] = { -0.0074, 0.0494, 0.0198, 0.0046 },  -- VRReload_Round308
    ['Base.556Bullets'] = { -0.0020, 0.0440, 0.0198, 0.0037 },  -- VRReload_Round556
}

local function handle(item, s, e, r)
    return string.format(
        '{"schemaVersion":1,"item":"%s","start":[%.4f,%.4f,%.4f],"end":[%.4f,%.4f,%.4f],"radius":%.4f,"handling":"native"}',
        item, s[1], s[2], s[3], e[1], e[2], e[3], r)
end

local function json(item, d)
    local x, y, top, bottom, r = d[1], d[2], d[3], d[4], d[5]
    local endz = bottom + (top - bottom) * 0.75
    return handle(item, { x, y, bottom }, { x, y, endz }, r)
end

local function roundJson(item, d)
    local base, tip, z, r = d[1], d[2], d[3], d[4]
    return handle(item, { 0.0, base, z }, { 0.0, base + (tip - base) * 0.3, z }, r)
end

local done = false
local function register()
    if done or not VrApi or not VrApi.registerItemGripDefinition then
        return
    end
    for item, d in pairs(MAGS) do
        local ok, err = pcall(VrApi.registerItemGripDefinition, json(item, d))
        if not ok then
            print('[VRReload] grip definition for ' .. item .. ' failed: ' .. tostring(err))
        end
    end
    for item, d in pairs(ROUNDS) do
        local ok, err = pcall(VrApi.registerItemGripDefinition, roundJson(item, d))
        if not ok then
            print('[VRReload] grip definition for ' .. item .. ' failed: ' .. tostring(err))
        end
    end
    done = true
    print('[VRReload] registered PZVR grip handles for hand magazines and rifle rounds')
end

Events.OnGameStart.Add(register)
Events.OnCreatePlayer.Add(register)
