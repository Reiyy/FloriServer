package de.robv.android.xposed;

/** Compile-only Xposed API 82 stub; provided at runtime by LSPosed. */
public interface IXposedHookZygoteInit {
    void initZygote(StartupParam startupParam) throws Throwable;

    final class StartupParam {
        public String modulePath;
        public boolean startsSystemServer;
    }
}
