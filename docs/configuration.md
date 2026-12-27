# 配置与接口

## 运行目录与文件

默认 `CATCALL_HOME` 是 `app.py` 所在目录；数据与声音位置可以独立覆盖：

```text
CATCALL_HOME/
├── data/
│   ├── config.json   # 设置 + 密码哈希（chmod 600）
│   ├── secret        # 随机会话签名密钥（chmod 600）
│   └── play.log      # 播放日志，每行一条
└── sounds/           # 声音文件；此目录中的音频永远只在本机播放
```

`data/`、`sounds/`、`secret`、`*.wav` 都已被仓库 `.gitignore` 忽略，避免误把个人录音、配置或密钥提交到 GitHub。

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `CATCALL_HOME` | `app.py` 所在目录 | 基础目录 |
| `CATCALL_DATA_DIR` | `$CATCALL_HOME/data` | 覆盖数据目录 |
| `CATCALL_SOUNDS_DIR` | `$CATCALL_HOME/sounds` | 覆盖声音目录 |
| `CATCALL_AUDIO_USER` | 空（当前进程用户） | 若设置且与当前 UID 不同，用 `sudo -n -u <user> env XDG_RUNTIME_DIR=/run/user/<uid> …` 调 `pactl`/`paplay`；用于 root 服务连接桌面用户 PulseAudio |
| `CATCALL_HOST` | `127.0.0.1` | uvicorn 监听地址 |
| `CATCALL_PORT` | `8077` | uvicorn 监听端口 |
| `CATCALL_COOKIE_SECURE` | `0` | 真值 `1/true/yes` 时登录 Cookie 带 `Secure`，用于 HTTPS |
| `CATCALL_ADMIN_PASSWORD` | 无 | **仅首次初始化**：配置尚无密码时读入、哈希并立即从进程环境中移除；之后修改密码用 `tools/set_password.py` |

密钥不可写在仓库里。`install.sh` 生成的 `/etc/catcall.env` 只包含路径、用户名、监听地址和 Cookie 选项，不含密码。

## `config.json`

示例（`password` 仅示意格式，不是真实可登录的哈希）：

```json
{
  "enabled": true,
  "start": "09:00",
  "end": "18:00",
  "interval_min": 20,
  "interval_max": 45,
  "volume": 42,
  "bt_mac": "AA:BB:CC:DD:EE:FF",
  "password": "pbkdf2_sha256$210000$<random-salt>$<derived-key>",
  "sink": ""
}
```

| 字段 | 类型 / 范围 | 行为 |
|---|---|---|
| `enabled` | bool | 自动模式开关；手动播放不依赖它。关闭时 `next_play` 为 0。 |
| `start` / `end` | `HH:MM` 24 小时制，允许 0–23 时 / 0–59 分 | 播放窗口为 `[start, end)`；若 `start > end` 表示跨午夜。 |
| `interval_min` / `interval_max` | 1–240 的整数，且 min ≤ max | 每次从 `[min×60, max×60]` 秒中随机挑一个间隔；修改后立即重新安排下一次。 |
| `volume` | 0–100 的整数 | 保存即通过 `pactl set-sink-volume` 应用到当前 bluez sink，并在每次播放前再设一次。 |
| `bt_mac` | 空或 `AA:BB:CC:DD:EE:FF` | 空表示使用系统默认音频输出；应用播放前会检查连接并尝试重连。 |
| `password` | `pbkdf2_sha256$210000$salt$hash` | 首次启动或迁移旧明文配置时自动转哈希；不要手动复制示例哈希。 |
| `sink` | 字符串 | 保留字段；当前版本实际从 `pactl list short sinks` 查找 bluez sink。 |

设置变更由网页自动保存，无需“保存设置”按钮。无效输入（错误时间、音量 101、最短间隔大于最长间隔等）返回 HTTP 400 并保持原值。

## 调度逻辑

