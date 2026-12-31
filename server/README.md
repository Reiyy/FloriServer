# FloriServer Backend (`server/`)

基于 FastAPI + 原生 `sqlite3` 构建的 Rotaeno 本地协议服务端（服务端标识 `FloriServer`，当前版本 `v1.0.0`）。

## 运行方式（两种可选）

### 方式一：源码运行

```powershell
# 在 server/ 目录下创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# 复制或按需编辑监听与后台登录配置（默认 0.0.0.0:8080，默认后台密码 floriserver）
Copy-Item config.example.json config.json

# 源码仓库已忽略 Tables/（需单独获取分发包）：启动服务端或运行测试前请放置到 server/Tables/（或设置 FLORI_TABLES_DIR）
# 若从源码仓库首次启动且尚未存在 app/static/webui/，需先构建 WebUI 静态包
Push-Location webui; npm ci; if ($LASTEXITCODE -eq 0) { npm run build }; Pop-Location

# 启动服务端（监听地址与端口通过 config.json、环境变量或 CLI 参数设置）
.\.venv\Scripts\python.exe floriserver.py
```

### 方式二：Docker / Docker Compose 运行

适合 Linux 服务器、NAS 或 Docker Desktop 部署，镜像内置多阶段构建的 WebUI 静态包与 Python 3.12 运行环境，只需准备外置 `Tables/` 目录：

```bash
# 在 server/ 目录下确认已放置 Tables/，随后一键构建并后台启动
docker compose up -d --build

# 查看日志 / 停止容器
docker compose logs -f
docker compose down
```

常用自定义方式：
- **修改对外端口**：在同目录 `.env` 中设置 `FLORI_PORT=9090`，或执行 `FLORI_PORT=9090 docker compose up -d`（容器内仍监听 `8080`，通过端口映射对外暴露）。
- **修改后台密码 / 开关**：取消 [docker-compose.yml](docker-compose.yml) 中 `FLORI_ADMIN_PASSWORD` 等环境变量注释或写入 `.env`，容器配置持久化在 `./data/config.json`。
- **单镜像直接运行**：
  ```bash
  docker build -t floriserver:1.0.0 .
  docker run -d --name floriserver -p 8080:8080 \
    -v "$(pwd)/Tables:/app/Tables:ro" \
    -v "$(pwd)/data:/app/data" \
    -e FLORI_CONFIG_PATH=/app/data/config.json \
    floriserver:1.0.0
  ```

启动后可访问：
- Web 管理控制台：`http://127.0.0.1:8080/admin`
- OpenAPI 文档：`http://127.0.0.1:8080/docs`
- 健康检查：`http://127.0.0.1:8080/admin/api/v1/health`

## 配置优先级与环境变量

监听地址、端口与调试开关按以下顺序生效：**CLI 参数 > 环境变量 > `config.json` > 默认值**。

支持优先读取 `FLORI_*`，并向后兼容 `ROTAENO_*`：
- `FLORI_HOST` / `ROTAENO_HOST`
- `FLORI_PORT` / `ROTAENO_PORT`
- `FLORI_CONFIG_PATH` / `ROTAENO_CONFIG_PATH`
- `FLORI_DB_PATH` / `ROTAENO_DB_PATH`
- `FLORI_DATA_DIR` / `ROTAENO_DATA_DIR`
- `FLORI_TABLES_DIR` / `ROTAENO_TABLES_DIR`
- `FLORI_RESOURCES_DIR` / `ROTAENO_RESOURCES_DIR`
- `FLORI_ICONS_DIR` / `ROTAENO_ICONS_DIR`
- `FLORI_SEEDS_DIR` / `ROTAENO_SEEDS_DIR`
- `FLORI_AUTO_SEED` / `ROTAENO_AUTO_SEED`
- `FLORI_STRICT_LC_SIGN` / `ROTAENO_STRICT_LC_SIGN`
- `FLORI_LOG_UNMATCHED` / `ROTAENO_LOG_UNMATCHED`
- `FLORI_ADMIN_PASSWORD` / `ROTAENO_ADMIN_PASSWORD`（Web 管理后台登录密码，也可在 `config.json` 中通过 `admin_password` 定义）

## 面向可持续演进的架构设计

- **协议逻辑、静态数据表与存档数据库分离（`Tables/` + `data/` + `app/resources/`）**：
  - 所有随游戏版本变化的静态数据表、图标素材与建库种子（`game_profile.json`、合并后的唯一商品曲包主表 `catalog/items.json`、收集品 `collectables.json`、活动 `events.json`、多赛季 `seasons.json`、默认模板 `templates/`、SDK 静态响应 `sdk/`、图标 `icons/` 与种子 `seeds/`）统一归口到 `Tables/`（由 `.gitignore` 忽略、单独分发），由 `ResourceRegistry` 按文件修改指纹热缓存加载与校验。
- **动态覆写与数据库迁移（`SCHEMA_VERSION = 4`）**：
  - `data/` 仅保留运行时动态数据库（`data/runtime/rotaeno.db`）与个人存档备份（`data/bootstrap/`）。SQLite 仅存储玩家存档、32 字节曲包源密钥以及 WebUI 主动修改的动态覆写（`system_state`、`shop_overrides`、`liveops_state`）。更新 `Tables/` 后无需重置数据库，未覆写的商城条目与 SDK 配置自动生效，现有 v2/v3 数据库重启时自动平滑升级。
- **未匹配请求探测器**：所有落到 HTTP 404（非 `/admin` 路径）与未实现 LeanCloud 云函数的请求会记录到内存环形缓冲区，可在控制台「曲库密钥与系统 → 系统设置与调试 → 开发者调试工具 → 未匹配请求捕获」查看。

更多架构细节与升级 SOP 请参阅 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 与 [docs/GAME_UPDATE_GUIDE.md](docs/GAME_UPDATE_GUIDE.md)。

## 命令行工具 (`tools/`)

- 校验资源表与图标完整性：`.\.venv\Scripts\python.exe tools\validate_resources.py`
- 初始化/重建数据库：`.\.venv\Scripts\python.exe tools\init_db.py [--force] [--db path] [--seeds path]`
- 加解密本地存档：`.\.venv\Scripts\python.exe tools\save_crypto.py --help`

## 运行测试与构建前端

```powershell
# 后端单元测试与架构守护检查
.\.venv\Scripts\pytest.exe -v

# 重新构建 WebUI 静态包（输出至 app/static/webui/）
cd webui
npm install
npm run build
```
