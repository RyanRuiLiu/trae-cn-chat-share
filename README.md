# trae-cn-chat-share

Trae CN 多账号聊天记录共享与导出工具（Windows）。

> 非官方工具，与 Trae CN 官方及其运营方无关。

关键词：Trae CN、多账号、聊天记录、共享、导出、SQLCipher、Windows、Python。

## 简介

Trae CN 的本地会话按 `project.user_id` 归属账号，本地服务固定按当前登录账号过滤，因此切换账号后看不到另一账号的会话。本工具在 Trae CN 退出后，将本地数据库中项目、产物与定时任务的归属改写为目标账号，使任一账号登录后都能看到全部本地聊天记录。

数据库为 SQLCipher 4 加密（AES-256-CBC、HMAC-SHA512、reserve=80、page_size=4096）。工具会逐页校验 HMAC，全零的未写入页按空页跳过；改写后重新加密并做完整性检查，校验通过才会替换原文件。

## 功能

- 跨账号共享：一次改写后，目标账号可以看到全部本地会话。
- 账号名显示：从本地登录日志读取账号名，未知账号回退显示 UID。
- 交互式菜单：查看概览、列出会话、导出记录、切换归属账号。
- 自动关闭与重启：确认迁移后自动关闭 Trae CN，完成后自动重新启动。
- 大上下文提示：切换前列出上下文较大的会话，提示首次继续对话的 token 开销。
- 只读查询：`--locate`、`--list` 快速定位数据库与浏览会话。
- Markdown 导出：为每个会话生成可读文件与索引，便于 AI 回顾。
- 可选备份：需要时通过 `--backup` 保留原始数据库。
- 新版本适配：同步改写 Trae CN 3.4.46 新增的列表同步缓存。
- 安全校验：逐页 HMAC 校验、重新加密、SQLite 完整性检查。

## 系统要求

- Windows 10 或 Windows 11
- Python 3.11 或更高版本
- 已安装 Trae CN，并至少登录过一次账号

已验证环境：Windows 11、Python 3.15.3、pycryptodome 4.7.0、Trae CN 3.4.46（构建 2.3.127174）。

Trae CN 3.4.46 新增了列表同步缓存表，工具已适配；旧版本不存在这些表时会自动跳过。

## 安装

在项目根目录执行：

```powershell
python -m pip install -e .
```

该命令会安装依赖 `pycryptodome`，并提供命令行入口 `trae-cn-chat-share`。也可以直接双击 `run.bat` 从源码运行，无需安装。

## 快速开始

1. 登录目标账号，保持 Trae CN 打开。
2. 双击 `run.bat`，进入交互式主菜单。
3. 选择选项 4「迁移到当前账号并重启 Trae CN」，输入 `Y` 确认。
4. 工具自动关闭 Trae CN，完成归属改写后自动重新启动。
5. 重新启动后，当前账号即可看到全部本地聊天记录。

请在独立窗口双击 `run.bat`。不要使用 Trae CN 内置终端运行，否则应用关闭时终端也会退出。

选项 1、2、3 为只读操作，可随时使用。若 Trae CN 已经关闭，工具会直接完成改写并启动它。

菜单示例：

```
========================================================
Trae CN 聊天记录共享工具（trae-cn-chat-share）
========================================================
数据库：C:\Users\<用户名>\AppData\Roaming\Trae CN\ModularData\ai-agent\database.db
大小：120.0 MB    Trae CN：运行中
当前登录账号：<账号名>
密钥文件：<项目目录>\db_key.json
--------------------------------------------------------
 1  查看账号与会话概览
 2  列出全部会话
 3  导出全部会话（Markdown）
 4  迁移到当前账号并重启 Trae CN
 0  退出
--------------------------------------------------------
请选择操作（0-4）:
```

切换账号时重复以下步骤：关闭 Trae CN → 重新打开并登录目标账号 → 双击 `run.bat` → 选择选项 4。

## 命令行用法

安装后可执行 `trae-cn-chat-share`，也可以使用 `python -m trae_chat_share`，参数一致。

