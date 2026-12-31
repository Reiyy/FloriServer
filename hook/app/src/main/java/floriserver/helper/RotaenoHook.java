package floriserver.helper;

import android.app.Activity;
import android.app.Fragment;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.IXposedHookZygoteInit;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XC_MethodReplacement;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;
import java.lang.ref.WeakReference;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * LSPosed hook for Rotaeno CN ({@code com.xd.rotaeno.tapcnlocal}, and {@code com.xd.rotaeno.tapcn}
 * only during local-server testing): skips TapTap auth/license flows, routes login to FloriServer,
 * and stubs XDGPayment product queries.
 */
public final class RotaenoHook implements IXposedHookZygoteInit, IXposedHookLoadPackage {
    private static final String TAG = "[FloriServerHelper]";
    private static final Set<String> TARGET_PACKAGES =
            Collections.unmodifiableSet(
                    new HashSet<>(
                            Arrays.asList(
                                    "com.xd.rotaeno.tapcnlocal",
                                    "com.xd.rotaeno.tapcn")));
    private static final int LOGIN_ENTRY_TYPE_TAP_TAP = 5;

    private static final String DEFAULT_KID =
            "local-tap-kid-7lv1_HSYpV18jg9HCyAc_mB5I_1tVVgme1mf3uij5njRNp3y";
    private static final String DEFAULT_MAC_KEY = "local-tap-mac-nqvoAIoD_tovwnGuK_Amsnai9Z_8hvED";
    private static final String DEFAULT_TOKEN_TYPE = "mac";
    private static final String DEFAULT_MAC_ALGORITHM = "hmac-sha-1";
    private static final String DEFAULT_SCOPE_SPACE = "public_profile compliance";
    private static final String DEFAULT_SCOPE_CSV = "public_profile,compliance";

    private static final String DEFAULT_PROFILE_AVATAR = "";
    private static final String DEFAULT_PROFILE_NAME = "RotaenoPlayer";
    private static final String DEFAULT_PROFILE_OPENID = "local-open-id";
    private static final String DEFAULT_PROFILE_UNIONID = "local-union-id";

    @Override
    public void initZygote(StartupParam startupParam) {
        if (startupParam != null && startupParam.modulePath != null) {
            TimeHookBridge.setModuleApkPath(startupParam.modulePath);
        }
    }

    @Override
    public void handleLoadPackage(XC_LoadPackage.LoadPackageParam lpparam) {
        if (lpparam == null || !TARGET_PACKAGES.contains(lpparam.packageName)) {
            return;
        }
        if (lpparam.processName != null && !TARGET_PACKAGES.contains(lpparam.processName)) {
            return;
        }
        ClassLoader cl = lpparam.classLoader;
        XposedBridge.log(TAG + " Loaded in process: " + lpparam.processName);

        LocalServerGuard guard = new LocalServerGuard();
        guard.installHooks(cl);

        int installedHooks = 0;
        if (hookAuthTaskAuthorize(cl, "com.xd.intl.account.v2.domain.auth.TapTapPreApproveImpl")) {
            installedHooks++;
        }
        if (hookAuthTaskAuthorize(cl, "com.xd.intl.account.v2.domain.auth.TapTapAuthImpl")) {
            installedHooks++;
        }
        if (hookTapLoginHelper(cl)) {
            installedHooks++;
        }
        if (hookTapTapLicense(cl)) {
            installedHooks++;
        }
        if (hookXdgPaymentQuery(cl)) {
            installedHooks++;
        }
        XposedBridge.log(TAG + " Installed " + installedHooks + "/5 login/payment hook groups.");
    }

    private boolean hookAuthTaskAuthorize(final ClassLoader cl, final String className) {
        try {
            Class<?> authCls = XposedHelpers.findClassIfExists(className, cl);
            if (authCls == null) {
                XposedBridge.log(TAG + " Class not found: " + className);
                return false;
            }
            XposedHelpers.findAndHookMethod(
                    authCls,
                    "authorize",
                    Fragment.class,
                    new XC_MethodHook() {
                        @Override
                        protected void beforeHookedMethod(MethodHookParam param) {
                            try {
                                Fragment fragment = (Fragment) param.args[0];
                                Activity activity = fragment != null ? fragment.getActivity() : null;
                                Object single = buildTapAuthSingle(activity, cl);
                                if (single != null) {
                                    XposedBridge.log(TAG + " Bypassed " + className + ".authorize()");
                                    param.setResult(single);
                                }
                            } catch (Throwable t) {
                                XposedBridge.log(TAG + " Failed inside " + className + ".authorize: " + t);
                            }
                        }
                    });
            return true;
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking " + className + ".authorize: " + t);
            return false;
        }
    }

