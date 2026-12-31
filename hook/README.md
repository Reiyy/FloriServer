# FloriServer Helper (`hook/`)

针对本地共存版客户端 (`com.xd.rotaeno.tapcnlocal`) 及官服原包 (`com.xd.rotaeno.tapcn`，仅用于免改包名直接测试新版本) 配套 `FloriServer` 使用的 LSPosed 模块（模块名称 `FloriServer Helper`，包名 `floriserver.helper`，当前版本 `v1.0.0`，`versionCode = 1`）。

## 作用域说明

- `com.xd.rotaeno.tapcnlocal`：本地共存版客户端，默认勾选即可。
- `com.xd.rotaeno.tapcn`：国服官服原包，仅在直接用官服安装包测试 `FloriServer` 时勾选；**正常连接官服游玩时请保持未勾选**（同时确保关闭本地 Hosts / 代理转发），避免被模块拦截官服请求或修改登录流程。另注意同一包名在官服与本地服间切换会共用客户端本地缓存目录。

## 主要功能

1. **防误连官服与版本兼容守卫 (`LocalServerGuard.java`)**：启动及网络请求前探测 `/admin/api/v1/health`，严格校验响应 JSON 中 `app` 字段为 `"FloriServer"`，并读取安装包 `versionName` 与服务端声明的 `game_version` / `supported_client_min_version` / `compatible_client_versions` 比对（支持兼容列表与最低版本控制，高于目标版本直接阻断）；未连接或版本不兼容时弹窗拒绝继续启动。
2. **原生时间 Hook (`TimeHookBridge.java` + `time_hook.cpp`)**：读取服务端 `/admin/api/v1/health` 返回的 `virtual_clock` 偏移量，通过 `librotaenotime.so` 对 Unity `libil2cpp.so` 进行 PLT/GOT `gettimeofday` 偏移，体验历史/循环活动时**无需修改手机系统时间**。
3. **免 TapTap 拉起与校验绕过 (`RotaenoHook.java`)**：拦截 `TapTapPreApproveImpl`、`TapTapAuthImpl`、`TapLoginHelper`、`TapTapLicense` 与 `XDGPaymentServiceImpl.queryWithProductIds`，直连本地服务端完成认证与内购查询（默认资料占位符已脱敏为 `RotaenoPlayer`）。

## 构建 APK (`build_apk.ps1`)

本模块无需系统级 Gradle 缓存下载，直接使用已安装的 Android SDK、Build-Tools 与 NDK 编译签名，脚本会自动探测 `ANDROID_HOME`、`ANDROID_SDK_ROOT` 或 `D:\AndroidSDK` 下最新的 `build-tools`、`platforms` 与 `ndk`：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_apk.ps1
```

默认输出与签名校验产物：
- `out/FloriServerHelper-v1.0.0.apk`

如需手动指定 SDK 或签名密钥，可传入 `-SdkDir`、`-BuildToolsVersion`、`-PlatformVersion`、`-NdkVersion`、`-KeystorePath` 等参数。
