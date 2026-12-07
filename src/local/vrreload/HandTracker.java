package local.vrreload;

import local.pzvr.NativeExtensions;
import local.pzvr.XrBackend;

/** Receives every OpenXR input sample from PZVR and keeps the latest one. */
public final class HandTracker implements NativeExtensions.Extension {
    static final int EXPECTED_ABI = 1;
    private static boolean registered;
    static volatile XrBackend.Frame latest;
    static volatile long samples;

    static synchronized void register() {
        if (registered) {
            return;
        }
        if (NativeExtensions.ABI != EXPECTED_ABI) {
            System.out.println("[VRReload] PZVR extension ABI " + NativeExtensions.ABI
                    + " != expected " + EXPECTED_ABI + "; not registering");
            return;
        }
        NativeExtensions.register(EXPECTED_ABI, new HandTracker());
        registered = true;
    }

    @Override
    public String id() {
        return "vrreload.hands";
    }

    @Override
    public void inputSample(XrBackend.Frame frame) {
        latest = frame;
        samples++;
    }

    @Override
    public void reset() {
        latest = null;
    }

    @Override
    public void closing(Object session) {
        latest = null;
    }
}
