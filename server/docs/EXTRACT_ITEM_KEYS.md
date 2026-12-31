# 手机端曲包密钥与存档提取指南

本文档说明如何从安卓设备上提取 Rotaeno 的加密 `Settings`、`.userdata` 与 `GameSave` 文件，以便导入 FloriServer。

## 1. 手机端文件位置

安卓目录位于：
```
/sdcard/Android/data/<包名>/files/
```
- 官服包名：`com.xd.rotaeno.tapcn`
- 共存本地版包名：`com.xd.rotaeno.tapcnlocal`

关键文件说明：
1. **曲包密钥缓存 (`Settings`)**
   - 固定文件名：`a5c8fd3f090460f36640d4189b452a73cf47d14de7cd4a4648867d3248662956`（由 `sha256("shared_Settings")` 计算，盐值配置见 `Tables/game_profile.json`）
   - 若官服购入新曲包，连接官方服务器进入一次主界面后客户端会自动将该曲包的加密密钥写入此文件。
2. **账号辅助文件 (`.userdata`)**
   - 路径：`RotaenoLC/.userdata`
   - 包含源账号的 `objectId`，用于自动解密 `GameSave` 与 `Settings` 内的密文。
3. **云存档本地缓存 (`GameSave`)**
   - 位于 `files/` 下另一个 64 位十六进制文件名（由 `sha256("GameSave" + objectId)` 计算）。

## 2. 通过 WebUI 导入

1. **批量更新本地曲包密钥数据表**：打开控制台 `密钥表与系统 → 曲包密钥数据表 → 从 Settings 导入密钥`，上传 `Settings` 文件（若文件内未缓存离线 `objectId`，可同时上传 `.userdata` 或手填源 `objectId`）。
2. **导入完整玩家存档**：打开 `存档管理 → 导入存档`，选择 `GameSave` 与 `.userdata`（或 `Settings`），服务端会自动解密并按新账号重加密全部已购密钥。

## 3. 命令行加解密 (`tools/save_crypto.py`)

```powershell
# 查看计算后的文件名
.\.venv\Scripts\python.exe tools\save_crypto.py filename --user-id <24位objectId>

# 解密 Settings 或 GameSave 为可读 JSON
.\.venv\Scripts\python.exe tools\save_crypto.py decrypt --shared --input <Settings路径> --output settings.json
.\.venv\Scripts\python.exe tools\save_crypto.py decrypt --user-id <24位objectId> --input <GameSave路径> --output save.json

# 将修改后的 JSON 直接导入数据库
.\.venv\Scripts\python.exe tools\save_crypto.py import-save --input save.json --user-id <24位objectId>
```
