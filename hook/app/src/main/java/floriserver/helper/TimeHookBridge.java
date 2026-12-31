package floriserver.helper;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.os.Build;
import android.os.Process;
import de.robv.android.xposed.XposedBridge;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import org.json.JSONObject;

/**
 * Loads librotaenotime.so after UnityPlayer loads libil2cpp.so and keeps the native
 * gettimeofday PLT/GOT offset synchronized with the local server virtual clock.
 */
final class TimeHookBridge {
    private static final String TAG = "[FloriServerHelper][Time]";
    private static final String MODULE_PKG = "floriserver.helper";
    private static final String SO_NAME = "librotaenotime.so";
    private static final String LIB_SHORT_NAME = "rotaenotime";
    private static final String CACHE_TAG = "t2";

    private static final int MODE_REALTIME = 0;
    private static final int MODE_OFFSET = 1;

    private static final Object LOCK = new Object();

    private static volatile String moduleApkPath = null;
    private static volatile boolean nativeLoaded = false;
    private static volatile boolean gotHookInstalled = false;
    private static volatile String loadSource = "";
    private static volatile String lastLoadError = "";

    private static volatile int pendingMode = MODE_REALTIME;
    private static volatile long pendingOffsetSec = 0L;

    private TimeHookBridge() {}

    static void setModuleApkPath(String path) {
        if (path != null && !path.isEmpty()) {
            moduleApkPath = path;
        }
    }

    static boolean isHookInstalled() {
        return nativeLoaded && gotHookInstalled;
    }

    static void onUnityLibrariesLoaded(Context context) {
        synchronized (LOCK) {
            boolean wasInstalled = nativeLoaded && gotHookInstalled;
            if (!ensureLoadedLocked(context)) {
                XposedBridge.log(TAG + " Native time lib unavailable: " + lastLoadError);
                return;
            }
            if (!gotHookInstalled) {
                try {
                    gotHookInstalled = nativeInstallIl2CppTimeHook();
                } catch (Throwable t) {
                    XposedBridge.log(TAG + " nativeInstallIl2CppTimeHook failed: " + t);
                }
            }
            pushClockConfigLocked();
            if (!wasInstalled || !gotHookInstalled) {
                XposedBridge.log(
                        TAG
                                + " Unity native ready ("
                                + loadSource
                                + ") | "
                                + safeStatusLocked());
            }
        }
    }

    static void ensureHookReady(Context context) {
        if (isHookInstalled()) {
            synchronized (LOCK) {
                pushClockConfigLocked();
            }
            return;
        }
        onUnityLibrariesLoaded(context);
    }