```
python -m trae_chat_share                  非交互执行，目标为当前登录账号
python -m trae_chat_share --interactive    打开交互式主菜单
python -m trae_chat_share --dry-run        仅输出当前归属分布
python -m trae_chat_share --locate         输出数据库位置与账号概览
python -m trae_chat_share --list           列出全部会话（制表符分隔）python -m trae_chat_share --export [DIR]   导出会话为 Markdown
python -m trae_chat_share --backup         改写前备份数据库文件
python -m trae_chat_share --uid <UID>      指定目标账号
python -m trae_chat_share --db <PATH>      指定其他数据库（用于测试）
python -m trae_chat_share --wait-exit <秒> 等待 Trae CN 退出的最长时间
```

## 让 AI 快速回顾历史

以下命令均为只读，不会修改数据库，Trae CN 运行时也可执行：

```powershell
# 一步定位数据库位置、密钥状态、账号与会话概览
python -m trae_chat_share --locate

# 列出全部会话（账号、会话 ID、更新时间、标题，制表符分隔）
python -m trae_chat_share --list

# 导出全部会话为 Markdown，默认输出到 exports/
python -m trae_chat_share --export
```

导出目录包含：

- `index.md`：会话索引，列出账号、更新时间、标题与对应文件。
- `<会话ID>.md`：单个会话的完整内容，包含用户消息、助手回复与提问面板答复。

推荐读取顺序：先读 `exports/index.md` 定位会话，再读对应的 `<会话ID>.md`，无需扫描原始数据库。

## 工作原理

1. 从 `db_key.json` 读取密钥；密钥不可用时，从加载 `harness` 模块的 Trae CN 进程内存中扫描并校验（旧版本使用 `ai_agent`，工具同时兼容）。
2. 逐页校验 HMAC 后解密数据库（全零的未写入页按空页跳过），并合并 `database.db-wal` 中已提交的帧。
3. 在临时目录中改写归属字段与列表同步缓存，并通过 SQLite 完整性检查。
4. 使用原盐值与密钥重新加密，逐页校验后替换原数据库，删除残留的 WAL/SHM 文件。

## 数据范围与校验

迁移只改写决定“会话归属与可见性”的字段：

| 表 | 处理 |
| --- | --- |
| `project` | 改写 `user_id`，是账号可见性的决定字段 |
| `local_artifact` | 改写 `user_id` |
| `scheduled_tasks` | 改写 `user_id` |
| `list_projection_payload` | 改写 `user_id`，并同步替换投影 JSON 内的 `user_id`（3.4.46 新增） |
| `list_change_log` | 改写 `user_id`（3.4.46 新增） |
| `chat_session`、`history_v2`、`chat_turn`、`todo_list`、`session_project` 等 | 通过 `project_id` 或 `session_id` 关联，无需改写 |
| `server_history_info` | `user_id` 仅作元数据，查询按 `conversation_id` 关联，无需改写 |

以下表包含 `user_id`，但属于目标账号自身状态，不纳入迁移：

| 表 | 原因 |
| --- | --- |
| `user_configuration` | 目标账号的界面与功能配置；覆盖会造成配置错乱 |
| `model_config_cache` | 目标账号的模型清单；实测两个主要账号的配置哈希一致 |
| `agent`、`core_memory` | 账号级 AI 状态，当前无数据 |
| `assistant_migration_run`、`assistant_migration_acknowledgement` | 账号级助理迁移记录，目标账号已有自己的记录 |
| `uid_fusion_mapping` | 平台下发的 UID 融合关系，不参与本地过滤 |

迁移完成后会校验：

- 全部项目归属目标账号。
- 全部可见会话的所属项目归属目标账号。
- 全部产物与定时任务归属目标账号。
- 列表同步缓存无旧账号残留，投影 JSON 内的 `user_id` 已同步替换。
- 无项目的孤立会话会单独提示数量。

完整的归属字段与路径均由实际数据库结构审计确定，没有其他影响会话可见性的账号字段。

## 目录结构

