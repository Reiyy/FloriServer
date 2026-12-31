# FloriServer
[![Release](https://img.shields.io/github/v/release/Reiyy/FloriServer?include_prereleases)](https://github.com/Reiyy/FloriServer/releases)
[![Downloads](https://img.shields.io/github/downloads/Reiyy/FloriServer/total)](https://github.com/Reiyy/FloriServer/releases)

## 简介 

FloriServer 是 Rotaeno 的服务器模拟器。

## 兼容性

目标版本：v3.1.0 Tap国服

![WebUI](tools/Documentation/img/web.png)

## 运行

> **前置**：启动前请先获取单独分发的 `Tables/` 目录并放入 `server/Tables/`（或通过环境变量 `FLORI_TABLES_DIR` 指定路径）。

### 源代码运行
需要 Python `>=3.11`（推荐 3.12）与 Node.js（仅当 `server/app/static/webui/` 尚未构建时需要）。以下步骤均在 `server/` 目录下执行：

1. 进入 `server/` 目录并确认已放置 `Tables/` 目录。
2. 创建虚拟环境并安装依赖：
   - Windows (PowerShell)：
     ```powershell
     cd server
     python -m venv .venv
     .\.venv\Scripts\pip.exe install -r requirements.txt
     ```
   - Linux / macOS：
     ```bash
     cd server
     python3 -m venv .venv
     ./.venv/bin/pip install -r requirements.txt
     ```
3. 复制配置文件（可选，默认监听 `0.0.0.0:8080`，默认后台密码 `floriserver`）：
   - Windows：`Copy-Item config.example.json config.json`
   - Linux / macOS：`cp config.example.json config.json`
   > 监听地址、端口与后台密码通过 `config.json`、环境变量（`FLORI_HOST` / `FLORI_PORT` / `FLORI_ADMIN_PASSWORD`）或命令行参数设置。
4. 构建 WebUI 静态资源（若 `server/app/static/webui/index.html` 已存在可跳过）：
   - Windows (PowerShell)：`Push-Location webui; npm ci; if ($LASTEXITCODE -eq 0) { npm run build }; Pop-Location`
   - Linux / macOS：`cd webui && npm ci && npm run build && cd ..`
5. 启动服务端：
   - Windows：`.\.venv\Scripts\python.exe floriserver.py`
   - Linux / macOS：`./.venv/bin/python floriserver.py`

### Docker Compose 运行
无需安装本地 Python 与 Node.js 环境（镜像内自动完成前端构建与后端环境配置）：

1. 进入 `server/` 目录，确认 `server/Tables/game_profile.json` 已存在（否则 Docker 会自动创建空目录导致容器启动失败）。
2. （可选）按需编辑 [server/docker-compose.yml](server/docker-compose.yml) 或在 `server/` 下新建 `.env` 修改对外端口或后台密码：
   ```env
   FLORI_PORT=8080
   FLORI_ADMIN_PASSWORD=floriserver
   ```
   > - `FLORI_PORT` 仅修改宿主机映射端口，容器内部仍监听 `8080`。
   > - 若通过 `.env` 修改 `FLORI_ADMIN_PASSWORD` 等环境变量，请同步取消 `server/docker-compose.yml` 中对应 `environment` 行的注释；环境变量优先级高于 `server/data/config.json`。
3. 构建并后台启动容器（首次会自动构建镜像，存档与配置自动持久化到 `server/data/`）：
   ```bash
   cd server
   docker compose up -d --build
   ```
4. 常用维护命令：
   ```bash
   docker compose logs -f   # 查看实时日志
   docker compose restart   # 重启服务
   docker compose down      # 停止并移除容器
   ```

### 客户端
- Web 管理控制台：`http://127.0.0.1:8080/admin`（默认登录密码：`floriserver`）
- 若修改了对外端口，请将上述地址中的 `8080` 替换为实际端口。
- **安全提示**：服务端默认监听 `0.0.0.0:8080` 并使用默认密码 `floriserver`；在局域网或公网环境部署时，请务必修改后台密码。
- **客户端接入**：先按下方 [代理配置（ProxyPin）](#代理配置proxypin) 将客户端流量转发到服务端；如需活动时间修改及未开代理时的防误连拦截，可按需安装 [Hook 模块（可选）](#hook-模块可选floriserver-helper)。更多后端与模块细节请参阅 [server/README.md](server/README.md) 与 [hook/README.md](hook/README.md)。

## 代理配置（ProxyPin）

客户端需通过代理工具将游戏请求转发至 FloriServer。推荐使用 [ProxyPin](https://github.com/wanghongenpin/proxypin)：

1. **生成重写配置文件**：
   - 登录 Web 管理控制台（`http://127.0.0.1:8080/admin`），进入 **密钥表与系统 → ProxyPin 重写配置**。
   - 填写运行 FloriServer 的服务端 IP（可点击页面上的局域网 IP 快捷标签填入）与端口（默认 `8080`）。
   - 点击 **生成配置** 并 **下载配置文件**，得到 `proxypin-rewrites.config`。
   - > 也可手动编辑模板文件 [server/tools/proxypin-rewrites.config](server/tools/proxypin-rewrites.config)，将其中的 `127.0.0.1:8080` 替换为实际的服务端 IP 与端口。模板包含 LeanCloud、XDG、TapSDK、Billboard 及日志上报等 13 条重定向规则。
2. **安装并信任 HTTPS 证书**：
   - 在手机上打开 ProxyPin，按软件内指引安装并信任其 HTTPS 根证书（CA 证书），确保能够对 HTTPS 请求进行重写。
   - 如使用 Android 7.0+ 且未对客户端做证书信任处理，需通过系统证书（Root）或客户端自带方式信任 CA 证书。
3. **导入请求重写规则并启动代理**：
   - 在 ProxyPin 中进入 **请求重写** → **导入**，选择下载好的 `proxypin-rewrites.config`，确认规则已启用。
   - 若服务端与手机不在同一台设备，请确保两者处于同一局域网，且防火墙已放行服务端端口（默认 `8080`）。
   - 启动游戏前，先在 ProxyPin 中开启代理/抓包功能。
4. **验证连通性**：
   - 可在手机浏览器访问 `http://<服务端IP>:<端口>/admin/api/v1/health`，若返回包含 `"app":"FloriServer"` 的 JSON，说明网络可达。
   - 正常连接官服游玩时，请**关闭 ProxyPin 代理**（或停用上述重写规则）。

## Hook 模块（可选，FloriServer Helper）

> **注意**：`FloriServer Helper`（包名 `floriserver.helper`）是**可选增强模块**，并非使用 FloriServer 的必需组件。仅通过 ProxyPin 配置好代理即可正常连接服务端游玩。

该模块基于 [LSPosed](https://github.com/LSPosed/LSPosed)，主要提供以下辅助功能：

- **活动时间修改（虚拟时钟同步）**：自动读取服务端 `/admin/api/v1/health` 返回的 `virtual_clock` 偏移量，通过原生时间 Hook（`librotaenotime.so`）修改游戏进程内时间，体验历史或循环活动时**无需更改手机系统时间**。
- **未启动代理时的拦截防护与版本校验**：在初始化及网络请求前通过代理探测服务端健康接口（确认响应中 `app` 为 `"FloriServer"`）并比对客户端版本兼容性；若代理未开启、服务端不可达或版本不兼容，会拦截官方域名请求并弹窗阻止启动，避免误连官服。
- **免 TapTap 拉起与校验绕过**：简化本地环境下的登录与内购查询流程。

### 安装与使用

1. 前往 [发布页](https://github.com/Reiyy/FloriServer/releases) 下载 `FloriServerHelper-v*.apk` 并安装（也可参照 [hook/README.md](hook/README.md) 使用 `build_apk.ps1` 自行构建）。
2. 在 LSPosed 管理器中启用模块 `FloriServer Helper`，并勾选作用域：
3. 强行停止游戏后重新启动（使用前请确认 FloriServer 与 ProxyPin 均已开启）。
4. 后续在 WebUI 调整虚拟时钟后，重进游戏即可自动同步新时间。

## 下载

前往 [发布页](https://github.com/Reiyy/FloriServer/releases)

## 参与的模型
![Gemini 4 Hydrogen](https://img.shields.io/badge/Gemini_4_Hydrogen-8E75B2?logo=googlegemini&logoColor=white)
![Gemini 4 Neon](https://img.shields.io/badge/Gemini_4_Neon-8E75B2?logo=googlegemini&logoColor=white)
![Gemini 4 Carbon](https://img.shields.io/badge/Gemini_4_Carbon-8E75B2?logo=googlegemini&logoColor=white)

## 致谢

- [ProxyPin](https://github.com/wanghongenpin/proxypin): 提供代理请求重写功能
- [LSPosed](https://github.com/LSPosed/LSPosed): Hook模块由LSPosed支持


## 许可证

FloriServer 采用 **GNU Affero General Public License v3 ([AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0.html))** 许可证。

## 免责声明
FloriServer 是一个非官方的游戏服务器模拟器，专为学习和研究开发。它与 Rotaeno 的开发者、发行商或运营商没有任何关联，也未获得其认可或支持。

我们不支持或认可任何商业用途，并强烈反对任何商业用途。这包括运营付费服务、收取访问权限或游戏内福利费用、出售模拟器或基于该模拟器的服务，以及任何其他对该项目的商业利用。我们仅认可并支持非商业性的学习和研究用途。

所有游戏名称、商标、角色、美术作品、客户端软件及其他原创游戏素材均归其各自权利持有人所有。本项目未授权使用或分发这些素材。

用户有责任确保其对本项目及任何相关客户端软件或数据的使用符合适用的法律、许可和协议。本项目的许可协议不授权干扰官方服务、未经授权访问系统或侵犯第三方权利。维护者不认可或协助此类活动。

本软件按“原样”提供，在适用法律允许的范围内，不提供任何形式的担保。兼容性、完整性、安全性以及已保存数据的保存均不予保证。使用本软件需自行承担风险并做好备份。本免责声明中的任何内容均不限制适用法律下不可排除的权利或义务，也不取代项目适用许可协议的条款。

权利持有人如有任何疑问，可通过项目的问题跟踪器联系存储库维护者进行审查。

---

<div align="center">
  <img src="tools/Documentation/img/Flori.jpeg" width="100" alt="Flori" />
</div>
