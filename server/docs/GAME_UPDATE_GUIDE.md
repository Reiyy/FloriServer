# 游戏客户端版本升级指南

当 Rotaeno 发布新版本客户端时，由于 FloriServer 已将静态资源表与协议实现、存档数据库完全分离，常规版本升级只需更新 `Tables/` 下对应的资源表，无需重建或触碰 `data/` 下的数据库。

## 标准升级流程

### 1. 更新版本标识与核心参数
编辑 `Tables/game_profile.json`：
- 更新 `client_version`（必要时更新 `supported_client_min_version`）。
- 核对 `lc_app_id`、`lc_app_key`、`xd_client_id`、`xd_app_id`、`crypto` 盐值、`level_curve` 经验曲线和 `credit_price_cents` 充值档位是否发生变化。

### 2. 更新静态资源目录表 (`Tables/catalog/`)
- **`items.json`**：追加新版本曲包、单曲、角色商品或捆绑包条目（若商品在商店售卖，填写 `shop` 块；若为非商城发放物品，`shop` 设为 `null`）。
- **`collectables.json`**：追加新角色（含形态 `form_items`）、背景、启动图与徽章。
- **`events.json` / `seasons.json`**：追加新限时活动时间窗或新赛季奖励线与商店条目。
- **`Tables/icons/`**：将提取的新版 `.webp` 图标按 `packs/`、`characters/`、`backgrounds/`、`startups/`、`badges/`、`events/` 放入对应目录。

### 3. 检查协议与模板变化 (`Tables/sdk/` & `Tables/templates/`)
- 若 SDK 初始化配置或防沉迷配置结构有更新，直接修改 `Tables/sdk/xdg_presets.json` 或 `tapsdk_presets.json`。
- 若新版本调整了云存档初始字段或新增了活动类型，可更新 `Tables/templates/cloud_save_init.json` 与 `event_saves.json`。

### 4. 运行校验与自动化测试
```powershell
cd FloriServer\server

# 1. 校验全部 JSON Schema、捆绑包引用及全部图标文件是否存在
.\.venv\Scripts\python.exe tools\validate_resources.py

# 2. 运行全部单元测试（含资源完整性与分层边界测试）
.\.venv\Scripts\pytest.exe -v
```

### 5. 探测游戏新接口（若客户端新增了 HTTP 路由或云函数）
1. 启动服务端并使用新版本客户端连接测试。
2. 打开 WebUI `曲库密钥与系统 → 系统设置与调试 → 开发者调试工具 → 未匹配请求捕获`。
3. 根据捕获到的路径或云函数名及参数键名：
   - LeanCloud 云函数在 `app/protocols/leancloud/handlers/` 新增对应 `@cloud_function("<Name>")` 处理器；
   - XDG / TapSDK 新接口在 `app/protocols/xdg/routes.py` 或 `tapsdk/routes.py` 新增适配路由，静态配置部分放入 `Tables/sdk/`。
