package floriserver.helper;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Process;
import android.os.SystemClock;
import android.widget.Button;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.lang.ref.WeakReference;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLException;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Startup and network guard that holds XDG/TapSDK initialization and blocks official game hosts
 * until live health probes confirm FloriServer and client version compatibility.
 */
final class LocalServerGuard {
    private static final String TAG = "[FloriServerHelper][Guard]";

    private static final int STATE_UNCHECKED = 0;
    private static final int STATE_CHECKING = 1;
    private static final int STATE_VERIFIED = 2;
    private static final int STATE_BLOCKED = 3;

    private static final int BLOCK_NONE = 0;
    private static final int BLOCK_NETWORK = 1;
    private static final int BLOCK_VERSION = 2;

    private static final int PROBE_TIMEOUT_MS = 2500;
    private static final long RESUME_SYNC_DEBOUNCE_MS = 1500L;
    private static final int MAX_BODY_BYTES = 8192;
    private static final String LOCAL_SERVER_MARKER = "FloriServer";

    private static final String[] PROBE_URLS = {
        "https://rotaeno.leancloud.indie.xd.com/admin/api/v1/health",
        "https://xdsdk-cn-prod-gateway.xd.cn/admin/api/v1/health"
    };

    private static final String[] OFFICIAL_GAME_HOST_SUFFIXES = {
        "xd.cn",
        "xd.com",
        "tapapis.cn",
        "tapapis.com",
        "lncldapi.com",
        "tapdb.net",
        "tapsvc.com",
        "aliyuncs.com",
        "dreamengine.games",
        "taptap.com",
        "taptap.cn"
    };

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final ExecutorService executor =
            Executors.newCachedThreadPool(
                    new ThreadFactory() {
                        private final AtomicInteger seq = new AtomicInteger(1);

                        @Override
                        public Thread newThread(Runnable r) {
                            Thread t = new Thread(r, "RotaenoGuard-" + seq.getAndIncrement());
                            t.setDaemon(true);
                            return t;
                        }
                    });
    private final Object lock = new Object();
    private final List<PendingInitCall> pendingInits = new ArrayList<>();

    private volatile int state = STATE_UNCHECKED;
    private volatile int lastFailureKind = BLOCK_NONE;
    private volatile String lastFailureReason = "";
    private volatile String cachedClientVersion = "";
    private WeakReference<Activity> activityRef = new WeakReference<>(null);
    private AlertDialog activeDialog;
    private final AtomicBoolean refreshingClock = new AtomicBoolean(false);
    private volatile long lastClockSyncElapsedMs = -RESUME_SYNC_DEBOUNCE_MS;

    void installHooks(ClassLoader cl) {
        hookLauncherActivity(cl);
        hookUnityPlayerLifecycle(cl);
        hookXdgInit(cl);
        hookOkHttpRealCall(cl, "okhttp3.internal.connection.RealCall", "okhttp3.Callback");
        hookOkHttpRealCall(
                cl,
                "com.tapsdk.antiaddiction.skynet.okhttp3.RealCall",
                "com.tapsdk.antiaddiction.skynet.okhttp3.Callback");
    }

    private void hookLauncherActivity(ClassLoader cl) {
        try {
            Class<?> actCls = XposedHelpers.findClassIfExists("com.unity3d.player.UnityPlayerActivity", cl);
            if (actCls == null) {
                XposedBridge.log(TAG + " UnityPlayerActivity not found");
                return;
            }
            XposedHelpers.findAndHookMethod(
                    actCls,
                    "onCreate",
                    Bundle.class,
                    new XC_MethodHook() {
                        @Override
                        protected void beforeHookedMethod(MethodHookParam param) {
                            Activity activity = (Activity) param.thisObject;
                            activityRef = new WeakReference<>(activity);
                            resolveClientVersion(activity);
                            triggerProbe(activity, false);
                        }
                    });
            XposedHelpers.findAndHookMethod(
                    actCls,
                    "onResume",
                    new XC_MethodHook() {
                        @Override
                        protected void afterHookedMethod(MethodHookParam param) {
                            Activity activity = (Activity) param.thisObject;
                            activityRef = new WeakReference<>(activity);
                            resolveClientVersion(activity);
                            if (state == STATE_BLOCKED) {
                                triggerProbe(activity, true);
                            } else if (state == STATE_VERIFIED) {
                                long now = SystemClock.elapsedRealtime();
                                if (now - lastClockSyncElapsedMs >= RESUME_SYNC_DEBOUNCE_MS) {
                                    refreshClockAsync();
                                }
                            }
                        }
                    });
            XposedHelpers.findAndHookMethod(
                    actCls,
                    "onDestroy",
                    new XC_MethodHook() {
                        @Override
                        protected void beforeHookedMethod(MethodHookParam param) {
                            Activity destroyed = (Activity) param.thisObject;
                            Activity current = activityRef.get();
                            if (current == null || current == destroyed) {
                                dismissDialogOnUi();
                                synchronized (lock) {
                                    pendingInits.clear();
                                }
                            }
                        }
                    });
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking UnityPlayerActivity: " + t);
        }
    }

