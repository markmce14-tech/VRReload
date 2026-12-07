package local.vrreload;

/** ZombieBuddy entry point (javaPkgName=local.vrreload). Client only. */
public final class Main {
    public static void main(String[] args) {
        try {
            if (Class.forName("zombie.network.GameServer").getField("server").getBoolean(null)) {
                return;
            }
        } catch (Throwable ignored) {
            // older/newer builds: assume client
        }
        try {
            HandTracker.register();
            System.out.println("[VRReload] hand tracker registered with PZVR native extensions (ABI "
                    + local.pzvr.NativeExtensions.ABI + ")");
        } catch (Throwable t) {
            System.out.println("[VRReload] failed to register hand tracker: " + t);
        }
    }
}
