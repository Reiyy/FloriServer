package de.robv.android.xposed;

/** Compile-only Xposed API 82 stub; provided at runtime by LSPosed. */
public abstract class XC_MethodReplacement extends XC_MethodHook {
    public static final XC_MethodReplacement DO_NOTHING = null;

    protected abstract Object replaceHookedMethod(MethodHookParam param) throws Throwable;

    public static XC_MethodReplacement returnConstant(final Object result) {
        return null;
    }
}
