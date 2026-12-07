--- Attachment locations for the VR belt pouch (the item shown on your hip while a gun is out).
local group = AttachedLocations.getGroup('Human')
group:getOrCreateLocation('VRReload Pouch L'):setAttachmentName('belt_left')
group:getOrCreateLocation('VRReload Pouch R'):setAttachmentName('belt_right')
