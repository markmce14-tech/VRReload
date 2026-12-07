--- VRReload debug kit: drops a list of guns (plus ammo / mags) for testing or video at your feet.
--- Works on new and existing saves: a character gets the kit once per KIT_VERSION (flag in player modData).
--- Bump KIT_VERSION after editing KIT to hand the new list out again. Set ENABLED = false to stop.
--- Singleplayer only: items are added client-side.
---
--- All guns passed VR testing 2026-12-06. The current KIT is the video showcase kit: every gun the
--- mod converts, with spare mags (full) and loose rounds in your inventory.
--- KEEP ENABLED = false IN THE WORKSHOP UPLOAD (the staged copy in Zomboid\Workshop\VRReload has it off).
--- Entry format: { fullType, count, fillToCapacity, toInventory }

local ENABLED = false
local FLAG = 'VRReloadDebugKit'
local KIT_VERSION = 'test-scopes-2026-12-07'

local KIT = {
    -- scopes for the bolt rifles (the base game red dot doesn't mount on them; scopes do).
    -- The rifles themselves came in test-bolt3-2026-12-07.
    { 'Base.x2Scope', 1 },
    { 'Base.x4Scope', 1 },
    { 'Base.x8Scope', 1 },
}
-- Video showcase KIT (2026-12-06), swap back in for a showcase: every gun on the floor, full spare
-- mags (9mm x3, .45 x4, .44 x2, 5.56 x3, M14 x2, Mini-14 x2) and 18-30 loose rounds of each type.

local function give(p)
    if not ENABLED or not p or isClient() then
        return
    end
    local md = p:getModData()
    if md [FLAG] == KIT_VERSION then
        return
    end
    local sq = p:getCurrentSquare()
    local inv = p:getInventory()
    for _, e in ipairs(KIT) do
        for _ = 1, e [2] do
            local item
            if sq and not e [4] then
                item = sq:AddWorldInventoryItem(e [1], ZombRandFloat(0.2, 0.8), ZombRandFloat(0.2, 0.8), 0)
            else
                item = inv:AddItem(e [1])
            end
            if not item then
                print('[VRReload] debug kit: no item ' .. e [1])
            elseif e [3] and item.getMaxAmmo then
                item:setCurrentAmmoCount(item:getMaxAmmo())
            end
        end
    end
    md [FLAG] = KIT_VERSION
    print('[VRReload] debug kit ' .. KIT_VERSION .. ' given')
    p:setHaloNote('VRReload: kit dropped at your feet, mags and rounds in your inventory', 80, 220, 80, 300)
end

Events.OnGameStart.Add(function ()
    give(getPlayer())
end)