- 自动模式开启、处于时段内、`next_play <= 0`：立即安排 `现在 + 随机间隔`。
- 到点：调用播放控制器，并立刻安排下一次（从当前时刻起重新随机）。
- 开启、但在时段外：下一次是 `下一场 start + 随机间隔`，所以界面会显示“明天 09:xx”，而不是永远“计算中…”。
- 修改时段或间隔：重新随机安排。修改音量：不会重排当前预约。
- `next_play` 只保存在内存，重启服务后会重新随机；这能避免在重启后立刻响，也可以防止长期固定时间表。
- 自动模式一次只播放一条；播放中新的手动请求会返回 `busy`，不会叠音。

## HTTP 接口

除 `/healthz`、`/login` 和静态登录表单外，所有接口需要登录 Cookie；未登录 API 返回 `401`，页面重定向到 `/login`。交互式自动生成的 OpenAPI 文档页面已关闭。

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/healthz` | `{"ok": true}`，用于监控；不暴露设置 |
| GET/POST | `/login` | 输入密码登录；成功返回 303 并设置 HttpOnly / SameSite=Lax Cookie（30 天） |
| GET | `/logout` | 清 Cookie |
| GET | `/` | 响应式控制台 |
| GET | `/api/status` | 完整状态：`enabled`, `start`, `end`, `interval_min`, `interval_max`, `volume`, `bt_mac`, `bt_connected`, `next_play`, `playing`, `playing_sound`, `sounds`, `sound_descs`, `last_log` |
| POST | `/api/toggle` | `{"enabled": true/false}`；返回 `next_play` |
| POST | `/api/settings` | 部分更新：`start`, `end`, `interval_min`, `interval_max`, `volume`, `bt_mac`；返回 `volume_applied`, `next_play`, 当前设置 |
| POST | `/api/play` | `{"sound":"可选的文件名"}`；不传/空值则随机选一条；播放中返回 `{"ok":false,"busy":true}` |
| POST | `/api/stop` | 立即中断当前 `paplay`，返回 `was_playing` 与最新 `playing`；不会关闭自动模式 |
| POST | `/api/reconnect` | 后台尝试重连 `bt_mac` |
| POST | `/api/sounds` | multipart 上传字段 `files`（可多个），只接受常见音频扩展名；同名校验后覆盖 |
| GET | `/api/logs` | 最近 30 条播放日志（最新在前） |

**播放状态**：`playing` 在“准备、连接蓝牙、正在输出”整个期间为 true；`playing_sound` 在随机选中后显示文件名。`/api/stop` 会等待播放线程释放 busy，正常播放中通常几十毫秒完成。

## 声音文件命名

- 显示顺序按文件名排序；描述来自 `app.py` 的 `SOUND_DESC`。
- 默认 14 条演示音轨的描述与文件名见 [sound-guide.md](sound-guide.md)；其他自定义上传文件显示“自定义上传”。
- 支持 `.wav`, `.mp3`, `.ogg`, `.flac`, `.m4a`, `.aac`, `.opus`；实际解码取决于 GStreamer 的 `paplay` 插件。最稳妥的是 44.1 kHz WAV/OGG。
- 上传只保留安全文件名（字母数字、中文、`_.-`），并强制小写扩展名；不会解析视频或外部 URL。
- 长音轨可超过 2 分钟：`paplay` 硬超时为 600 秒。超过 10 分钟的文件会被截断并记为 ERR；需要更长可自行调整 `paplay()` 默认值。

## systemd 与监听

服务模板在 [`deploy/catcall.service.in`](../deploy/catcall.service.in)。安装脚本把 `__APP_DIR__` 替换后写入 `/etc/systemd/system/catcall.service`，读取 `/etc/catcall.env`，`Restart=always`，`RestartSec=3`。日志输出到 journald。

更多部署说明、HTTPS 和故障排查见 [deployment.md](deployment.md)。