    static void updateClockFromHealthJson(String jsonBody, long localMidMs) {
        if (jsonBody == null || jsonBody.isEmpty()) {
            return;
        }
        try {
            JSONObject root = new JSONObject(jsonBody);
            JSONObject vc = root.optJSONObject("virtual_clock");
            if (vc == null) {
                return;
            }
            boolean enabled = vc.optBoolean("enabled", false);
            String modeStr = vc.optString("mode", "realtime");
            long serverUtcMs = vc.optLong("server_utc_ms", localMidMs);

            int nextMode = MODE_REALTIME;
            long nextOffsetSec = 0L;

            if (enabled && !"realtime".equalsIgnoreCase(modeStr)) {
                nextMode = MODE_OFFSET;
                nextOffsetSec = Math.round((serverUtcMs - localMidMs) / 1000.0d);
            }

            synchronized (LOCK) {
                boolean changed =
                        nextMode != pendingMode
                                || nextOffsetSec != pendingOffsetSec;
                pendingMode = nextMode;
                pendingOffsetSec = nextOffsetSec;
                String statusAfter = null;
                if (nativeLoaded) {
                    if (!gotHookInstalled) {
                        try {
                            gotHookInstalled = nativeInstallIl2CppTimeHook();
                        } catch (Throwable t) {
                            XposedBridge.log(TAG + " Retry nativeInstallIl2CppTimeHook failed: " + t);
                        }
                    }
                    pushClockConfigLocked();
                    statusAfter = safeStatusLocked();
                }
                if (changed) {
                    XposedBridge.log(
                            TAG
                                    + " Synced server clock: mode="
                                    + modeStr
                                    + " offsetSec="
                                    + nextOffsetSec
                                    + (statusAfter != null ? " | " + statusAfter : " (queued)"));
                }
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed parsing health virtual_clock: " + t);
        }
    }

    private static String safeStatusLocked() {
        if (!nativeLoaded) {
            return "nativeLoaded=0 (" + lastLoadError + ")";
        }
        try {
            return nativeGetStatusSummary();
        } catch (Throwable t) {
            return "statusErr=" + t;
        }
    }

    private static void pushClockConfigLocked() {
        if (!nativeLoaded) {
            return;
        }
        try {
            nativeSetClockConfig(pendingMode, pendingOffsetSec);
        } catch (Throwable t) {
            XposedBridge.log(TAG + " nativeSetClockConfig failed: " + t);
        }
    }

    private static boolean ensureLoadedLocked(Context context) {
        if (nativeLoaded) {
            return true;
        }
        StringBuilder errs = new StringBuilder();

        // Tier 1: direct loadLibrary (works in LSPosed when .so is ZIP_STORED + page-aligned).
        try {
            System.loadLibrary(LIB_SHORT_NAME);
            nativeLoaded = true;
            loadSource = "System.loadLibrary";
            lastLoadError = "";
            return true;
        } catch (Throwable t) {
            appendError(errs, "loadLibrary", t);
        }

        String abi = detectProcessAbi();
        String entryName = "lib/" + abi + "/" + SO_NAME;

        if (context != null) {
            File cacheDir = safeCacheDir(context);
            if (cacheDir != null) {
                // Tier 2: extract cleanly from module APK into host codeCacheDir.
                String apkPath = resolveModuleApkPath(context);
                if (apkPath != null) {
                    File outSo = extractSoFromApk(apkPath, entryName, cacheDir, abi);
                    if (outSo != null) {
                        try {
                            System.load(outSo.getAbsolutePath());
                            nativeLoaded = true;
                            loadSource = "APK:" + outSo.getName();
                            lastLoadError = "";
                            return true;
                        } catch (Throwable t) {
                            appendError(errs, "load(apk)", t);
                        }
                    } else {
                        appendError(errs, "extract(apk)", "entry unavailable: " + entryName);
                    }
                } else {
                    appendError(errs, "apkPath", "null");
                }

                // Tier 3: extract from module ClassLoader resources.
                File fallbackSo = new File(cacheDir, "rotaeno_time_" + CACHE_TAG + "_" + abi + ".so");
                if (extractSoFromClassLoader(entryName, fallbackSo)) {
                    try {
                        System.load(fallbackSo.getAbsolutePath());
                        nativeLoaded = true;
                        loadSource = "res:" + fallbackSo.getName();
                        lastLoadError = "";
                        return true;
                    } catch (Throwable t) {
                        appendError(errs, "load(res)", t);
                    }
                } else {
                    appendError(errs, "extract(res)", "stream null");
                }
            } else {
                appendError(errs, "cacheDir", "null");
            }
        } else {
            appendError(errs, "context", "null");
        }

        lastLoadError = errs.toString();
        return false;
    }

    private static void appendError(StringBuilder sb, String stage, Object detail) {
        if (sb.length() > 0) {
            sb.append(" ; ");
        }
        sb.append(stage).append('=').append(detail);
    }

    private static String detectProcessAbi() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && Process.is64Bit()) {
            return "arm64-v8a";
        }
        return "armeabi-v7a";
    }

    private static File safeCacheDir(Context context) {
        try {
            File dir = context.getCodeCacheDir();
            if (dir != null && (dir.exists() || dir.mkdirs())) {
                return dir;
            }
        } catch (Throwable ignored) {
        }
        try {
            File dir = context.getCacheDir();
            if (dir != null && (dir.exists() || dir.mkdirs())) {
                return dir;
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static String resolveModuleApkPath(Context context) {
        if (moduleApkPath != null && new File(moduleApkPath).isFile()) {
            return moduleApkPath;
        }
        try {
            URL resUrl = TimeHookBridge.class.getClassLoader().getResource("assets/xposed_init");
            if (resUrl != null) {
                String s = resUrl.toString();
                int fileIdx = s.indexOf("file:");
                int bangIdx = s.indexOf("!/");
                if (fileIdx >= 0 && bangIdx > fileIdx + 5) {
                    String candidate = s.substring(fileIdx + 5, bangIdx);
                    if (new File(candidate).isFile()) {
                        moduleApkPath = candidate;
                        return moduleApkPath;
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        if (context != null) {
            try {
                ApplicationInfo ai = context.getPackageManager().getApplicationInfo(MODULE_PKG, 0);
                if (ai != null && ai.publicSourceDir != null && new File(ai.publicSourceDir).isFile()) {
                    moduleApkPath = ai.publicSourceDir;
                    return moduleApkPath;
                }
            } catch (Throwable ignored) {
            }
        }
        return null;
    }

    private static File extractSoFromApk(String apkPath, String entryName, File cacheDir, String abi) {
        try (ZipFile zf = new ZipFile(apkPath)) {
            ZipEntry entry = zf.getEntry(entryName);
            if (entry == null) {
                return null;
            }
            long crc = entry.getCrc();
            String crcTag = crc >= 0L ? Long.toHexString(crc) : Long.toHexString(entry.getSize());
            String targetName = "rotaeno_time_" + CACHE_TAG + "_" + crcTag + "_" + abi + ".so";
            File outFile = new File(cacheDir, targetName);
            File[] stale = cacheDir.listFiles();
            if (stale != null) {
                for (File f : stale) {
                    String n = f.getName();
                    if (n.startsWith("rotaeno_time_") && n.endsWith(".so") && !n.equals(targetName)) {
                        f.delete();
                    }
                }
            }
            if (outFile.isFile() && outFile.length() == entry.getSize()) {
                outFile.setReadable(true, false);
                outFile.setExecutable(true, false);
                outFile.setWritable(false, false);
                return outFile;
            }
            try (InputStream in = zf.getInputStream(entry)) {
                return copyStreamToFile(in, outFile) ? outFile : null;
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " extractSoFromApk error: " + t);
            return null;
        }
    }

    private static boolean extractSoFromClassLoader(String entryName, File outFile) {
        try (InputStream in = TimeHookBridge.class.getClassLoader().getResourceAsStream(entryName)) {
            if (in == null) {
                return false;
            }
            return copyStreamToFile(in, outFile);
        } catch (Throwable t) {
            return false;
        }
    }

    private static boolean copyStreamToFile(InputStream in, File outFile) throws IOException {
        File tmp = new File(outFile.getAbsolutePath() + ".tmp");
        try (FileOutputStream fos = new FileOutputStream(tmp)) {
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) != -1) {
                fos.write(buf, 0, n);
            }
            fos.flush();
        }
        if (outFile.exists()) {
            outFile.delete();
        }
        if (!tmp.renameTo(outFile)) {
            return false;
        }
        outFile.setReadable(true, false);
        outFile.setExecutable(true, false);
        outFile.setWritable(false, false);
        return true;
    }

    private static native boolean nativeInstallIl2CppTimeHook();

    private static native void nativeSetClockConfig(int mode, long offsetSeconds);

    private static native String nativeGetStatusSummary();
}