    private boolean hookTapLoginHelper(final ClassLoader cl) {
        try {
            final Class<?> helperCls = XposedHelpers.findClassIfExists("com.taptap.sdk.TapLoginHelper", cl);
            if (helperCls == null) {
                XposedBridge.log(TAG + " Class not found: com.taptap.sdk.TapLoginHelper");
                return false;
            }
            XposedHelpers.findAndHookMethod(
                    helperCls,
                    "startTapLoginByTag",
                    Activity.class,
                    String.class,
                    boolean.class,
                    String[].class,
                    new XC_MethodHook() {
                        @Override
                        protected void beforeHookedMethod(MethodHookParam param) {
                            try {
                                Activity activity = (Activity) param.args[0];
                                final TapSession session = ensureLocalTapSession(activity, cl);
                                if (session == null || session.accessToken == null) {
                                    return;
                                }
                                new Handler(Looper.getMainLooper())
                                        .post(
                                                new Runnable() {
                                                    @Override
                                                    public void run() {
                                                        invokeTapLoginCallbacks(helperCls, session.accessToken);
                                                    }
                                                });
                                XposedBridge.log(TAG + " Intercepted TapLoginHelper.startTapLoginByTag");
                                param.setResult(null);
                            } catch (Throwable t) {
                                XposedBridge.log(TAG + " Failed inside startTapLoginByTag: " + t);
                            }
                        }
                    });
            return true;
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking TapLoginHelper: " + t);
            return false;
        }
    }

