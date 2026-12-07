package local.vrreload;

import local.pzvr.Math3;
import local.pzvr.XrBackend;
import me.zed_0xff.zombie_buddy.Exposer;

/**
 * Lua-facing hand pose queries. Hand index: 0 = left, 1 = right.
 * Positions are metres in OpenXR tracking space; the "local" queries express one
 * pose in another pose's frame, so they are independent of world/tracking origin.
 */
@Exposer.LuaClass
public final class VRReloadApi {
    public static final int TRIGGER = XrBackend.TRIGGER;
    public static final int GRIP = XrBackend.GRIP;

    private static XrBackend.Hand hand(XrBackend.Frame f, int h) {
        return h == 0 ? f.left() : f.right();
    }

    private static double axis(Math3.Vec v, int a) {
        return a == 0 ? v.x() : a == 1 ? v.y() : v.z();
    }

    public static boolean ready() {
        XrBackend.Frame f = HandTracker.latest;
        return f != null && f.focused();
    }

    public static double samples() {
        return HandTracker.samples;
    }

    public static boolean tracked(int h) {
        XrBackend.Frame f = HandTracker.latest;
        return f != null && hand(f, h).tracked();
    }

    public static int buttons(int h) {
        XrBackend.Frame f = HandTracker.latest;
        return f == null ? 0 : hand(f, h).buttons();
    }

    public static boolean down(int h, int bit) {
        return (buttons(h) & bit) != 0;
    }

    /** Position (axis 0/1/2) of hand `to`'s grip, in hand `from`'s grip frame. */
    public static double handInHand(int from, int to, int a) {
        XrBackend.Frame f = HandTracker.latest;
        if (f == null) {
            return 0;
        }
        Math3.Pose p = hand(f, from).grip();
        Math3.Pose q = hand(f, to).grip();
        Math3.Vec d = q.position().sub(p.position());
        return axis(p.rotation().inverse().rotate(d), a);
    }

    /** Distance between the two grips, metres. */
    public static double handGap() {
        XrBackend.Frame f = HandTracker.latest;
        if (f == null) {
            return 99;
        }
        return f.right().grip().position().sub(f.left().grip().position()).length();
    }

    /**
     * Hand grip position relative to the head, rotated by head yaw only
     * (x = right, y = up, z = back in OpenXR convention). Use for belt/hip zones.
     */
    public static double handInBody(int h, int a) {
        XrBackend.Frame f = HandTracker.latest;
        if (f == null) {
            return 0;
        }
        Math3.Pose head = f.head();
        Math3.Vec d = hand(f, h).grip().position().sub(head.position());
        double yaw = head.rotation().yaw();
        double c = Math.cos(-yaw), s = Math.sin(-yaw);
        // rotate around Y by -yaw
        Math3.Vec r = new Math3.Vec(c * d.x() + s * d.z(), d.y(), -s * d.x() + c * d.z());
        return axis(r, a);
    }

    public static double headYaw() {
        XrBackend.Frame f = HandTracker.latest;
        return f == null ? 0 : f.head().rotation().yaw();
    }

    public static String debug() {
        XrBackend.Frame f = HandTracker.latest;
        if (f == null) {
            return "no frame (samples=" + HandTracker.samples + ")";
        }
        return String.format("samples=%d focused=%s L[tracked=%s btn=%d %s] R[tracked=%s btn=%d %s] head=%s",
                HandTracker.samples, f.focused(),
                f.left().tracked(), f.left().buttons(), f.left().grip().position(),
                f.right().tracked(), f.right().buttons(), f.right().grip().position(),
                f.head().position());
    }
}
