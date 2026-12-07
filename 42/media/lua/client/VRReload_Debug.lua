--- VRReload step 1: verify hand poses reach Lua, and capture gun socket offsets.
--- Hold a gun, put your off hand where the magwell / slide / loading port is, and hold
--- it still for ~1.5 s. A CAPTURE line is written to console.txt.

local TAG = '[VRReload] '
local function log(fmt, ...)
    print(TAG .. string.format(fmt, ...))
end

if not VRReloadApi then
    log('VRReloadApi missing: Java side not loaded (check ZombieBuddy approval)')
    return
end

local S = {
    announced = false,
    nextDebug = 0,
    anchor = nil, -- {x,y,z} of off hand when it went still
    stillSince = 0,
    armed = true, -- needs a big move before the next capture
}

local CAPTURE_ENABLED = false -- set true to log socket offsets again
local POSE_LOG = false -- set true to log hand poses every 10 s
local CAPTURE_RANGE = 0.40 -- m from gun hand
local STILL_TOLERANCE = 0.008 -- m
local STILL_TIME = 1500 -- ms
local REARM_MOVE = 0.05 -- m

local function gunInHand(p)
    local w = VrApi.physicalFirearm and VrApi.physicalFirearm()
    local prim, sec = p:getPrimaryHandItem(), p:getSecondaryHandItem()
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
    -- Which physical hand holds it. Assumes PZVR hand index 0=left 1=right (verify in log).
    local dom = VrApi.dominantHandIndex()
    local hand = (w == prim) and dom or (1 - dom)
    return w, hand
end

local function tick()
    if not VrApi or VrApi.status() ~= 'VR_ACTIVE' then
        return
    end
    local p = getPlayer()
    if not p then
        return
    end
    local now = getTimestampMs()

    if not S.announced then
        S.announced = true
        log('VR active. dominantHandIndex=%s ready=%s', tostring(VrApi.dominantHandIndex()), tostring(VRReloadApi.ready()))
    end
    if POSE_LOG and now >= S.nextDebug then
        S.nextDebug = now + 10000
        log('pose %s', VRReloadApi.debug())
        log('body L=(%.2f %.2f %.2f) R=(%.2f %.2f %.2f)',
            VRReloadApi.handInBody(0, 0), VRReloadApi.handInBody(0, 1), VRReloadApi.handInBody(0, 2),
            VRReloadApi.handInBody(1, 0), VRReloadApi.handInBody(1, 1), VRReloadApi.handInBody(1, 2))
    end

    if not VRReloadApi.ready() then
        return
    end
    local gun, gunHand = gunInHand(p)
    if not gun or not CAPTURE_ENABLED then
        S.anchor = nil
        return
    end
    local off = 1 - gunHand
    local x = VRReloadApi.handInHand(gunHand, off, 0)
    local y = VRReloadApi.handInHand(gunHand, off, 1)
    local z = VRReloadApi.handInHand(gunHand, off, 2)
    local dist = math.sqrt(x * x + y * y + z * z)

    if dist > CAPTURE_RANGE then
        S.anchor = nil
        S.armed = true
        return
    end
    local a = S.anchor
    if a then
        local dx, dy, dz = x - a [1], y - a [2], z - a [3]
        local moved = math.sqrt(dx * dx + dy * dy + dz * dz)
        if moved > REARM_MOVE then
            S.armed = true
        end
        if moved <= STILL_TOLERANCE then
            if S.armed and now - S.stillSince >= STILL_TIME then
                S.armed = false
                log('CAPTURE gun=%s gunHand=%d offset=%.3f,%.3f,%.3f dist=%.3f reloadType=%s mag=%s',
                    gun:getFullType(), gunHand, x, y, z, dist,
                    tostring(gun:getWeaponReloadType()), tostring(gun:getMagazineType()))
                p:setHaloNote('VRReload: captured', 80, 220, 80, 200)
            end
            return
        end
    end
    S.anchor = { x, y, z }
    S.stillSince = now
end

Events.OnTick.Add(tick)
log('client loaded')
