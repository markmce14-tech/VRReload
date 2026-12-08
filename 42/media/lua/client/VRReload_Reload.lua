--- VRReload: physical reloading for PZVR.
---  * Gun out + compatible mags / loose rounds in inventory -> one shows on your off-hand hip.
---  * Off-hand grip at the hip takes it into your hand; letting go anywhere else puts it back.
---  * Magazine touching the magwell inserts it. Shell touching the loading port loads it.
---  * Off-hand grip at the magwell (gun has a mag) pulls the mag out into your hand.
---  * Off-hand grip on the slide / pump, then pull back, racks.
--- Socket offsets are in the gun hand's grip frame (metres), captured with VRReload_Debug.lua.

require "TimedActions/ISReloadWeaponAction"

if not VRReloadApi then
    return
end

local TAG = '[VRReload] '
local function log(fmt, ...)
    print(TAG .. string.format(fmt, ...))
end

local GRIP = 2

-- Sockets per weapon reload type. r = radius (m). Tune from CAPTURE lines.
local SOCKETS = {
    -- rack.mode: 'any' = displacement in any direction, 'toward' = toward the gun hand (pump back)
    -- rack.veto = stop PZVR snapping the off hand into a support grip inside this zone
    handgun = {
        magwell = { x = -0.035, y = 0.005, z = 0.075, r = 0.07 },
        -- Re-centred 2026-12-05 on logged slide grabs (rear serrations, behind/above the gun hand,
        -- y -0.06..+0.14); old centre y -0.040 r 0.09 missed most of them.
        rack = { x = -0.030, y = 0.040, z = -0.120, r = 0.14, pull = 0.04, mode = 'any', veto = true },
    },
    shotgun = {
        port = { x = -0.071, y = -0.123, z = -0.050, r = 0.10 },
        -- from logged pump grips. 'toward' = pull back along the barrel (+y); a hand resting on the
        -- pump (PZVR support hold) counts as gripping even when the GRIP bit drops.
        rack = { x = -0.065, y = -0.280, z = -0.160, r = 0.13, pull = 0.06, mode = 'toward' },
    },
}
-- Rifles with magazines (M4 etc. use reloadType boltaction). Guesses: forward of the gun hand
-- is roughly -y, up is -z (from pistol/shotgun captures). Tune from 'grip' log lines.
SOCKETS.boltaction = {
    magwell = { x = -0.050, y = -0.100, z = 0.030, r = 0.08 },
    rack = { x = -0.030, y = 0.020, z = -0.120, r = 0.08, pull = 0.06, mode = 'any' }, -- charging handle
}