    private boolean hookTapTapLicense(final ClassLoader cl) {
        boolean hooked = false;
        try {
            final Class<?> licenseCls =
                    XposedHelpers.findClassIfExists("com.taptap.pay.sdk.library.TapTapLicense", cl);
            if (licenseCls != null) {
                XposedHelpers.findAndHookMethod(
                        licenseCls,
                        "check",
                        Activity.class,
                        Fragment.class,
                        boolean.class,
                        new XC_MethodHook() {
                            @Override
                            protected void beforeHookedMethod(MethodHookParam param) {
                                try {
                                    Activity activity = (Activity) param.args[0];
                                    Fragment fragment = (Fragment) param.args[1];
                                    Activity effectiveActivity =
                                            activity != null
                                                    ? activity
                                                    : (fragment != null ? fragment.getActivity() : null);

                                    XposedHelpers.setObjectField(
                                            param.thisObject,
                                            "fragmentWeakReference",
                                            new WeakReference<>(fragment));
                                    XposedHelpers.setObjectField(
                                            param.thisObject,
                                            "activityWeakReference",
                                            new WeakReference<>(effectiveActivity));

                                    invokeLicenseSuccess(licenseCls, param.thisObject);
                                    XposedBridge.log(TAG + " Bypassed TapTapLicense.check()");
                                    param.setResult(null);
                                } catch (Throwable t) {
                                    XposedBridge.log(TAG + " Failed inside TapTapLicense.check: " + t);
                                }
                            }
                        });
                hooked = true;
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking TapTapLicense.check: " + t);
        }

        try {
            Class<?> settingsCls =
                    XposedHelpers.findClassIfExists("com.taptap.pay.sdk.library.Settings", cl);
            if (settingsCls != null) {
                XposedHelpers.findAndHookMethod(
                        settingsCls, "getLicensed", Context.class, XC_MethodReplacement.returnConstant(true));
                hooked = true;
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking Settings.getLicensed: " + t);
        }

        hookNoOp(cl, "com.taptap.pay.sdk.library.CNIabService", "openTapTap");
        hookNoOp(cl, "com.taptap.pay.sdk.library.GlobalIabService", "openTapTap");
        return hooked;
    }

    private void hookNoOp(ClassLoader cl, String className, String methodName) {
        try {
            Class<?> cls = XposedHelpers.findClassIfExists(className, cl);
            if (cls != null) {
                XposedHelpers.findAndHookMethod(cls, methodName, XC_MethodReplacement.DO_NOTHING);
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking " + className + "." + methodName + ": " + t);
        }
    }

    /** Cloned packages bypass the TapTap build check and fail Play Billing in queryWithProductIds(); return empty products so the Gem Store opens. */
    private boolean hookXdgPaymentQuery(final ClassLoader cl) {
        try {
            Class<?> payServiceCls =
                    XposedHelpers.findClassIfExists(
                            "com.xd.intl.payment.unityBridge.XDGPaymentServiceImpl", cl);
            Class<?> cbCls = XposedHelpers.findClassIfExists("com.tds.common.bridge.BridgeCallback", cl);
            if (payServiceCls == null || cbCls == null) {
                XposedBridge.log(TAG + " XDGPaymentServiceImpl or BridgeCallback not found");
                return false;
            }
            XposedHelpers.findAndHookMethod(
                    payServiceCls,
                    "queryWithProductIds",
                    String[].class,
                    cbCls,
                    new XC_MethodHook() {
                        @Override
                        protected void beforeHookedMethod(MethodHookParam param) {
                            Object cb = param.args[1];
                            if (cb != null) {
                                try {
                                    XposedHelpers.callMethod(cb, "onResult", "{\"products\":[]}");
                                } catch (Throwable t) {
                                    XposedBridge.log(TAG + " queryWithProductIds callback failed: " + t);
                                }
                            }
                            XposedBridge.log(
                                    TAG + " Returned empty products for XDGPaymentServiceImpl.queryWithProductIds");
                            param.setResult(null);
                        }
                    });
            return true;
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed hooking XDGPaymentServiceImpl.queryWithProductIds: " + t);
            return false;
        }
    }

    private Object buildTapAuthSingle(Context context, ClassLoader cl) throws Throwable {
        TapSession session = ensureLocalTapSession(context, cl);
        if (session == null) {
            return null;
        }
        Class<?> unionTokenCls =
                XposedHelpers.findClass("com.xd.intl.account.v2.domain.model.TapUnionToken", cl);
        Constructor<?> unionCtor =
                XposedHelpers.findConstructorExact(
                        unionTokenCls, int.class, String.class, String.class, String.class);
        Object unionToken =
                unionCtor.newInstance(
                        LOGIN_ENTRY_TYPE_TAP_TAP, session.kid, session.macKey, session.scopeCsv);

        Class<?> singleCls = XposedHelpers.findClass("io.reactivex.Single", cl);
        Method justMethod = XposedHelpers.findMethodExact(singleCls, "just", Object.class);
        return justMethod.invoke(null, unionToken);
    }

    private TapSession ensureLocalTapSession(Context context, ClassLoader cl) throws Throwable {
        ensureTapSharePrefInitialized(context, cl);

        Class<?> accessTokenCls = XposedHelpers.findClass("com.taptap.sdk.AccessToken", cl);
        Object tokenObj = XposedHelpers.callStaticMethod(accessTokenCls, "getCurrentAccessToken");
        if (!isUsableToken(tokenObj)) {
            Constructor<?> tokenCtor = XposedHelpers.findConstructorExact(accessTokenCls, String.class);
            tokenObj = tokenCtor.newInstance(buildDefaultTokenJson().toString());
            XposedHelpers.callStaticMethod(accessTokenCls, "setCurrentToken", tokenObj);
        }

        Class<?> profileCls = XposedHelpers.findClassIfExists("com.taptap.sdk.Profile", cl);
        if (profileCls != null) {
            Object currentProfile = XposedHelpers.callStaticMethod(profileCls, "getCurrentProfile");
            if (currentProfile == null) {
                JSONObject profileJson = buildDefaultProfileJson();
                XposedHelpers.callStaticMethod(profileCls, "save", profileJson);
                Object parsed = XposedHelpers.callStaticMethod(profileCls, "fromJson", profileJson);
                XposedHelpers.setStaticObjectField(profileCls, "profile", parsed);
            }
        }

        String kid = (String) XposedHelpers.getObjectField(tokenObj, "kid");
        String macKey = (String) XposedHelpers.getObjectField(tokenObj, "mac_key");
        @SuppressWarnings("unchecked")
        Set<String> scopeSet = (Set<String>) XposedHelpers.getObjectField(tokenObj, "scopeSet");
        String scopeCsv = formatScopeCsv(scopeSet);
        return new TapSession(kid, macKey, scopeCsv, tokenObj);
    }

    private void ensureTapSharePrefInitialized(Context context, ClassLoader cl) {
        if (context == null) {
            return;
        }
        Class<?> prefCls = XposedHelpers.findClassIfExists("com.taptap.sdk.TapTapSharePreference", cl);
        if (prefCls == null) {
            return;
        }
        Object instance = XposedHelpers.callStaticMethod(prefCls, "getInstance");
        if (instance == null) {
            XposedHelpers.callStaticMethod(prefCls, "init", context.getApplicationContext());
        }
    }

    private boolean isUsableToken(Object tokenObj) {
        if (tokenObj == null) {
            return false;
        }
        String kid = (String) XposedHelpers.getObjectField(tokenObj, "kid");
        String macKey = (String) XposedHelpers.getObjectField(tokenObj, "mac_key");
        @SuppressWarnings("unchecked")
        Set<String> scopeSet = (Set<String>) XposedHelpers.getObjectField(tokenObj, "scopeSet");
        return kid != null
                && !kid.isEmpty()
                && macKey != null
                && !macKey.isEmpty()
                && scopeSet != null
                && scopeSet.contains("compliance");
    }

    private void invokeTapLoginCallbacks(Class<?> helperCls, Object accessToken) {
        try {
            Method notifyMethod =
                    XposedHelpers.findMethodExact(helperCls, "notifyLoginStatusListener", boolean.class);
            notifyMethod.invoke(null, true);

            Object helperInstance = XposedHelpers.callStaticMethod(helperCls, "getInstance");
            @SuppressWarnings("unchecked")
            Map<String, Object> callbacks =
                    (Map<String, Object>)
                            XposedHelpers.getObjectField(helperInstance, "loginResultCallbackList");
            if (callbacks != null && !callbacks.isEmpty()) {
                XposedHelpers.callStaticMethod(helperCls, "deleteNullCallback", callbacks);
                List<Object> snapshot = new ArrayList<>(callbacks.values());
                for (Object cb : snapshot) {
                    if (cb != null) {
                        XposedHelpers.callMethod(cb, "onLoginSuccess", accessToken);
                    }
                }
            }
            XposedHelpers.setObjectField(helperInstance, "currentLoginActivity", null);
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Failed invoking TapLoginResultCallback: " + t);
        }
    }

    private void invokeLicenseSuccess(Class<?> licenseCls, Object licenseInstance) {
        Object activity = XposedHelpers.callMethod(licenseInstance, "getActivity");
        if (activity != null) {
            Method notifyMethod =
                    XposedHelpers.findMethodExact(licenseCls, "notifyLicenseSuccess", String.class);
            try {
                notifyMethod.invoke(null, "lsposed_bypass");
                return;
            } catch (Throwable t) {
                XposedBridge.log(TAG + " notifyLicenseSuccess failed, falling back: " + t);
            }
        }
        final Object callback = XposedHelpers.getObjectField(licenseInstance, "licenseCallback");
        if (callback != null) {
            new Handler(Looper.getMainLooper())
                    .post(
                            new Runnable() {
                                @Override
                                public void run() {
                                    XposedHelpers.callMethod(callback, "onLicenseSuccess");
                                }
                            });
        }
    }

    private static JSONObject buildDefaultTokenJson() throws JSONException {
        JSONObject obj = new JSONObject();
        obj.put("kid", DEFAULT_KID);
        obj.put("access_token", DEFAULT_KID);
        obj.put("token_type", DEFAULT_TOKEN_TYPE);
        obj.put("mac_key", DEFAULT_MAC_KEY);
        obj.put("mac_algorithm", DEFAULT_MAC_ALGORITHM);
        obj.put("scope", DEFAULT_SCOPE_SPACE);
        return obj;
    }

    private static JSONObject buildDefaultProfileJson() throws JSONException {
        JSONObject obj = new JSONObject();
        obj.put("avatar", DEFAULT_PROFILE_AVATAR);
        obj.put("gender", "male");
        obj.put("is_certified", true);
        obj.put("name", DEFAULT_PROFILE_NAME);
        obj.put("openid", DEFAULT_PROFILE_OPENID);
        obj.put("unionid", DEFAULT_PROFILE_UNIONID);
        return obj;
    }

    private static String formatScopeCsv(Set<String> scopeSet) {
        if (scopeSet == null || scopeSet.isEmpty()) {
            return DEFAULT_SCOPE_CSV;
        }
        StringBuilder sb = new StringBuilder();
        for (String s : new TreeSet<>(scopeSet)) {
            if (s == null || s.isEmpty()) {
                continue;
            }
            if (sb.length() > 0) {
                sb.append(',');
            }
            sb.append(s);
        }
        return sb.length() == 0 ? DEFAULT_SCOPE_CSV : sb.toString();
    }

    private static final class TapSession {
        final String kid;
        final String macKey;
        final String scopeCsv;
        final Object accessToken;

        TapSession(String kid, String macKey, String scopeCsv, Object accessToken) {
            this.kid = kid;
            this.macKey = macKey;
            this.scopeCsv = scopeCsv;
            this.accessToken = accessToken;
        }
    }
}
