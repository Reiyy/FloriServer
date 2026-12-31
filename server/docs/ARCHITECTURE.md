# FloriServer 服务端架构设计说明

FloriServer 采用**单向依赖的四层架构**，将“协议与业务逻辑实现”与“游戏版本静态资源表”彻底分离。

## 1. 分层与依赖规则

```text
app/protocols/ & app/api/admin/     # 协议适配层 & 管理台 HTTP 路由（薄路由，无业务逻辑）
              │
              ▼
         app/services/              # 领域业务服务层（SaveCodec, Economy, Auth, Catalog, LiveOps...）
              │
       ┌──────┴──────┐
       ▼             ▼
app/repositories/  app/resources/   # SQLite 动态状态仓储  &  只读资源表加载校验层
       │             │
       └──────┬──────┘
              ▼
          app/core/                 # 纯基础设施（配置、SQLite 迁移、时间/虚拟时钟、AES 原语、通用异常）
```

### 强约束边界（由 `tests/test_architecture_boundaries.py` AST 自动守护）
1. `app/core/`：不导入任何业务、资源表、仓储或协议模块，也不包含游戏写死常数或协议错误码。
2. `app/resources/`：仅读取 `Tables/`（含 `catalog/`、`sdk/`、`templates/`、`game_profile.json` 与 `icons/`），提供强类型 Pydantic 模型与热缓存查询，不触碰数据库或路由。
3. `app/repositories/`：仅操作 SQLite 中的运行时动态状态（存档、密钥、订单、运营覆写），不依赖业务服务或资源表。
4. `app/services/`：通过 `ServiceContainer` 注入依赖；不直接导入 `app/protocols/`、`app/api/`，业务异常统一抛出 `app/services/errors.py` 中的 `BusinessError(api_code=...)`。
5. `app/protocols/`：按客户端协议域拆分为 `leancloud/`、`xdg/`、`tapsdk/`、`billboard/`、`telemetry/`，负责协议外壳组装、`BusinessError -> LeanCloud` 序列化以及动态虚拟时钟时间戳注入。

---

## 2. 数据生命周期划分

| 数据类别 | 存储位置 | 生命周期 | 说明 |
| --- | --- | --- | --- |
| **只读游戏资源表** | `Tables/` | 随游戏客户端版本升级更新 | 包含 `game_profile.json`、`catalog/{items,collectables,events,seasons}.json`、`templates/*`、`sdk/{xdg,tapsdk,billboard}_presets.json` |
| **本地图标素材** | `Tables/icons/` | 随客户端版本增补 | WebP 图标资源，经 `/admin/icons/*` 提供 |
| **首次建库引导种子** | `Tables/seeds/` | 仅首次建库或 `--force` 时使用 | `default_user.json` 与 `default_notices.json` |
| **玩家与运营动态态** | `data/runtime/rotaeno.db` | 运行时持久化 | 玩家存档、32 字节曲包源密钥、订单、`system_state`、`shop_overrides`、`liveops_state`（个人备份位于 `data/bootstrap/`） |

---

## 3. “静态底表 + 动态覆写（Overlay）”工作机制

1. **商品与商店 (`CatalogService`)**：
   - 底表来自 `Tables/catalog/items.json`（同时服务商店上架条目与后台曲包名称/图标/分类，消除多处冗余）。
   - 管理员在控制台设置的限时折扣、免单、下架或自定义上架条目写入 SQLite `shop_overrides` 表；读取时按 `sid` 叠加覆写，再结合当前虚拟时钟实时计算折后价。
2. **SDK 静态配置 (`app/protocols/{xdg,tapsdk,billboard}`)**：
   - 默认读取 `Tables/sdk/*.json`；若管理员通过控制台高级编辑器写入自定义键值，则保存在 `liveops_state.config_overrides` 中并在请求时深度合并叠加。
3. **平滑迁移 (`SCHEMA_VERSION = 4`)**：
   - 旧版 v2/v3 数据库重启时由 `Database._migrate_to_v4()` 自动将 `server_configs` 与 `item_listings` 拆迁至 `system_state`、`liveops_state` 与 `shop_overrides`，随后 `DatabaseInitializer.reconcile_legacy_overrides()` 会自动清理与底表完全一致的旧种子副本，同时完整保留所有用户自定义的虚拟时钟、活动折扣与账号配置。