```
trae-cn-chat-share/
├── .gitattributes
├── .gitignore
├── LICENSE
├── README.md
├── pyproject.toml
├── run.bat
├── src/
│   └── trae_chat_share/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── constants.py
│       ├── crypto.py
│       ├── database.py
│       ├── export.py
│       ├── identity.py
│       ├── interactive.py
│       ├── keys.py
│       ├── menu.py
│       ├── operations.py
│       ├── process.py
│       ├── ui.py
│       └── wal.py
└── tests/
    ├── __init__.py
    ├── test_crypto.py
    ├── test_database.py
    ├── test_identity.py
    ├── test_ui.py
    └── test_wal.py
```

运行时生成的文件：

- `db_key.json`：数据库密钥，仅保存在本机，已被 `.gitignore` 排除。
- `exports/`：Markdown 导出结果。
- `backup_<时间戳>_database.db*`：使用 `--backup` 时生成的备份。

## 测试

```powershell
python -m unittest discover -v
```

## 备份与回滚

默认不创建备份。需要保留原始文件时，改写前附加 `--backup`，备份写入项目根目录。回滚时关闭 Trae CN，将备份文件复制回数据库路径，并删除同目录下的 `-wal`、`-shm` 文件。未启用备份时，改写完成后无法回滚。

## 常见问题

**迁移时为什么需要关闭 Trae CN？**

数据库被运行中的 Trae CN 独占锁定，且应用会持续写入，必须在退出后改写才能保证一致性。交互式菜单会自动请求 Trae CN 关闭，等待其正常退出后继续；若自动关闭未完成，会提示手动关闭。

**当前登录账号如何识别？**

读取最新一次启动日志中的 `updateUserInfo.userId`，即本地数据库实际使用的旧 UID；账号名来自同一日志的 `getUserInfo.ScreenName`。登录令牌中的 UID 是融合后的新 UID，不作为本地归属判断。新旧 UID 会按 `uid_fusion_mapping` 合并显示。

**账号名从哪里来？**

从本地日志的 `getUserInfo` 响应读取 `ScreenName`，并按 UID 融合关系映射到新旧 UID。日志中没有记录的账号显示 UID。

**为什么账号下会有多个 Assistant 项目？**

历史迁移可能为不同账号分别创建 Assistant 项目，迁移后它们归入同一账号。工具不删除这些项目，以免影响 Trae CN 的助理功能；聊天列表不受影响。

**切换账号后第一次聊天为什么消耗很多 token？**

Trae 的会话历史与提示缓存按账号隔离。迁移归属后，新账号首次继续一个旧会话时，客户端会提交该会话的完整本地历史；本地记录显示该次请求的上下文 token 数等于整段历史的规模，因此消耗明显高于原账号。之后的消息恢复正常，新建会话不受影响。工具会在迁移前列出上下文较大的会话并提示；若不希望承担该开销，可在迁移后新建会话。

**密钥从哪里来？**

首次获取时从 Trae CN 进程内存中扫描，并通过数据库页 HMAC 校验后保存到 `db_key.json`。因此获取密钥时 Trae CN 必须正在运行。

**每次切换账号都要运行吗？**

是。工具按当前登录账号改写归属，切换账号后需要再次运行。

**Trae CN 升级后还能用吗？**

工具依赖当前版本的数据库结构与账号过滤方式。升级后如果结构变化，可能需要更新适配。

**会上传聊天记录吗？**

不会。工具只在本机读写数据库与导出文件，不发送网络请求。

## 隐私与安全

- `db_key.json` 包含数据库密钥，已被 `.gitignore` 排除，请勿提交或分享。
- 导出的 Markdown 包含聊天原文，请妥善保管。
- 工具不会修改 `user_configuration` 与 `model_config_cache` 等账号配置。

## 免责声明

本工具为非官方项目，与 Trae CN 官方及其运营方无关。改写本地数据库存在数据损坏风险，请在使用前自行备份重要数据。作者不对因使用本工具造成的任何损失承担责任。

## 许可证

本项目采用 [MIT License](LICENSE)。

## 反馈

问题与建议请通过 GitHub Issues 提交：
<https://github.com/RyanRuiLiu/trae-cn-chat-share/issues>

维护者：Ryan Liu