-- Built-in spots for every vanilla reload type (from logged grips / calibrations).
SOCKETS.boltactionnomag = { -- MSR788 / MSR700 / MSR7T
    -- bolt handle. Re-centred 2026-12-05 on logged grabs (left side on the converted, mirrored
    -- models, behind / above the gun hand). bolt = two-stage: pull back opens (ejects the chambered
    -- round, rounds load only while open, can't fire), push forward closes (chambers a round).
    rack = { x = -0.070, y = 0.100, z = -0.075, r = 0.10, pull = 0.06, mode = 'any', bolt = true, veto = true },
    -- Chamber-fed: rounds go in through the open action (top of the receiver, just ahead of the
    -- bolt), only while the bolt is open. Widened 2026-12-06 to span the old calibrated spot and
    -- the receiver top under the open bolt.
    port = { x = -0.055, y = -0.010, z = -0.130, r = 0.12 },
}
SOCKETS.leveraction = { -- lever is worked with the gun hand
    -- gate on the right (L92) ...
    port = { x = 0.044, y = -0.021, z = -0.177, r = 0.13,
        -- ... or the left (other lever guns): either side loads. Mirrored about the gun
        -- centreline (x ~ -0.03, from the shotgun pump grips).
        alt = { x = -0.104, y = -0.021, z = -0.177 } },
}
SOCKETS.revolver = {
    port = { x = -0.075, y = 0.019, z = -0.067, r = 0.09 },
    -- Cylinder swings out to the left. Off hand grabs the cylinder and pushes left (-x) 3.5 cm to
    -- open; grabs the swung-out cylinder (closeAt) and pushes right to close. Guesses from the
    -- loading spot; tune from 'break grab' / 'port miss' lines.
    breakTop = { x = -0.060, y = 0.000, z = -0.070, r = 0.09, pull = 0.035, axis = 'x', dir = - 1,
        closeAt = { x = -0.110, y = 0.000, z = -0.070 } },
    -- loading spot while the cylinder is swung out
    openPort = { x = -0.120, y = 0.019, z = -0.067, r = 0.10 },
}
SOCKETS.doublebarrelshotgun = {
    -- r widened 0.11 -> 0.14 for the new 45-degree open model; 'port miss' log lines give the
    -- closest approach of each missed shell to retune the centre.
    port = { x = -0.143, y = -0.133, z = -0.169, r = 0.14 },
    -- Top of the receiver / top lever, just ahead of the gun hand (guess: gun centreline from the
    -- pump socket x, height from the breech port). Off hand grabs here and pulls DOWN (+z) to
    -- break the gun open. While open, grabbing the barrels ahead of the gun hand and lifting
    -- (-z) closes it. veto: PZVR must not snap the hand into a support grip here.
    -- Moved forward 2026-12-05: opens at y -0.10..-0.18 felt too close to the trigger.
    -- closeY: close grab must be ahead of this (logged closes at y -0.08..-0.22).
    breakTop = { x = -0.080, y = -0.320, z = -0.170, r = 0.10, pull = 0.06, veto = true, closeY = -0.05 },
}
SOCKETS.doublebarrelshotgunsawn = {
    port = SOCKETS.doublebarrelshotgun.port,
    -- shorter barrels: keeps the 2026-12-05 spot
    breakTop = { x = -0.080, y = -0.220, z = -0.180, r = 0.10, pull = 0.06, veto = true, closeY = -0.05 },
}

-- Developer tool: set true to get the on-screen calibration wizard for new guns / gun mods.
-- Off for players: everything uses the built-in spots above, nobody calibrates.
local CALIBRATION_MODE = false

-- Calibration wizard: for these reload types, the first time you hold such a gun in VR you get
-- on-screen cues; grip each spot once with an empty off hand. Results are saved on the character
-- (modData VRReloadCalib) and used straight away. Add a type to FORCE_CALIBRATE to redo it.
-- Bump a type's ver to make everyone recalibrate it.
local CALIB_STEPS = {
    boltaction = {
        { 'magwell', 'MAGWELL - where the mag goes in' },
        { 'rack', 'CHARGING HANDLE - at rest' },
        { 'rackPulled', 'CHARGING HANDLE - pulled fully back' },
    },
    boltactionnomag = {
        { 'rack', 'BOLT HANDLE - at rest' },
        { 'rackPulled', 'BOLT HANDLE - pulled fully back' },
        { 'port', 'LOADING PORT - where rounds go in' },
    },
    leveraction = { -- lever is worked with the gun hand (release + regrab grip)
        ver = 2,
        { 'port', 'LOADING GATE - side of receiver, ahead of gun hand' },
    },
    revolver = {
        { 'port', 'CYLINDER - back of the cylinder' },
    },
    doublebarrelshotgun = { -- break open with the gun hand (release + regrab grip)
        ver = 2,
        { 'port', 'BREECH - back end of the barrels' },
    },
    doublebarrelshotgunsawn = {
        ver = 2,
        { 'port', 'BREECH - back end of the barrels' },
    },
}

-- Guns cycled by the gun hand: let go of grip and squeeze again within CYCLE_WINDOW ms.
-- leveraction: works the lever (racks). Double barrels break open with the off hand (breakTop socket).
local CYCLE_WINDOW = 900
local HANDOFF_MS = 1500 -- gun hand off this long (no regrab) while the other hand holds the gun: pass the gun over
local handoffRelease -- PZVR's own release, set in hookAcquire
-- bolt rifles cycle like the lever (user 2026-12-06: working the bolt with the off hand while
-- aiming puts that hand in your face). The off-hand bolt still works for loading.
local GUN_HAND_CYCLE = { leveraction = 'lever', boltactionnomag = 'bolt' }
local OPEN_MODEL = {
    -- double barrels: the vanilla models and their vanilla open (broken) meshes (custom DB removed 2026-12-07)
    ['Base.DoubleBarrelShotgun'] = 'ShotgunDoubleBarrel_OPEN',
    -- cylinder swung out; used only once the model exists (requested from the model toolchain)
    ['Base.Revolver'] = 'VRReload_Python_Open',
    ['Base.Revolver_Long'] = 'VRReload_SW629_Open',
    ['Base.Revolver_Short'] = 'VRReload_Snub_Open',
    ['Base.DoubleBarrelShotgunSawnoff'] = 'ShotgunDoubleBarrelSawn_OPEN',
}

-- Reload types calibrated per gun rather than per type (rifles differ a lot).
local PER_GUN = { boltaction = true }

local function calibStore(p)
    local md = p:getModData()
    md.VRReloadCalib = md.VRReloadCalib or { }
    local st = md.VRReloadCalib
    -- v1 stored magazine rifles under 'boltaction'; that calibration was done with the M16.
    if st.boltaction and not st ['Base.AssaultRifle'] then
        st ['Base.AssaultRifle'] = st.boltaction
    end
    st.boltaction = nil
    return st
end

local function calibKey(gun, rt)
    return PER_GUN [rt] and gun:getFullType() or rt
end

local function buildSockets(c)
    local s = { }
    if c.magwell then
        s.magwell = { x = c.magwell.x, y = c.magwell.y, z = c.magwell.z, r = 0.08 }
    end
    if c.rack then
        local pull = 0.05
        if c.rackPulled then
            local dx, dy, dz = c.rackPulled.x - c.rack.x, c.rackPulled.y - c.rack.y, c.rackPulled.z - c.rack.z
            pull = math.max(0.035, 0.6 * math.sqrt(dx * dx + dy * dy + dz * dz))
        end
        s.rack = { x = c.rack.x, y = c.rack.y, z = c.rack.z, r = 0.09, pull = pull, mode = 'any' }
    end
    if c.port then
        s.port = { x = c.port.x, y = c.port.y, z = c.port.z, r = 0.09 }
    end
    return s
end

-- Built-in sockets per gun, from logged grips. These win over calibration and skip the wizard.
local FIXED = {
    ['Base.AssaultRifle'] = {
        magwell = { x = -0.084, y = -0.158, z = 0.044, r = 0.08 },
        -- charging handle: behind and above the gun hand; pulled back = +y
        rack = { x = -0.036, y = 0.150, z = -0.035, r = 0.09, pull = 0.045, mode = 'any', veto = true },
    },
}
FIXED ['Base.AssaultRifle2'] = { -- M14
    magwell = FIXED ['Base.AssaultRifle'].magwell,
    -- op rod handle: right side, above / just ahead of the gun hand (logged grabs 2026-12-05)
    rack = { x = -0.030, y = 0.010, z = -0.175, r = 0.10, pull = 0.05, mode = 'any', veto = true },
}

FIXED ['Base.JS14_Rifle'] = { -- Mini-14
    -- M16 magwell + mesh offset of the mag tops (Mini-14 is 1.3 cm further forward, 1.2 cm higher)
    magwell = { x = -0.083, y = -0.171, z = 0.032, r = 0.08 },
    -- op rod handle: right side, ahead of the receiver. veto so PZVR doesn't take the barrel.
    rack = { x = -0.030, y = -0.030, z = -0.170, r = 0.10, pull = 0.05, mode = 'any', veto = true },
}

FIXED ['Base.JS3T_Shotgun'] = { -- JS3T pump (Mariner model): forend 0.060 further back than the M590
    port = SOCKETS.shotgun.port,
    rack = { x = -0.065, y = -0.220, z = -0.163, r = 0.13, pull = 0.06, mode = 'toward' },
}

FIXED ['Base.TrapperCarbine'] = { -- Trapper (vanilla mesh, articulated). Mesh points shifted by the
    -- M590 forend offset (hand vs mesh); guesses until logged grips. Handle is on the mesh's -x side.
    magwell = { x = -0.050, y = -0.090, z = 0.030, r = 0.09 },
    -- handle: centre of logged grabs 2026-12-06 (left side of the gun shows at +x here)
    rack = { x = 0.027, y = 0.007, z = -0.163, r = 0.10, pull = 0.035, mode = 'any', veto = true },
}

-- Hooks for add-on mods (e.g. VR Reload - Firearms B42 compatibility). Fill these from any file,
-- before or after this one loads: they are read at runtime. Keys are item full types.
--   reloadType: reload type VR Reload treats the gun as (sockets, gun-hand cycle)
--   sockets:    socket table, wins over the built-in ones (same format as FIXED)
--   visual:     VISUAL entry ({ base = 'Model', ... }), or false for no model swaps
--   openModel:  open (break / swing-out) model name, or false for none
VRReloadCompat = VRReloadCompat or { }
local C = VRReloadCompat
C.reloadType = C.reloadType or { }
C.sockets = C.sockets or { }
C.visual = C.visual or { }
C.openModel = C.openModel or { }
C.SOCKETS = SOCKETS -- built-in spots per reload type, for add-ons to reuse

local function reloadTypeOf(item)
    return C.reloadType [item:getFullType()] or tostring(item:getWeaponReloadType())
end

-- Remington 700 models (MSR788 / MSR700). The model session put the bolt on the mesh's +x, but in VR it
-- shows on the LEFT like the M24 (VR test 2026-12-07). Bolt = centre of logged grabs (attempts at
-- x -0.10..-0.13, y 0..0.12, z -0.03..-0.07); port = centre of the four logged hits (all at the forward
-- edge of the old spot, user: "ammo well is too far back").
local R700_BOLT = {
    rack = { x = - 0.105, y = 0.060, z = - 0.058, r = 0.10, pull = 0.06, mode = 'any', bolt = true, veto = true },
    port = { x = - 0.085, y = - 0.086, z = - 0.144, r = 0.10 },
}
FIXED ['Base.HuntingRifle'] = R700_BOLT -- MSR788: Remington 700
FIXED ['Base.VarmintRifle'] = R700_BOLT -- MSR700: Remington 700 Police Tactical

local function socketsFor(p, gun, rt)
    if C.sockets [gun:getFullType()] then
        return C.sockets [gun:getFullType()]
    end
    if FIXED [gun:getFullType()] then
        return FIXED [gun:getFullType()]
    end
    if not CALIBRATION_MODE then
        return SOCKETS [rt]
    end
    local c = calibStore(p) [calibKey(gun, rt)]
    if c and c.done then
        return buildSockets(c)
    end
    return SOCKETS [rt]
end

-- Hip pouch zone in head-yaw body frame (x right, y up, z back), for the LEFT side; mirrored for right.
local POUCH = { x = -0.17, y = -0.62, z = 0.05, r = 0.22 }

local S = {
    gripPrev = false,
    held = nil, -- ammo item we put in the off hand
    pouchItem = nil,
    pouchLoc = nil,
    rack = nil, -- rack gesture: {x,y,z, d0, back}
    eject = nil, -- magwell pull-out gesture start {x,y,z}
    noInsert = false, -- after pulling a mag out, block re-insert until it leaves the magwell
    vetoHand = nil, -- off hand index currently inside a veto zone
    cooldown = 0,
    lastGun = nil,
}

local function safe(fn, ...)
    local ok, err = pcall(fn, ...)
    if not ok then
        log('error: %s', tostring(err))
    end
end

-- Model script lookup, cached (a missing model would make the gun invisible).
local modelCache = { }
local function modelExists(name)
    if modelCache [name] == nil then
        local ok, m = pcall(function ()
            local sm = getScriptManager and getScriptManager() or ScriptManager.instance
            return sm:getModelScript(name) or sm:getModelScript('Base.' .. name)
        end)
        modelCache [name] = (ok and m ~= nil) and true or false
    end
    return modelCache [name]
end
local function sound(p, name)
    if name and name ~= '' then
        p:playSound(name)
    end
end

-- Ammo / chamber snapshot for shot detection. Our own reload actions refresh it (via sync),
-- so only changes made by the game itself (firing) count as shots.
local function snapshot(gun)
    S.snap = { gun = gun, ammo = gun:getCurrentAmmoCount(), chambered = gun:isRoundChambered() }
end

local function sync(p, gun)
    if syncHandWeaponFields then
        syncHandWeaponFields(p, gun)
    end
    snapshot(gun)
end

-- True once per shot fired since the last call.
local function detectShot(gun)
    local s = S.snap
    local fired = false
    if s and s.gun == gun then
        local ammo, chambered = gun:getCurrentAmmoCount(), gun:isRoundChambered()
        fired = ammo < s.ammo or (s.chambered and not chambered and not gun:isJammed())
    end
    snapshot(gun)
    return fired
end

-- Gun currently held and the physical hand index holding it (0 left, 1 right).
local function gunInHand(p)
    local prim, sec = p:getPrimaryHandItem(), p:getSecondaryHandItem()
    local w = VrApi.physicalFirearm and VrApi.physicalFirearm()
    if w and w ~= prim and w ~= sec then
        w = nil
    end
    if not w then
        for _, it in ipairs({ prim, sec }) do
            if it and instanceof(it, 'HandWeapon') and it:isRanged() then
                w = it
                break
            end
        end
    end
    if not w then
        return nil
    end
    -- Physical hand holding it (works for left- or right-handed play).
    if PZVREquipment and PZVREquipment.owner then
        local ok, o = pcall(PZVREquipment.owner, w)
        if ok and (o == 0 or o == 1) then
            return w, o
        end
    end
    local dom = VrApi.dominantHandIndex()
    return w, (w == prim) and dom or (1 - dom)
end

local function gunIsPrimary(p, gun)
    return p:getPrimaryHandItem() == gun
end

-- Item in the off hand, ignoring the gun itself (two-handed guns fill both slots).
local function offItem(p, gun)
    local it = gunIsPrimary(p, gun) and p:getSecondaryHandItem() or p:getPrimaryHandItem()
    if it == gun then
        return nil
    end
    return it
end

local function setOffItem(p, gun, item)
    if item == nil and gun:isTwoHandWeapon() then
        item = gun
    end
    if gunIsPrimary(p, gun) then
        p:setSecondaryHandItem(item)
    else
        p:setPrimaryHandItem(item)
    end
end

local function ammoKey(gun)
    local at = gun:getAmmoType()
    if not at then
        return nil
    end
    if type(at) == 'string' then
        return at
    end
    return at:getItemKey()
end

local function inHands(p, item)
    return item == p:getPrimaryHandItem() or item == p:getSecondaryHandItem()
end

-- Best thing to show in the pouch: fullest compatible magazine, else one loose round.
local function pickPouchItem(p, gun)
    local inv = p:getInventory()
    local magType = gun:getMagazineType()
    if magType and magType ~= '' then
        local best, bestCount = nil, - 1
        local mags = inv:getAllTypeRecurse(magType)
        for i = 0, mags:size() - 1 do
            local m = mags:get(i)
            if m ~= S.held and not inHands(p, m) and m:getCurrentAmmoCount() > bestCount then
                best, bestCount = m, m:getCurrentAmmoCount()
            end
        end
        return best
    end
    if gun:getCurrentAmmoCount() >= gun:getMaxAmmo() then
        return nil -- full: nothing to load
    end
    local key = ammoKey(gun)
    if not key then
        return nil
    end
    local rounds = inv:getAllTypeRecurse(key)
    for i = 0, rounds:size() - 1 do
        local r = rounds:get(i)
        if r ~= S.held and not inHands(p, r) then
            return r
        end
    end
    return nil
end

local function clearPouch(p)
    if S.pouchItem then
        if p:getAttachedItem(S.pouchLoc) == S.pouchItem then
            p:removeAttachedItem(S.pouchItem)
        end
        S.pouchItem = nil
        S.pouchLoc = nil
    end
end

local function showPouch(p, item, off)
    local loc = off == 0 and 'VRReload Pouch L' or 'VRReload Pouch R'
    if S.pouchItem == item and S.pouchLoc == loc then
        return
    end
    clearPouch(p)
    if item then
        p:setAttachedItem(loc, item)
        S.pouchItem = item
        S.pouchLoc = loc
    end
end

-- Off-hand position in the gun hand's grip frame, normalised to a right-handed hold:
-- a gun in the left hand mirrors x, so sockets and calibrations work for either hand.
local function offInGun(gunHand, off)
    local x = VRReloadApi.handInHand(gunHand, off, 0)
    if gunHand == 0 then
        x = - x
    end
    return x, VRReloadApi.handInHand(gunHand, off, 1), VRReloadApi.handInHand(gunHand, off, 2)
end

-- Off hand holding the gun as a support grip (on the barrel / forend), empty-handed.
-- PZVR's own hold state counts: on Index-style squeeze grips the GRIP button bit is often
-- 0 while the hand is still closed on the gun.
local function offSupporting(p, gun, gunHand)
    local off = 1 - gunHand
    if offItem(p, gun) then
        return false
    end
    local pzvrHeld = PZVR and PZVR.desired and PZVR.desired [off] == gun
    if not pzvrHeld and not VRReloadApi.down(off, GRIP) then
        return false
    end
    local x, y, z = offInGun(gunHand, off)
    local d = math.sqrt(x * x + y * y + z * z)
    return d >= 0.08 and d <= 0.8
end

local function dist(x, y, z, s)
    local dx, dy, dz = x - s.x, y - s.y, z - s.z
    return math.sqrt(dx * dx + dy * dy + dz * dz)
end

-- Distance to a socket, or to its alternative position (alt) when it has one.
local function sdist(x, y, z, s)
    local d = dist(x, y, z, s)
    if s.alt then
        d = math.min(d, dist(x, y, z, s.alt))
    end
    return d
end

local function nearPouch(off)
    local x = VRReloadApi.handInBody(off, 0)
    local y = VRReloadApi.handInBody(off, 1)
    local z = VRReloadApi.handInBody(off, 2)
    local px = off == 0 and POUCH.x or - POUCH.x
    local dx, dy, dz = x - px, y - POUCH.y, z - POUCH.z
    local d = math.sqrt(dx * dx + dy * dy + dz * dz)
    return d <= POUCH.r, d, x, y, z
end

local function rackGun(p, gun)
    -- Mirrors ISRackFirearm:rackBullet / ejectSpentRounds.
    if gun:haveChamber() then
        if gun:isJammed() and gun:checkUnJam(p) then
            sync(p, gun)
            return
        end
        if not gun:isJammed() and gun:isRoundChambered() then
            p:getInventory():AddItem(instanceItem(ammoKey(gun)))
        end
        gun:setRoundChambered(false)
        gun:setJammed(false)
        if gun:getCurrentAmmoCount() >= gun:getAmmoPerShoot() then
            gun:setRoundChambered(true)
            gun:setCurrentAmmoCount(gun:getCurrentAmmoCount() - gun:getAmmoPerShoot())
        end
    else
        gun:setJammed(false)
    end
    if gun:getSpentRoundCount() > 0 then
        gun:setSpentRoundCount(0)
    elseif gun:isSpentRoundChambered() then
        gun:setSpentRoundChambered(false)
    end
    sync(p, gun)
    sound(p, gun:getRackSound())
    log('rack %s ammo=%d chambered=%s', gun:getFullType(), gun:getCurrentAmmoCount(), tostring(gun:isRoundChambered()))
end

-- Two-stage bolt (bolt-action rifles). Open: chambered round comes out, firing blocked.
-- Close: chambers the next round. State on the gun: VRReloadBoltOpen, VRReloadBoltRest (hand
-- position where the bolt was grabbed closed, in gun-hand frame).
local function boltOpen(gun)
    return gun:getModData().VRReloadBoltOpen == true
end

local function openBolt(p, gun, rest)
    local md = gun:getModData()
    if gun:isRoundChambered() and not gun:isJammed() then
        p:getInventory():AddItem(instanceItem(ammoKey(gun)))
    end
    gun:setRoundChambered(false)
    gun:setSpentRoundChambered(false)
    gun:setSpentRoundCount(0)
    gun:setJammed(true) -- can't fire with the bolt open
    md.VRReloadBoltOpen = true
    md.VRReloadBoltRest = { x = rest.x, y = rest.y, z = rest.z }
    sync(p, gun)
    sound(p, gun:getRackSound())
    log('bolt open %s ammo=%d', gun:getFullType(), gun:getCurrentAmmoCount())
end

local function closeBolt(p, gun)
    local md = gun:getModData()
    gun:setJammed(false)
    if gun:getCurrentAmmoCount() >= gun:getAmmoPerShoot() then
        gun:setRoundChambered(true)
        gun:setCurrentAmmoCount(gun:getCurrentAmmoCount() - gun:getAmmoPerShoot())
    end
    md.VRReloadBoltOpen = nil
    sync(p, gun)
    sound(p, gun:getInsertAmmoStopSound() or gun:getRackSound())
    log('bolt close %s ammo=%d chambered=%s', gun:getFullType(), gun:getCurrentAmmoCount(),
        tostring(gun:isRoundChambered()))
end

local function insertMag(p, gun, mag)
    gun:setCurrentAmmoCount(mag:getCurrentAmmoCount())
    gun:setContainsClip(true)
    S.held = nil
    setOffItem(p, gun, nil)
    p:getInventory():Remove(mag)
    sync(p, gun)
    sound(p, gun:getInsertAmmoSound())
    sound(p, gun:getInsertAmmoStopSound())
    log('mag in %s ammo=%d', gun:getFullType(), gun:getCurrentAmmoCount())
end

local function ejectMagToHand(p, gun)
    local mag = instanceItem(gun:getMagazineType())
    mag:setCurrentAmmoCount(gun:getCurrentAmmoCount())
    p:getInventory():AddItem(mag)
    gun:setContainsClip(false)
    gun:setCurrentAmmoCount(0)
    sync(p, gun)
    sound(p, gun:getEjectAmmoSound())
    setOffItem(p, gun, mag)
    S.held = mag
    log('mag out %s mag=%d', gun:getFullType(), mag:getCurrentAmmoCount())
end

local refreshOpenModel -- set below setOpen: open model showing the rounds now in the cylinder

local function loadRound(p, gun, round)
    gun:setCurrentAmmoCount(gun:getCurrentAmmoCount() + 1)
    S.held = nil
    setOffItem(p, gun, nil)
    p:getInventory():Remove(round)
    sync(p, gun)
    refreshOpenModel(p, gun)
    sound(p, gun:getInsertAmmoSound())
    log('round in %s ammo=%d/%d', gun:getFullType(), gun:getCurrentAmmoCount(), gun:getMaxAmmo())
end

-- Guns with skins (WeaponSpritesByIndex, e.g. Firearms B42) draw the indexed sprite and ignore
-- setWeaponSprite while modelIndex ~= -1: drop to the plain sprite so VR Reload models show.
local function applySprite(gun, name)
    pcall(function ()
        if gun:getModelIndex() ~= - 1 then
            gun:getModData().VRReloadModelIndex = gun:getModelIndex()
            gun:setModelIndex(- 1)
        end
    end)
    gun:setWeaponSprite(name)
end

-- Break-open state lives on the gun. While open it cannot fire (held jammed) and shows the open model.
local function isOpen(gun)
    return gun:getModData().VRReloadOpen == true
end

-- Open model: <open>, or <open><n> with n rounds showing in the swung-out cylinder when that model exists
-- (revolvers: build.py makes _Open1.._Open6). The game counts rounds, not chambers: they fill from chamber 1.
local function openModelFor(gun)
    local m = OPEN_MODEL [gun:getFullType()]
    if C.openModel [gun:getFullType()] ~= nil then
        m = C.openModel [gun:getFullType()] or nil
    end
    if not (m and modelExists(m)) then
        return nil
    end
    local n = math.min(gun:getCurrentAmmoCount(), 6)
    if n > 0 and modelExists(m .. n) then
        return m .. n
    end
    return m
end

local function setOpen(p, gun, open)
    local md = gun:getModData()
    if open == (md.VRReloadOpen == true) then
        return
    end
    if open then
        md.VRReloadOpen = true
        md.VRReloadWasJammed = gun:isJammed()
        md.VRReloadSprite = gun:getWeaponSprite()
        gun:setJammed(true)
        local m = openModelFor(gun)
        if m then
            applySprite(gun, m)
        end
        sound(p, gun:getEjectAmmoStartSound() or gun:getEjectAmmoSound())
    else
        md.VRReloadOpen = nil
        gun:setJammed(md.VRReloadWasJammed == true)
        if md.VRReloadSprite then
            applySprite(gun, md.VRReloadSprite)
        end
        md.VRReloadWasJammed = nil
        md.VRReloadSprite = nil
        sound(p, gun:getInsertAmmoStopSound() or gun:getRackSound())
    end
    sync(p, gun)
    -- re-equip so the hand model picks up the sprite change
    pcall(function ()
        p:resetEquippedHandsModels()
    end)
    log('%s %s', open and 'open' or 'close', gun:getFullType())
end

refreshOpenModel = function (p, gun)
    if not isOpen(gun) then
        return
    end
    local m = openModelFor(gun)
    if m and m ~= gun:getWeaponSprite() then
        applySprite(gun, m)
        sync(p, gun)
        pcall(function ()
            p:resetEquippedHandsModels()
        end)
    end
end

-- Magazine rifles: vanilla always draws the mag (it is baked into the mesh) but ships NoMag
-- meshes it never uses. Show them while the gun has no magazine.
local NOMAG_MODEL = { } -- M14 now uses VRReload_M14 (VISUAL)
-- Articulated VRReload models: <base>[_Back][_NoMag]. _Back = slide / charging handle pulled back,
-- shown while racking and (lockBack) when the slide locks open on an empty magazine.
local RECOIL_MS = 70
local VISUAL = {
    -- recoil: slide cycles back for RECOIL_MS on every shot
    ['Base.Pistol'] = { base = 'VRReload_M9', lockBack = true, recoil = true },
    ['Base.AssaultRifle'] = { base = 'VRReload_M16', lockBack = false, flatWithOptic = true },
    ['Base.Pistol2'] = { base = 'VRReload_M1911', lockBack = true, recoil = true },
    ['Base.Pistol3'] = { base = 'VRReload_DEagle', lockBack = true, recoil = true },
    ['Base.AssaultRifle2'] = { base = 'VRReload_M14', lockBack = true },
    -- tube magazine: no _NoMag variant; _Back = pump pulled back
    ['Base.Shotgun'] = { base = 'VRReload_M590', noMag = true },
    -- bolt actions: _Back = bolt open (shown while VRReloadBoltOpen); falls back if not built
    ['Base.HuntingRifle'] = { base = 'VRReload_HuntingRifle', noMag = true },
    ['Base.MSR7T_Rifle'] = { base = 'VRReload_M24', noMag = true },
    -- queued models: ignored until the base model exists
    ['Base.ShotgunSawnoff'] = { base = 'VRReload_M590Sawn', noMag = true },
    ['Base.JS14_Rifle'] = { base = 'VRReload_Mini14', lockBack = true },
    ['Base.JS3T_Shotgun'] = { base = 'VRReload_JS3T', noMag = true },
    ['Base.TrapperCarbine'] = { base = 'VRReload_Trapper', lockBack = true },
    ['Base.VarmintRifle'] = { base = 'VRReload_R700T', noMag = true }, -- Remington 700 Police Tactical
}
local function hasOptic(gun)
    local ok, part = pcall(function ()
        return gun:getWeaponPart('Scope')
    end)
    return ok and part ~= nil
end
local function setSprite(p, gun, name)
    if gun:getWeaponSprite() ~= name then
        applySprite(gun, name)
        pcall(function ()
            p:resetEquippedHandsModels()
        end)
    end
end
local function updateVisual(p, gun)
    local v = VISUAL [gun:getFullType()]
    if C.visual [gun:getFullType()] ~= nil then
        v = C.visual [gun:getFullType()] or nil
    end
    if not v then
        return false
    end
    local md = gun:getModData()
    if v.lockBack and gun:haveChamber() and not gun:isRoundChambered() and gun:isContainsClip() and gun:getCurrentAmmoCount() == 0 then
        md.VRReloadLocked = true
    end
    local recoiling = v.recoil and S.recoilGun == gun and getTimestampMs() < (S.recoilUntil or 0)
    local flat = v.flatWithOptic and hasOptic(gun)
    local stem = v.base .. (flat and '_Flat' or '')
    local tail = (v.noMag or gun:isContainsClip()) and '' or '_NoMag'
    local back = ''
    if md.VRReloadLocked == true or md.VRReloadBoltOpen == true or recoiling then
        back = '_Back'
    elseif S.rackVisual == gun then
        -- partial travel: _Back1 (1/3) / _Back2 (2/3) when those models exist, else _Back past half
        local f = S.rackFrac or 1
        if f >= 0.85 then
            back = '_Back'
        elseif f >= 0.5 then
            back = modelExists(stem .. '_Back2' .. tail) and '_Back2' or '_Back'
        elseif modelExists(stem .. '_Back1' .. tail) then
            back = '_Back1'
        end
    end
    if not modelExists(stem .. tail) then
        -- converted model not built: leave the gun's own sprite alone
        if S.missingLogged ~= stem .. tail then
            S.missingLogged = stem .. tail
            log('model %s not found, %s keeps its own model', stem .. tail, gun:getFullType())
        end
        return false
    end
    local name = stem .. back .. tail
    if not modelExists(name) then
        name = stem .. tail -- moving-part model not built yet: keep the static one
    end
    setSprite(p, gun, name)
    return true
end
local function updateMagModel(p, gun)
    if updateVisual(p, gun) then
        return
    end
    local nomag = NOMAG_MODEL [gun:getFullType()]
    if not nomag or isOpen(gun) then
        return
    end
    local md = gun:getModData()
    local current = gun:getWeaponSprite()
    if not gun:isContainsClip() then
        if current ~= nomag then
            md.VRReloadMagSprite = current
            gun:setWeaponSprite(nomag)
            pcall(function ()
                p:resetEquippedHandsModels()
            end)
        end
    elseif current == nomag then
        gun:setWeaponSprite(md.VRReloadMagSprite or gun:getOriginalWeaponSprite())
        md.VRReloadMagSprite = nil
        pcall(function ()
            p:resetEquippedHandsModels()
        end)
    end
end

-- Gun-hand grip release + regrab. Returns true on the regrab.
-- Release edge: GRIP button going up, or PZVR asking to release the gun from that hand (vetoed
-- in the release hook). Regrab edge: GRIP button going down, or PZVR asking to grab it again
-- (acquire hook sets S.gunRegrab).
local function gunHandCycle(gun, gunHand, now)
    local g = VRReloadApi.down(gunHand, GRIP)
    local fired = false
    if S.gunGripPrev and not g then
        S.gunGripUpAt = now
    elseif g and not S.gunGripPrev and S.gunGripUpAt and now - S.gunGripUpAt <= CYCLE_WINDOW then
        fired = true
        S.gunGripUpAt = nil
    end
    S.gunGripPrev = g
    if S.gunRegrab then
        if not fired and S.gunGripUpAt and now - S.gunGripUpAt <= CYCLE_WINDOW then
            fired = true
            S.gunGripUpAt = nil
        end
        S.gunRegrab = nil
    end
    return fired
end

-- On-screen cue. Halo notes are not visible in VR, but PZVR floats any new UI window in front
-- of you, so the cue is a small panel.
require 'ISUI/ISPanel'
local CuePanel = ISPanel:derive('VRReloadCue')
function CuePanel:prerender()
    self:drawRect(0, 0, self.width, self.height, 0.85, 0, 0, 0)
    self:drawRectBorder(0, 0, self.width, self.height, 1, self.r, self.g, self.b)
end
function CuePanel:render()
    local y = 8
    for _, line in ipairs(self.lines or { }) do
        self:drawText(line, 12, y, self.r, self.g, self.b, 1, UIFont.Large)
        y = y + getTextManager():getFontHeight(UIFont.Large) + 4
    end
end
local cue
local function showCue(lines, r, g, b)
    local tm = getTextManager()
    local w, lh = 0, tm:getFontHeight(UIFont.Large) + 4
    for _, line in ipairs(lines) do
        w = math.max(w, tm:MeasureStringX(UIFont.Large, line))
    end
    local h = # lines * lh + 16
    w = w + 24
    if not cue then
        cue = CuePanel:new(getCore():getScreenWidth() / 2 - w / 2, getCore():getScreenHeight() * 0.25, w, h)
        cue:initialise()
        cue:addToUIManager()
    end
    cue.lines = lines
    cue.r, cue.g, cue.b = r or 1, g or 0.85, b or 0.3
    cue:setWidth(w)
    cue:setHeight(h)
    cue:setVisible(true)
end
local function hideCue()
    if cue then
        cue:setVisible(false)
        cue:removeFromUIManager()
        cue = nil
    end
end
local function ding()
    pcall(function ()
        getSoundManager():playUISound('UISelectListItem')
    end)
end
S.hideCue = hideCue

-- Returns true while the calibration wizard owns this gun (normal reload actions paused).
function S.calibrate(p, gun, gunHand, rt)
    local steps = CALIB_STEPS [rt]
    if FIXED [gun:getFullType()] or not CALIBRATION_MODE then
        steps = nil
    end
    if not steps then
        if cue and getTimestampMs() >= (S.cueHideAt or 0) then
            hideCue()
        end
        return false
    end
    local store = calibStore(p)
    local key = calibKey(gun, rt)
    local c = store [key]
    if c and (c.ver or 1) ~= (steps.ver or 1) then
        log('CALIB %s outdated (v%s -> v%s), redoing', key, tostring(c.ver or 1), tostring(steps.ver or 1))
        c = nil
        store [key] = nil
    end
    if c and c.done then
        if cue and getTimestampMs() >= (S.cueHideAt or 0) then
            hideCue()
        end
        return false
    end
    if not c then
        c = { step = 1, ver = steps.ver or 1 }
        store [key] = c
        log('CALIB start %s (%s)', rt, gun:getFullType())
    end
    clearPouch(p)
    local off = 1 - gunHand
    local grip = VRReloadApi.down(off, GRIP)
    local pressed = grip and not S.gripPrev
    S.gripPrev = grip
    local now = getTimestampMs()
    local step = steps [c.step]
    if now >= (S.calibNoteAt or 0) then
        S.calibNoteAt = now + 500
        showCue({
            string.format('CALIBRATE %s  (%d/%d)', gun:getDisplayName(), c.step, # steps),
            'Off hand: squeeze grip at',
            step [2],
        })
    end
    if pressed and not offItem(p, gun) then
        local x, y, z = offInGun(gunHand, off)
        c [step [1]] = { x = x, y = y, z = z }
        log('CALIB %s %s %s = %.3f,%.3f,%.3f', rt, gun:getFullType(), step [1], x, y, z)
        c.step = c.step + 1
        S.calibNoteAt = 0
        if c.step > # steps then
            c.done = true
            local b = buildSockets(c)
            log('CALIB done %s magwell=%s rack=%s pull=%s port=%s', rt,
                c.magwell and string.format('%.3f,%.3f,%.3f', c.magwell.x, c.magwell.y, c.magwell.z) or '-',
                c.rack and string.format('%.3f,%.3f,%.3f', c.rack.x, c.rack.y, c.rack.z) or '-',
                b.rack and string.format('%.3f', b.rack.pull) or '-',
                c.port and string.format('%.3f,%.3f,%.3f', c.port.x, c.port.y, c.port.z) or '-')
            ding()
            showCue({ 'CALIBRATED ' .. gun:getDisplayName(), 'Reload it now' }, 0.4, 1, 0.4)
            S.cueHideAt = now + 2500
        else
            ding()
            showCue({ 'Got it' }, 0.4, 1, 0.4)
            S.calibNoteAt = now + 700
        end
    end
    return true
end

local function tick()
    if not VrApi or VrApi.status() ~= 'VR_ACTIVE' or not VRReloadApi.ready() then
        return
    end
    local p = getPlayer()
    if not p or p:isDead() then
        return
    end
    local gun, gunHand = gunInHand(p)
    if not gun then
        S.hideCue()
        clearPouch(p)
        if S.held and inHands(p, S.held) then
            -- gun put away while holding ammo: leave it in inventory
            if p:getSecondaryHandItem() == S.held then
                p:setSecondaryHandItem(nil)
            end
            if p:getPrimaryHandItem() == S.held then
                p:setPrimaryHandItem(nil)
            end
        end
        S.held = nil
        S.rack = nil
        S.eject = nil
        S.brk = nil
        S.vetoHand = nil
        S.gripPrev = false
        return
    end
    local rt = reloadTypeOf(gun)
    if S.calibrate(p, gun, gunHand, rt) then
        return
    end
    local sockets = socketsFor(p, gun, rt)
    if not sockets then
        if S.lastGun ~= gun then
            log('no sockets for reloadType=%s (%s)', tostring(gun:getWeaponReloadType()), gun:getFullType())
            S.lastGun = gun
        end
        return
    end
    S.lastGun = gun
    local off = 1 - gunHand
    local now = getTimestampMs()
    if detectShot(gun) then
        S.recoilGun = gun
        S.recoilUntil = now + RECOIL_MS
    end
    safe(updateMagModel, p, gun)
    local cycle = GUN_HAND_CYCLE [rt]
    local supported = cycle and offSupporting(p, gun, gunHand)
    if cycle and (supported and true or false) ~= (S.supportGun == gun) then
        log('%s support %s (gunHand=%d)', gun:getFullType(), supported and 'on' or 'off', gunHand)
    end
    S.supportGun = supported and gun or nil
    if cycle and gunHandCycle(gun, gunHand, now) then
        if not supported then
            log('%s gun-hand regrab ignored: off hand not supporting', gun:getFullType())
        elseif cycle == 'lever' then
            safe(rackGun, p, gun)
        elseif cycle == 'bolt' then
            -- left open by the off hand (loading): the regrab closes it; else a full cycle
            if boltOpen(gun) then
                safe(closeBolt, p, gun)
            else
                safe(rackGun, p, gun)
            end
        else
            safe(setOpen, p, gun, not isOpen(gun))
        end
    elseif not cycle then
        S.gunGripPrev = nil
        S.gunGripUpAt = nil
    end
    -- Hand-off: the gun hand let go (release vetoed as half a cycle gesture) and did not grab
    -- again within HANDOFF_MS while the off hand still holds the gun. Pass the gun to the off
    -- hand, so lever and bolt guns can be swapped to the left hand like any other gun.
    local ho = S.handoff
    if ho then
        if ho.item ~= gun or ho.hand ~= gunHand or VRReloadApi.down(gunHand, GRIP) or not supported then
            S.handoff = nil
        elseif now - ho.at > HANDOFF_MS then
            S.handoff = nil
            local ok, err = pcall(handoffRelease, p, ho.hand, gun, '')
            log('%s handed to the other hand (%s)', gun:getFullType(), ok and tostring(err) or ('error ' .. tostring(err)))
            S.gunGripPrev = nil
            S.gunGripUpAt = nil
            S.supportGun = nil
        end
    end
    local grip = VRReloadApi.down(off, GRIP)
    local pressed = grip and not S.gripPrev
    local releasedGrip = (not grip) and S.gripPrev
    S.gripPrev = grip

    -- Lost track of our held item (PZVR or something else took it away).
    local held = offItem(p, gun)
    if S.held and held ~= S.held then
        S.held = nil
    end

    -- Pouch display: fullest mag / next round, while the gun is out.
    safe(function ()
        showPouch(p, pickPouchItem(p, gun), off)
    end)

    local x, y, z = offInGun(gunHand, off)

    if S.noInsert and (not sockets.magwell or dist(x, y, z, sockets.magwell) > 0.12) then
        S.noInsert = false
    end

    -- Holding ammo: contact insert.
    if S.held and now >= S.cooldown then
        local item = S.held
        local port = (isOpen(gun) and sockets.openPort) or sockets.port
        if sockets.magwell and not S.noInsert and item:getFullType() == gun:getMagazineType() and not gun:isContainsClip()
        and dist(x, y, z, sockets.magwell) <= sockets.magwell.r then
            log('magwell hit %s at=(%.3f %.3f %.3f)', gun:getFullType(), x, y, z)
            S.loadVeto = true
            S.vetoHand = off
            safe(insertMag, p, gun, item)
            S.cooldown = now + 400
            return
        end
        if port and item:getFullType() == ammoKey(gun) and gun:getCurrentAmmoCount() < gun:getMaxAmmo()
        and (not sockets.breakTop or isOpen(gun))
        and (not (sockets.rack and sockets.rack.bolt) or boltOpen(gun))
        and sdist(x, y, z, port) <= port.r then
            log('port hit %s at=(%.3f %.3f %.3f)', gun:getFullType(), x, y, z)
            S.loadVeto = true -- hand still closed by the receiver: don't let PZVR take the barrel
            S.vetoHand = off
            safe(loadRound, p, gun, item)
            S.cooldown = now + 250
            return
        end
        -- closest approach of a held round to the port, for tuning
        if port and item:getFullType() == ammoKey(gun) then
            local d = sdist(x, y, z, port)
            if not S.portMin or S.portMin.item ~= item or d < S.portMin.d then
                S.portMin = { item = item, d = d, x = x, y = y, z = z }
            end
        end
        if releasedGrip then
            -- let go away from a socket: back into inventory (pouch shows it again)
            S.held = nil
            setOffItem(p, gun, nil)
            log('put back %s', item:getFullType())
            local m = S.portMin
            if m and m.item == item then
                log('port miss %s closest=(%.3f %.3f %.3f) d=%.3f r=%.2f open=%s', gun:getFullType(),
                    m.x, m.y, m.z, m.d, port.r, tostring(isOpen(gun)))
            end
            S.portMin = nil
        end
        return
    end

    -- Veto zone for PZVR support grip (pistol slide).
    local rs = sockets.rack
    S.vetoHand = nil
    -- after loading a round / mag the hand is still closed next to the gun: no support grab until
    -- the grip is released
    if S.loadVeto then
        if grip then
            S.vetoHand = off
        else
            S.loadVeto = nil
        end
    end
    if rs and rs.veto and not held and dist(x, y, z, rs) <= rs.r then
        S.vetoHand = off
    end
    -- magwell: a hand on the magazine pulls it, not a support grip on the barrel (M16, Mini-14)
    if sockets.magwell and not held and gun:isContainsClip()
    and dist(x, y, z, sockets.magwell) <= sockets.magwell.r then
        S.vetoHand = off
    end
    -- open bolt: the handle sits back from its rest spot
    if rs and rs.bolt and not held and boltOpen(gun)
    and dist(x, y, z, gun:getModData().VRReloadBoltRest or rs) <= rs.pull + rs.r then
        S.vetoHand = off
    end

    -- Swing-open actions (sockets.breakTop): grab the spot and move along `axis` in `dir` to open,
    -- the opposite way to close. Double barrel: pull the top down (+z), lift the barrels to close
    -- (close grab anywhere ahead of closeY). Revolver: push the cylinder out left (-x), push it back
    -- in to close (close grab near the swung-out cylinder, closeAt).
    local bt = sockets.breakTop
    if bt then
        local open = isOpen(gun)
        local axis, dir = bt.axis or 'z', bt.dir or 1
        local pos = { x = x, y = y, z = z }
        if bt.veto and not held and dist(x, y, z, open and bt.closeAt or bt) <= bt.r then
            S.vetoHand = off
        end
        if grip and not held then
            if not S.brk and pressed and now >= S.cooldown then
                if not open and dist(x, y, z, bt) <= bt.r then
                    S.brk = { at = pos [axis], dir = dir }
                elseif open and bt.closeAt then
                    if dist(x, y, z, bt.closeAt) <= bt.r then
                        S.brk = { at = pos [axis], dir = - dir }
                    end
                elseif open and y < (bt.closeY or bt.y) and not nearPouch(off) then
                    local d = math.sqrt(x * x + y * y + z * z)
                    if d >= 0.10 and d <= 0.8 then
                        S.brk = { at = pos [axis], dir = - dir }
                    end
                end
                if S.brk then
                    log('break grab %s %s gunLocal=(%.3f %.3f %.3f) dTop=%.3f', gun:getFullType(),
                        open and 'close' or 'open', x, y, z, dist(x, y, z, bt))
                end
            end
            if S.brk then
                local travel = (pos [axis] - S.brk.at) * S.brk.dir
                if not S.brk.done and travel >= bt.pull then
                    S.brk.done = true
                    safe(setOpen, p, gun, S.brk.dir == dir)
                    S.cooldown = now + 300
                end
                return
            end
        elseif not grip then
            S.brk = nil
        end
    end

    -- Rack / pump gesture. Starts when grip is held inside the zone (no fresh press needed,
    -- so a hand already on the pump works). Fires once per stroke, re-arms on the return.
    -- On a fresh press, a mag pull wins over a rack when the hand is nearer the magwell.
    local magPull = false
    if pressed and sockets.magwell and gun:isContainsClip() and not S.eject then
        local dm = dist(x, y, z, sockets.magwell)
        magPull = dm <= sockets.magwell.r and (not rs or dm < dist(x, y, z, rs))
    end

    -- Pump: a hand resting on it (PZVR support hold) counts as gripping; the GRIP bit drops on
    -- squeeze-style controllers while the hand stays closed.
    local rackGrip = grip
    if rs and rs.mode == 'toward' and not grip and PZVR and PZVR.desired and PZVR.desired [off] == gun then
        rackGrip = true
    end
    if rs and rackGrip and not held and not magPull and not S.eject then
        -- pump (toward) may start from a hand already holding it; slide needs a fresh grab
        if not S.rack and rs.bolt and pressed and boltOpen(gun) then
            -- re-grab an open bolt near where it was left (rest + pulled-back travel)
            local rest = gun:getModData().VRReloadBoltRest or rs
            if dist(x, y, z, rest) <= rs.pull + rs.r then
                S.rack = { x = rest.x, y = rest.y, z = rest.z, back = true, grabY = y }
                log('bolt grab open %s gunLocal=(%.3f %.3f %.3f)', gun:getFullType(), x, y, z)
            end
        elseif not S.rack and dist(x, y, z, rs) <= rs.r and (pressed or rs.mode == 'toward') then
            S.rack = { x = x, y = y, z = z, back = false }
        end
        if S.rack then
            local r = S.rack
            local travel
            if rs.mode == 'toward' then
                -- along the barrel only: back toward the gun hand is +y
                travel = y - r.y
            else
                local dx, dy, dz = x - r.x, y - r.y, z - r.z
                travel = math.sqrt(dx * dx + dy * dy + dz * dz)
            end
            S.rackFrac = math.max(0, math.min(1, travel / rs.pull))
            S.rackVisual = (S.rackFrac > 0.15) and gun or nil
            if rs.bolt then
                -- one open and one close per grab: after closing, the hand pushed past the rest spot
                -- is still `pull` away from it, which used to re-open (and eject) every frame.
                if r.closed then
                    return
                end
                if not r.back and travel >= rs.pull then
                    r.back = true
                    safe(openBolt, p, gun, r)
                elseif r.back and (y - r.y) <= rs.pull * 0.35 and (not r.grabY or y <= r.grabY - 0.015) then
                    -- closed: pushed forward to (or past) the rest position along the barrel
                    r.back = false
                    r.closed = true
                    safe(closeBolt, p, gun)
                end
            elseif not r.back and travel >= rs.pull then
                r.back = true
                gun:getModData().VRReloadLocked = nil
                safe(rackGun, p, gun)
            elseif r.back and travel <= rs.pull * 0.35 then
                r.back = false
            end
            return
        end
    elseif not rackGrip then
        S.rack = nil
        S.rackVisual = nil
        S.rackFrac = nil
    end

    -- Magwell pull-out gesture in progress.
    if S.eject then
        if not grip or held or not gun:isContainsClip() then
            S.eject = nil
        else
            local dx, dy, dz = x - S.eject.x, y - S.eject.y, z - S.eject.z
            if math.sqrt(dx * dx + dy * dy + dz * dz) >= 0.05 then
                S.eject = nil
                S.noInsert = true
                safe(ejectMagToHand, p, gun)
                S.cooldown = now + 300
            end
        end
        return
    end

    if not pressed or now < S.cooldown or held then
        return
    end

    -- Empty off hand, grip just pressed: decide by nearest socket.
    local dMag = sockets.magwell and dist(x, y, z, sockets.magwell) or 99
    local dRack = sockets.rack and dist(x, y, z, sockets.rack) or 99
    local hip, dHip, bx, by, bz = nearPouch(off)
    log('grip off=%d gunLocal=(%.3f %.3f %.3f) body=(%.2f %.2f %.2f) dMag=%.3f dRack=%.3f dHip=%.3f',
        off, x, y, z, bx, by, bz, dMag, dRack, dHip)

    if sockets.magwell and gun:isContainsClip() and dMag <= sockets.magwell.r and dMag <= dRack then
        S.eject = { x = x, y = y, z = z } -- pull 5 cm to take the mag out
        return
    end
    if hip and S.pouchItem then
        local item = S.pouchItem
        clearPouch(p)
        setOffItem(p, gun, item)
        S.held = item
        S.cooldown = now + 250
        log('grab %s from hip', item:getFullType())
    end
end

-- Refuse PZVR's off-hand support grip while the hand is on the pistol slide, so the hand
-- stays where you put it (on top) instead of snapping under the gun.
local hooked = false
local function hookAcquire()
    if hooked or not PZVREquipment or not PZVREquipment.acquire then
        return
    end
    hooked = true
    local native = PZVREquipment.acquire
    PZVREquipment.acquire = function (p, h, item, ...)
        if S.vetoHand == h and item and instanceof(item, 'HandWeapon') and item:isRanged()
        and (p:getPrimaryHandItem() == item or p:getSecondaryHandItem() == item) then
            return false
        end
        -- Off hand busy (working a bolt / handle / break, pulling a mag, or holding ammo):
        -- don't let PZVR turn it into a support grip on the barrel.
        if (S.rack or S.brk or S.eject or S.held) and item and instanceof(item, 'HandWeapon') and item:isRanged() then
            local g, gunHand = gunInHand(p)
            if g == item and h ~= gunHand then
                return false
            end
        end
        -- Gun hand re-grabbing a lever / break-open gun: regrab half of the cycle gesture.
        if item and instanceof(item, 'HandWeapon') and item:isRanged()
        and GUN_HAND_CYCLE [reloadTypeOf(item)] then
            local g, gunHand = gunInHand(p)
            if g == item and h == gunHand then
                S.gunRegrab = true
            end
        end
        return native(p, h, item, ...)
    end
    log('hooked PZVREquipment.acquire')
    -- Lever / break-open guns: letting go of grip in the air works the action instead of dropping
    -- the gun. Holstering at a body slot (key set) still works.
    if PZVREquipment.release then
        local nativeRelease = PZVREquipment.release
        handoffRelease = nativeRelease
        PZVREquipment.release = function (p, h, item, key, ...)
            if item and instanceof(item, 'HandWeapon') and item:isRanged()
            and GUN_HAND_CYCLE [reloadTypeOf(item)]
            and (key == nil or key == '') and VrApi.status() == 'VR_ACTIVE' then
                -- only the hand that owns the gun; the off hand letting go of a support grip is normal
                local g, gunHand = gunInHand(p)
                if g == item and h == gunHand then
                    if S.supportGun == item then
                        -- keep the gun; counts as the release half of the cycle gesture
                        S.gunGripUpAt = getTimestampMs()
                        S.handoff = { item = item, hand = h, at = S.gunGripUpAt }
                        log('gun-hand release vetoed (%s)', item:getFullType())
                        return false
                    end
                    log('gun-hand release passed: off hand not supporting (%s)', item:getFullType())
                end
            end
            return nativeRelease(p, h, item, key, ...)
        end
        log('hooked PZVREquipment.release')
    end
end

-- Pump/bolt guns (RackAfterShoot) normally queue an automatic rack after every shot.
-- In VR you rack by hand instead, so skip it while PZVR is active.
if ISReloadWeaponAction and ISReloadWeaponAction.OnPlayerAttackFinished then
    local nativeAfterShot = ISReloadWeaponAction.OnPlayerAttackFinished
    Events.OnPlayerAttackFinished.Remove(nativeAfterShot)
    Events.OnPlayerAttackFinished.Add(function (playerObj, weapon)
        if VrApi and VrApi.status() == 'VR_ACTIVE' and playerObj == getPlayer() then
            return
        end
        return nativeAfterShot(playerObj, weapon)
    end)
    log('manual rack after shot in VR')
end

Events.OnTick.Add(function ()
    hookAcquire()
    safe(tick)
end)
log('reload module loaded')