    private void hookUnityPlayerLifecycle(ClassLoader cl) {
        try {
            Class<?> playerCls =
                    XposedHelpers.findClassIfExists("com.unity3d.player.UnityPlayer", cl);
            if (playerCls == null) {
                XposedBridge.log(TAG + " com.unity3d.player.UnityPlayer not found");
                return;
            }
            try {
                XposedHelpers.findAndHookMethod(
                        playerCls,
                        "loadNative",
                        String.class,
                        new XC_MethodHook() {
                            @Override
                            protected void afterHookedMethod(MethodHookParam param) {
                                TimeHookBridge.onUnityLibrariesLoaded(activityRef.get());
                            }
                        });
            } catch (Throwable t) {
                XposedBridge.log(TAG + " Failed hooking UnityPlayer.loadNative: " + t);
            }
            try {
                XposedHelpers.findAndHookMethod(
                        playerCls,
                        "initJni",
                        Context.class,
                        new XC_MethodHook() {
                            @Override
                            protected void beforeHookedMethod(MethodHookParam param) {
                                if (!TimeHookBridge.isHookInstalled()) {
                                    Context ctx = (Context) param.args[0];
                                    if (ctx == null) {
                                        ctx = activityRef.get();
                                    }
                                    TimeHookBridge.onUnityLibrariesLoaded(ctx);
                                }
                            }
                        });
            } catch (Throwable t) {
                XposedBridge.log(TAG + " Failed hooking UnityPlayer.initJni: " + t);
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking UnityPlayer lifecycle: " + t);
        }
    }

    private void refreshClockAsync() {
        if (!refreshingClock.compareAndSet(false, true)) {
            return;
        }
        final String clientVer = resolveClientVersion(activityRef.get());
        executor.execute(
                new Runnable() {
                    @Override
                    public void run() {
                        try {
                            ProbeResult res = probeSingleUrl(PROBE_URLS[0], true, clientVer);
                            if (res.ok) {
                                lastClockSyncElapsedMs = SystemClock.elapsedRealtime();
                            }
                            if (!TimeHookBridge.isHookInstalled()) {
                                TimeHookBridge.ensureHookReady(activityRef.get());
                            }
                        } finally {
                            refreshingClock.set(false);
                        }
                    }
                });
    }

    private void hookXdgInit(ClassLoader cl) {
        try {
            Class<?> bridgeCls = XposedHelpers.findClassIfExists("com.xd.intl.common.bridge.XDGCoreServiceImpl", cl);
            Class<?> cbCls = XposedHelpers.findClassIfExists("com.tds.common.bridge.BridgeCallback", cl);
            if (bridgeCls == null || cbCls == null) {
                XposedBridge.log(TAG + " XDGCoreServiceImpl or BridgeCallback not found");
                return;
            }
            XposedHelpers.findAndHookMethod(
                    bridgeCls,
                    "initSDK",
                    Activity.class,
                    cbCls,
                    new XC_MethodHook() {
                        @Override
                        protected void beforeHookedMethod(MethodHookParam param) {
                            Activity activity = (Activity) param.args[0];
                            if (activity != null) {
                                activityRef = new WeakReference<>(activity);
                                resolveClientVersion(activity);
                            }
                            boolean shouldBlock = false;
                            boolean shouldProbe = false;
                            boolean shouldShowDialog = false;
                            int blockedKind = BLOCK_NONE;
                            String blockedReason = "";
                            synchronized (lock) {
                                if (state != STATE_VERIFIED) {
                                    shouldBlock = true;
                                    pendingInits.add(
                                            new PendingInitCall(param.thisObject, activity, param.args[1]));
                                    if (state == STATE_UNCHECKED) {
                                        shouldProbe = true;
                                    } else if (state == STATE_BLOCKED) {
                                        shouldShowDialog = true;
                                        blockedKind = lastFailureKind;
                                        blockedReason = lastFailureReason;
                                    }
                                }
                            }
                            if (!shouldBlock) {
                                return;
                            }
                            XposedBridge.log(TAG + " Deferred XDGCoreServiceImpl.initSDK until local server verified");
                            param.setResult(null);
                            if (shouldProbe) {
                                triggerProbe(activity, false);
                            } else if (shouldShowDialog) {
                                showBlockedDialog(activity, blockedKind, blockedReason);
                            }
                        }
                    });
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking XDGCoreServiceImpl.initSDK: " + t);
        }
    }

    private void hookOkHttpRealCall(final ClassLoader cl, final String callClassName, final String cbClassName) {
        try {
            Class<?> callCls = XposedHelpers.findClassIfExists(callClassName, cl);
            Class<?> cbCls = XposedHelpers.findClassIfExists(cbClassName, cl);
            if (callCls == null) {
                return;
            }
            XposedHelpers.findAndHookMethod(
                    callCls,
                    "execute",
                    new XC_MethodHook() {
                        @Override
                        protected void beforeHookedMethod(MethodHookParam param) {
                            if (state == STATE_VERIFIED) {
                                return;
                            }
                            String host = extractRequestHost(param.thisObject);
                            if (isOfficialGameHost(host)) {
                                XposedBridge.log(TAG + " Blocked sync OkHttp call to " + host);
                                param.setThrowable(
                                        new IOException("Blocked by FloriServer Helper guard (local server unverified): " + host));
                            }
                        }
                    });
            if (cbCls != null) {
                XposedHelpers.findAndHookMethod(
                        callCls,
                        "enqueue",
                        cbCls,
                        new XC_MethodHook() {
                            @Override
                            protected void beforeHookedMethod(MethodHookParam param) {
                                if (state == STATE_VERIFIED) {
                                    return;
                                }
                                final String host = extractRequestHost(param.thisObject);
                                if (isOfficialGameHost(host)) {
                                    XposedBridge.log(TAG + " Blocked async OkHttp call to " + host);
                                    final Object callObj = param.thisObject;
                                    final Object cbObj = param.args[0];
                                    param.setResult(null);
                                    if (cbObj != null) {
                                        executor.execute(
                                                new Runnable() {
                                                    @Override
                                                    public void run() {
                                                        try {
                                                            XposedHelpers.callMethod(
                                                                    cbObj,
                                                                    "onFailure",
                                                                    callObj,
                                                                    new IOException(
                                                                            "Blocked by FloriServer Helper guard: " + host));
                                                        } catch (Throwable ignored) {
                                                        }
                                                    }
                                                });
                                    }
                                }
                            }
                        });
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking " + callClassName + ": " + t);
        }
    }

    private void triggerProbe(final Activity activity, final boolean forceFromBlocked) {
        final String clientVer = resolveClientVersion(activity != null ? activity : activityRef.get());
        synchronized (lock) {
            if (state == STATE_VERIFIED || state == STATE_CHECKING) {
                return;
            }
            if (!forceFromBlocked && state == STATE_BLOCKED) {
                return;
            }
            state = STATE_CHECKING;
        }
        executor.execute(
                new Runnable() {
                    @Override
                    public void run() {
                        ProbeResult result = runAllProbes(clientVer);
                        if (result.ok) {
                            onProbeVerified();
                        } else {
                            onProbeBlocked(activity, result.blockKind, result.reason);
                        }
                    }
                });
    }

    private void onProbeVerified() {
        final List<PendingInitCall> toReplay;
        synchronized (lock) {
            state = STATE_VERIFIED;
            lastFailureKind = BLOCK_NONE;
            lastFailureReason = "";
            lastClockSyncElapsedMs = SystemClock.elapsedRealtime();
            toReplay = new ArrayList<>(pendingInits);
            pendingInits.clear();
        }
        TimeHookBridge.ensureHookReady(activityRef.get());
        XposedBridge.log(
                TAG
                        + " Local server & version verified ("
                        + (cachedClientVersion.isEmpty() ? "unknown" : cachedClientVersion)
                        + "); releasing "
                        + toReplay.size()
                        + " deferred init(s)");
        mainHandler.post(
                new Runnable() {
                    @Override
                    public void run() {
                        dismissDialogNow();
                        for (PendingInitCall pending : toReplay) {
                            if (pending.activity == null
                                    || pending.activity.isFinishing()
                                    || pending.activity.isDestroyed()) {
                                continue;
                            }
                            try {
                                XposedHelpers.callMethod(
                                        pending.service, "initSDK", pending.activity, pending.callback);
                            } catch (Throwable t) {
                                XposedBridge.log(TAG + " Replay initSDK failed: " + t);
                            }
                        }
                    }
                });
    }

    private void onProbeBlocked(final Activity fallbackActivity, final int blockKind, final String reason) {
        synchronized (lock) {
            state = STATE_BLOCKED;
            lastFailureKind = blockKind;
            lastFailureReason = reason;
        }
        XposedBridge.log(TAG + " Blocked startup (kind=" + blockKind + "): " + reason);
        Activity target = activityRef.get();
        if (target == null) {
            target = fallbackActivity;
        }
        showBlockedDialog(target, blockKind, reason);
    }

    private void showBlockedDialog(final Activity rawActivity, final int blockKind, final String reason) {
        mainHandler.post(
                new Runnable() {
                    @Override
                    public void run() {
                        final Activity activity =
                                activityRef.get() != null ? activityRef.get() : rawActivity;
                        if (activity == null || activity.isFinishing() || activity.isDestroyed()) {
                            return;
                        }
                        final String title = buildDialogTitle(blockKind);
                        final String msg = buildDialogMessage(blockKind);
                        if (activeDialog != null && activeDialog.isShowing()) {
                            activeDialog.setTitle(title);
                            activeDialog.setMessage(msg);
                            Button retryBtn = activeDialog.getButton(DialogInterface.BUTTON_POSITIVE);
                            if (retryBtn != null) {
                                retryBtn.setEnabled(true);
                                retryBtn.setText("重新检测");
                            }
                            return;
                        }

                        AlertDialog.Builder builder;
                        try {
                            builder =
                                    new AlertDialog.Builder(
                                            activity, android.R.style.Theme_DeviceDefault_Dialog_Alert);
                        } catch (Throwable ignored) {
                            builder = new AlertDialog.Builder(activity);
                        }
                        builder.setTitle(title);
                        builder.setMessage(msg);
                        builder.setCancelable(false);
                        builder.setPositiveButton("重新检测", null);
                        builder.setNegativeButton(
                                "退出游戏",
                                new DialogInterface.OnClickListener() {
                                    @Override
                                    public void onClick(DialogInterface dialog, int which) {
                                        dismissDialogNow();
                                        activity.finishAffinity();
                                        Process.killProcess(Process.myPid());
                                    }
                                });

                        final AlertDialog dialog = builder.create();
                        dialog.setCanceledOnTouchOutside(false);
                        dialog.show();
                        activeDialog = dialog;

                        final Button retryBtn = dialog.getButton(DialogInterface.BUTTON_POSITIVE);
                        if (retryBtn != null) {
                            retryBtn.setOnClickListener(
                                    new android.view.View.OnClickListener() {
                                        @Override
                                        public void onClick(android.view.View v) {
                                            retryBtn.setEnabled(false);
                                            retryBtn.setText("检测中...");
                                            dialog.setMessage("正在重新检测...");
                                            triggerProbe(activity, true);
                                        }
                                    });
                        }
                    }
                });
    }

    private void dismissDialogOnUi() {
        mainHandler.post(
                new Runnable() {
                    @Override
                    public void run() {
                        dismissDialogNow();
                    }
                });
    }

    private void dismissDialogNow() {
        if (activeDialog != null) {
            try {
                if (activeDialog.isShowing()) {
                    activeDialog.dismiss();
                }
            } catch (Throwable ignored) {
            }
            activeDialog = null;
        }
    }

    private static String buildDialogTitle(int blockKind) {
        if (blockKind == BLOCK_VERSION) {
            return "FloriServer不兼容当前客户端版本！";
        }
        return "无法连接FloriServer！";
    }

    private static String buildDialogMessage(int blockKind) {
        if (blockKind == BLOCK_VERSION) {
            return "已停止后续启动流程。\n请更新FloriServer或等待适配。";
        }
        return "已停止后续启动流程。\n请检查FloriServer是否正确启动，代理请求重写是否正确设置。";
    }

    private String resolveClientVersion(Context context) {
        String cached = cachedClientVersion;
        if (cached != null && !cached.isEmpty()) {
            return cached;
        }
        if (context == null) {
            return "";
        }
        try {
            PackageManager pm = context.getPackageManager();
            if (pm != null) {
                PackageInfo info = pm.getPackageInfo(context.getPackageName(), 0);
                if (info != null && info.versionName != null) {
                    String ver = info.versionName.trim();
                    if (!ver.isEmpty()) {
                        cachedClientVersion = ver;
                        return ver;
                    }
                }
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed reading PackageInfo.versionName: " + t);
        }
        return "";
    }

    private ProbeResult runAllProbes(final String clientVer) {
        final int count = PROBE_URLS.length;
        if (count == 0) {
            return ProbeResult.verified();
        }
        if (count == 1) {
            return probeSingleUrl(PROBE_URLS[0], true, clientVer);
        }

        final ProbeResult[] results = new ProbeResult[count];
        final CountDownLatch latch = new CountDownLatch(count - 1);
        for (int i = 1; i < count; i++) {
            final int idx = i;
            executor.execute(
                    new Runnable() {
                        @Override
                        public void run() {
                            try {
                                results[idx] = probeSingleUrl(PROBE_URLS[idx], false, clientVer);
                            } catch (Throwable t) {
                                results[idx] =
                                        ProbeResult.networkBlocked(
                                                extractHostFromUrl(PROBE_URLS[idx])
                                                        + " 探测异常: "
                                                        + t.getClass().getSimpleName());
                            } finally {
                                latch.countDown();
                            }
                        }
                    });
        }
        results[0] = probeSingleUrl(PROBE_URLS[0], true, clientVer);
        try {
            latch.await(PROBE_TIMEOUT_MS + 1000L, TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return ProbeResult.networkBlocked("探测被中断");
        }
        for (int i = 0; i < count; i++) {
            ProbeResult r = results[i];
            if (r == null) {
                return ProbeResult.networkBlocked(extractHostFromUrl(PROBE_URLS[i]) + " 探测超时");
            }
            if (!r.ok) {
                return r;
            }
        }
        return ProbeResult.verified();
    }

    private static ProbeResult probeSingleUrl(String urlStr, boolean syncClock, String clientVer) {
        HttpsURLConnection conn = null;
        boolean ok = false;
        String host = extractHostFromUrl(urlStr);
        try {
            URL url = new URL(urlStr);
            conn = (HttpsURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(PROBE_TIMEOUT_MS);
            conn.setReadTimeout(PROBE_TIMEOUT_MS);
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            conn.setRequestProperty("Accept", "application/json");

            long reqStartMs = System.currentTimeMillis();
            int code = conn.getResponseCode();
            InputStream stream =
                    (code >= 200 && code < 400) ? conn.getInputStream() : conn.getErrorStream();
            String body = readLimitedString(stream);
            long reqEndMs = System.currentTimeMillis();
            long midMs = reqStartMs + ((reqEndMs - reqStartMs) / 2L);
            if (code == HttpURLConnection.HTTP_OK) {
                ProbeResult verified = evaluateHealthResponse(body, clientVer, host);
                if (!verified.ok) {
                    return verified;
                }
                if (syncClock) {
                    TimeHookBridge.updateClockFromHealthJson(body, midMs);
                }
                ok = true;
                return verified;
            }
            return ProbeResult.networkBlocked(
                    host + " 疑似直连官服或未转发到本地服务端 (HTTP " + code + ")");
        } catch (SSLException e) {
            return ProbeResult.networkBlocked(
                    host + " HTTPS 证书校验失败（请检查 ProxyPin 及系统 CA 证书）");
        } catch (Throwable t) {
            String msg = t.getMessage();
            return ProbeResult.networkBlocked(
                    "无法连接 "
                            + host
                            + "（请确认 ProxyPin 与本地服务端已启动）: "
                            + t.getClass().getSimpleName()
                            + (msg != null && !msg.isEmpty() ? " - " + msg : ""));
        } finally {
            if (conn != null && !ok) {
                conn.disconnect();
            }
        }
    }

    static ProbeResult evaluateHealthResponse(String body, String clientVer, String host) {
        if (body == null || body.isEmpty()) {
            return ProbeResult.networkBlocked(host + " 返回空响应，疑似未转发到本地服务端");
        }
        final JSONObject obj;
        try {
            obj = new JSONObject(body);
        } catch (Throwable ignored) {
            return ProbeResult.networkBlocked(host + " 响应不是有效 JSON，疑似未转发到本地服务端");
        }
        if (!LOCAL_SERVER_MARKER.equals(obj.optString("app", ""))) {
            return ProbeResult.networkBlocked(host + " 疑似直连官服或非 FloriServer 响应");
        }

        String versionIssue = checkServerVersionCompatibility(obj, clientVer);
        if (versionIssue != null) {
            return ProbeResult.versionBlocked(versionIssue);
        }
        return ProbeResult.verified();
    }

    static String checkServerVersionCompatibility(JSONObject healthJson, String clientVer) {
        String targetVer = healthJson.optString("game_version", "").trim();
        String minVer = healthJson.optString("supported_client_min_version", "").trim();
        JSONArray compatArr = healthJson.optJSONArray("compatible_client_versions");
        List<String> compatList = new ArrayList<>();
        if (compatArr != null) {
            for (int i = 0; i < compatArr.length(); i++) {
                String item = compatArr.optString(i, "").trim();
                if (!item.isEmpty()) {
                    compatList.add(item);
                }
            }
        }

        // Backward compatibility with older FloriServer builds that do not advertise version rules.
        if (targetVer.isEmpty() && minVer.isEmpty() && compatList.isEmpty()) {
            return null;
        }

        String safeClientVer = clientVer == null ? "" : clientVer.trim();
        int[] clientParts = parseVersionParts(safeClientVer);
        if (clientParts == null) {
            return buildVersionIssueMessage(
                    "无法识别当前客户端版本号（请检查 APK versionName）",
                    safeClientVer,
                    targetVer,
                    minVer,
                    compatList);
        }

        if (!targetVer.isEmpty()) {
            int[] targetParts = parseVersionParts(targetVer);
            if (targetParts != null && compareVersionParts(clientParts, targetParts) > 0) {
                return buildVersionIssueMessage(
                        "当前游戏版本 (" + safeClientVer + ") 高于服务端目标版本 (" + targetVer + ")",
                        safeClientVer,
                        targetVer,
                        minVer,
                        compatList);
            }
        }

        if (!minVer.isEmpty()) {
            int[] minParts = parseVersionParts(minVer);
            if (minParts != null && compareVersionParts(clientParts, minParts) < 0) {
                return buildVersionIssueMessage(
                        "当前游戏版本 (" + safeClientVer + ") 低于服务端最低兼容版本 (" + minVer + ")",
                        safeClientVer,
                        targetVer,
                        minVer,
                        compatList);
            }
        }

        if (!compatList.isEmpty()) {
            boolean matched = false;
            for (String allowed : compatList) {
                int[] allowedParts = parseVersionParts(allowed);
                if (allowedParts != null && compareVersionParts(clientParts, allowedParts) == 0) {
                    matched = true;
                    break;
                }
            }
            if (!matched) {
                return buildVersionIssueMessage(
                        "当前游戏版本 (" + safeClientVer + ") 不在服务端兼容版本列表中",
                        safeClientVer,
                        targetVer,
                        minVer,
                        compatList);
            }
        }

        return null;
    }

    private static String buildVersionIssueMessage(
            String reason,
            String clientVer,
            String targetVer,
            String minVer,
            List<String> compatList) {
        StringBuilder sb = new StringBuilder();
        sb.append("不兼容原因：").append(reason);
        sb.append("\n当前游戏版本：").append(clientVer.isEmpty() ? "未知" : clientVer);
        if (!targetVer.isEmpty()) {
            sb.append("\n服务端目标版本：").append(targetVer);
        }
        if (!minVer.isEmpty()) {
            sb.append("\n最低兼容版本：").append(minVer);
        }
        if (!compatList.isEmpty()) {
            sb.append("\n兼容版本列表：");
            for (int i = 0; i < compatList.size(); i++) {
                if (i > 0) {
                    sb.append(", ");
                }
                sb.append(compatList.get(i));
            }
        }
        return sb.toString();
    }

    static int[] parseVersionParts(String raw) {
        if (raw == null) {
            return null;
        }
        String text = raw.trim();
        if (text.isEmpty()) {
            return null;
        }
        if (text.charAt(0) == 'v' || text.charAt(0) == 'V') {
            text = text.substring(1);
        }
        int dashIdx = text.indexOf('-');
        int plusIdx = text.indexOf('+');
        int cutIdx = -1;
        if (dashIdx >= 0 && plusIdx >= 0) {
            cutIdx = Math.min(dashIdx, plusIdx);
        } else if (dashIdx >= 0) {
            cutIdx = dashIdx;
        } else if (plusIdx >= 0) {
            cutIdx = plusIdx;
        }
        if (cutIdx >= 0) {
            text = text.substring(0, cutIdx);
        }
        if (text.isEmpty()) {
            return null;
        }
        String[] segments = text.split("\\.", -1);
        int[] parts = new int[segments.length];
        for (int i = 0; i < segments.length; i++) {
            String seg = segments[i];
            if (seg.isEmpty()) {
                return null;
            }
            for (int j = 0; j < seg.length(); j++) {
                char ch = seg.charAt(j);
                if (ch < '0' || ch > '9') {
                    return null;
                }
            }
            try {
                parts[i] = Integer.parseInt(seg);
            } catch (NumberFormatException e) {
                return null;
            }
        }
        return parts;
    }

    static int compareVersionParts(int[] left, int[] right) {
        int maxLen = Math.max(left.length, right.length);
        for (int i = 0; i < maxLen; i++) {
            int l = i < left.length ? left[i] : 0;
            int r = i < right.length ? right[i] : 0;
            if (l < r) {
                return -1;
            }
            if (l > r) {
                return 1;
            }
        }
        return 0;
    }

    private static String readLimitedString(InputStream in) throws IOException {
        if (in == null) {
            return "";
        }
        try (InputStream stream = in;
                ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[1024];
            int total = 0;
            int n;
            while (total < MAX_BODY_BYTES
                    && (n = stream.read(buf, 0, Math.min(buf.length, MAX_BODY_BYTES - total)))
                            != -1) {
                out.write(buf, 0, n);
                total += n;
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    private static String extractRequestHost(Object realCall) {
        try {
            Object request = XposedHelpers.callMethod(realCall, "request");
            if (request == null) {
                return null;
            }
            Object httpUrl = XposedHelpers.callMethod(request, "url");
            if (httpUrl == null) {
                return null;
            }
            return (String) XposedHelpers.callMethod(httpUrl, "host");
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static String extractHostFromUrl(String urlStr) {
        try {
            return new URL(urlStr).getHost();
        } catch (Throwable ignored) {
            return urlStr;
        }
    }

    private static boolean isOfficialGameHost(String host) {
        if (host == null || host.isEmpty()) {
            return false;
        }
        String lower = host.toLowerCase(Locale.US);
        for (String suffix : OFFICIAL_GAME_HOST_SUFFIXES) {
            if (lower.equals(suffix) || lower.endsWith("." + suffix)) {
                return true;
            }
        }
        return false;
    }

    static final class ProbeResult {
        final boolean ok;
        final int blockKind;
        final String reason;

        private ProbeResult(boolean ok, int blockKind, String reason) {
            this.ok = ok;
            this.blockKind = blockKind;
            this.reason = reason;
        }

        static ProbeResult verified() {
            return new ProbeResult(true, BLOCK_NONE, "");
        }

        static ProbeResult networkBlocked(String reason) {
            return new ProbeResult(false, BLOCK_NETWORK, reason);
        }

        static ProbeResult versionBlocked(String reason) {
            return new ProbeResult(false, BLOCK_VERSION, reason);
        }
    }

    private static final class PendingInitCall {
        final Object service;
        final Activity activity;
        final Object callback;

        PendingInitCall(Object service, Activity activity, Object callback) {
            this.service = service;
            this.activity = activity;
            this.callback = callback;
        }
    }
}
