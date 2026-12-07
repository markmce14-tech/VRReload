--- Model swaps applied at boot:
---  * guns use the converted VRReload models (state variants are swapped at runtime in VR)
---  * magazines and shells get proper in-hand models
local PARAMS = {
    ['Base.Pistol'] = { 'WeaponSprite = VRReload_M9' },
    ['Base.Pistol2'] = { 'WeaponSprite = VRReload_M1911' },
    ['Base.Pistol3'] = { 'WeaponSprite = VRReload_DEagle' },
    ['Base.AssaultRifle'] = { 'WeaponSprite = VRReload_M16' },
    ['Base.AssaultRifle2'] = { 'WeaponSprite = VRReload_M14' },
    ['Base.Shotgun'] = { 'WeaponSprite = VRReload_M590' },
    ['Base.Revolver'] = { 'WeaponSprite = VRReload_Python' },
    ['Base.Revolver_Long'] = { 'WeaponSprite = VRReload_SW629' },
    ['Base.Revolver_Short'] = { 'WeaponSprite = VRReload_Snub' },
    ['Base.HuntingRifle'] = { 'WeaponSprite = VRReload_HuntingRifle' },
    ['Base.MSR7T_Rifle'] = { 'WeaponSprite = VRReload_M24' },
    ['Base.VarmintRifle'] = { 'WeaponSprite = VRReload_R700T' },
    -- L92_Carbine / L94_Rifle keep the vanilla models (the Winchester 1894 was static: removed 2026-12-07)
    ['Base.ShotgunSawnoff'] = { 'WeaponSprite = VRReload_M590Sawn' },
    ['Base.JS14_Rifle'] = { 'WeaponSprite = VRReload_Mini14' },
    ['Base.JS3T_Shotgun'] = { 'WeaponSprite = VRReload_JS3T' },
    ['Base.TrapperCarbine'] = { 'WeaponSprite = VRReload_Trapper' },
    ['Base.9mmClip'] = { 'StaticModel = VRReload_M9MagHand' },
    ['Base.45Clip'] = { 'StaticModel = VRReload_M1911MagHand' },
    ['Base.44Clip'] = { 'StaticModel = VRReload_DEagleMagHand' },
    ['Base.556Clip'] = { 'StaticModel = VRReload_M16MagHand' },
    ['Base.M14Clip'] = { 'StaticModel = VRReload_M14MagHand' },
    ['Base.JS14_Clip'] = { 'StaticModel = VRReload_Mini14MagHand' },
    ['Base.ShotgunShells'] = { 'StaticModel = VRReload_ShellHand' },
    -- single loose rounds in the hand (one bullet cut from the vanilla floor model, real size)
    ['Base.Bullets9mm'] = { 'StaticModel = VRReload_Round9mm' },
    ['Base.Bullets45'] = { 'StaticModel = VRReload_Round45' },
    ['Base.Bullets38'] = { 'StaticModel = VRReload_Round38' },
    ['Base.Bullets357'] = { 'StaticModel = VRReload_Round357' },
    ['Base.Bullets44'] = { 'StaticModel = VRReload_Round44' },
    ['Base.308Bullets'] = { 'StaticModel = VRReload_Round308' },
    ['Base.3030Bullets'] = { 'StaticModel = VRReload_Round3030' },
    ['Base.556Bullets'] = { 'StaticModel = VRReload_Round556' },
}

-- Fallback for any other round type a gun takes (vanilla B42: only the cap-gun caps;
-- modded ammo): show the round's floor model in the hand. Shotgun shells keep the single-shell model.
local ROUND_SKIP = { ['Base.ShotgunShells'] = true }

local function ammoFullType(a)
    if not a then
        return nil
    end
    if type(a) == 'string' then
        return a:find('%.') and a or ('Base.' .. a)
    end
    local ok, key = pcall(function ()
        return a:getItemKey()
    end)
    return ok and key or tostring(a)
end

local function applyRoundModels(sm)
    local seen = { }
    local all = sm:getAllItems()
    for i = 0, all:size() - 1 do
        local it = all:get(i)
        local ok, ammo = pcall(function ()
            return it:getAmmoType()
        end)
        local key = ok and ammoFullType(ammo)
        if key and not seen [key] and not PARAMS [key] and not ROUND_SKIP [key] then
            seen [key] = true
            local round = sm:getItem(key)
            local world = round and round:getWorldStaticModel()
            if world and world ~= '' then
                round:DoParam('StaticModel = ' .. world)
                print('[VRReload] ' .. key .. ' StaticModel = ' .. world .. ' (floor model)')
            end
        end
    end
end

-- Add-on mods (e.g. VR Reload - Firearms B42 compatibility) can list item full types here to keep
-- their own models: VRReloadCompat.skipModels ['Base.L94_Rifle'] = true. Read at OnGameBoot.
VRReloadCompat = VRReloadCompat or { }
VRReloadCompat.skipModels = VRReloadCompat.skipModels or { }

local function apply()
    local sm = getScriptManager and getScriptManager() or ScriptManager.instance
    local ok, err = pcall(applyRoundModels, sm)
    if not ok then
        print('[VRReload] round models failed: ' .. tostring(err))
    end
    for fullType, params in pairs(PARAMS) do
        local item = sm:getItem(fullType)
        if VRReloadCompat.skipModels [fullType] then
            print('[VRReload] ' .. fullType .. ' keeps its own model (compat)')
        elseif item then
            for _, param in ipairs(params) do
                item:DoParam(param)
                print('[VRReload] ' .. fullType .. ' ' .. param)
            end
        else
            print('[VRReload] missing item script ' .. fullType)
        end
    end
end

Events.OnGameBoot.Add(apply)
