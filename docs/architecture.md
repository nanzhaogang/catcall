# 架构与代码地图

CatCall 刻意保持为**一个 Python 进程、一份后端文件、无前端构建工具**。这让部署在一台单板电脑上很轻，也方便第一次阅读源码的贡献者迅速找到入口。

## 运行时组件

| 文件 / 区域 | 职责 |
|---|---|
| `app.py` — 顶部 | 环境变量、目录、默认配置、声音描述、线程锁与播放状态 |
| `_audio_cmd_prefix`, `pactl`, `paplay` | Linux 音频适配层：按当前用户或 `CATCALL_AUDIO_USER` 组装命令；`paplay` 使用独立进程组以便立即停止 |
| `do_play`, `play_async`, `stop_playback` | 单实例播放控制器；蓝牙连接检查、音量、播放、日志、取消与 busy 状态 |
| `hhmm_to_min`, `in_window`, `pick_interval` | 判断时段、随机间隔；支持跨午夜 |
| `next_window_start_epoch`, `ensure_next_play`, `reschedule_next`, `scheduler_loop` | 下一次播放的时间计算与 5 秒周期调度线程 |
| `LOGIN_PAGE`, `APP_PAGE` | 内嵌的响应式 HTML/CSS/JS；无外部 CDN、字体、分析或前端依赖 |
| `api_status`, `api_toggle`, `api_settings`, `api_play`, `api_stop`, `api_reconnect`, `api_sounds`, `api_logs` | FastAPI JSON 接口 |
| `hash_password`, `verify_password` | PBKDF2-HMAC-SHA256（210,000 次迭代、随机 128-bit salt、常量时间比较） |
| `load_cfg`, `save_cfg`, `_bootstrap_admin_password` | 持久化配置、原子替换、首次密码初始化与旧明文迁移 |
| `lifespan` | 启动调度线程；运行于 uvicorn 生命周期内 |
| `tools/generate_demo_sounds.py` | 纯 NumPy/SciPy 的 14 条原创演示声音合成器 |
| `tools/qa_sounds.py` | ffmpeg EBU R128 综合响度、真实峰值、格式/时长/削波校验 |
| `tools/generate_voice_pack.py` | 可选：edge-tts 生成 6 条呼唤声 |

## 自动调度的数据流

```mermaid
sequenceDiagram
    participant S as scheduler_loop (5s tick)
    participant C as config / state
    participant P as player
    participant A as PulseAudio → 蓝牙音箱
    loop 每 5 秒
        S->>C: enabled? 现在在窗口内吗?
        alt 关闭
            S->>C: next_play = 0
        else 开启且在窗口内
            alt 已到 next_play
                S->>P: play_async()
                P->>A: pactl / paplay
                S->>C: next_play = now + random(lo, hi)
            else 尚未安排
                S->>C: next_play = now + random(lo, hi)
            end
        else 开启且不在窗口内
            S->>C: 下一场 start + random → next_play
        end
    end
```

`POST /api/play` 和 `/api/stop` 不经过调度线程，但共享同一把 `_play_lock`。手动播放时调度器若恰好到点会看到 busy 并跳过本次；不会叠音。停止自动触发的播放不会更改 `enabled`，下一次预约已在开始播放时排好。

## 停止播放为什么是即时的

`paplay` 通过 `subprocess.Popen(..., start_new_session=True)` 启动，`sudo`、子进程和 `paplay` 位于独立进程组。`POST /api/stop`：

1. 设置 `_play_cancel`，让播放线程在蓝牙连接等准备阶段也放弃继续；
2. 向 `_play_proc.pid` 对应进程组发送 `SIGTERM`（等同终止整个 `sudo → paplay` 链）；
3. 最多等 0.8 秒仍未退出则发 `SIGKILL`；
4. 等待播放线程释放 `_play_busy`（通常约 0.03 秒）再返回。

播放线程无论成功、异常、超时还是取消，都在 `finally` 清掉 `_playing_name` 与 `_play_busy`。下一次 `/api/play` 会清除上一次的取消标记，所以停止后可以立即重播。

**隐藏的坑**：旧版本用 `subprocess.run(..., timeout=120)` 播放，3 分钟长音轨会在第 2 分钟被截断。现在 `paplay` 默认超时为 600 秒，并同样通过进程组清理超时的子进程。

## 线程、锁与状态

- `_lock`：只保护配置写入（临时文件 + `os.replace` 原子替换）。
- `_play_lock`：保护 `_play_busy`、`_playing_name`、`_play_proc`、取消状态检查。
- `_play_cancel`：`threading.Event`，停止请求的信号。
- `_state['next_play']`：调度器的内存预约，不持久化。
- 全局状态是这一版单进程设计的权衡；测试使用隔离的临时 `CATCALL_HOME` 和独立 fixture 重置状态。若未来要支持多 worker / 多实例，应升级为外部队列或数据库。

## 时间与随机

- 服务器**本地时间** `datetime.now()` / `time.time()` 用于人类可读的时段；部署时确保系统时区正确（例如 `timedatectl`）。
- `in_window`：普通时段 `a <= n < b`；跨午夜时段 `n >= a or n < b`，其中 `n` 是一天中的分钟数。
- `next_window_start_epoch`：从今天/明天/后天中找第一个严格晚于现在的 `start`，转 local epoch。
- 每次重排都调用 `pick_interval()` 重新抽随机值，没有固定的轮换表；新音轨进入 `sounds/` 后自动被随机抽到。
- 预约只在内存中，重启后会重新随机，避免服务重启后马上播放，也让每次重启后计划保持自然。

## 认证与隐私边界

```mermaid
flowchart TD
    B[Browser] -->|POST /login password| L[verify_password]
    L -->|PBKDF2 hash matches| C[catcall_auth Cookie<br/>HMAC-SHA256 of SECRET]
    C --> A[API / UI authenticated]
    L -->|wrong| R[401]
    subgraph Local only
      CFG[data/config.json 0600]
      SEC[data/secret 0600]
      LOG[data/play.log]
      SND[sounds/]
    end
```

- 没有默认密码或硬编码凭据；首次密码由部署者设置，仅存哈希。环境变量 `CATCALL_ADMIN_PASSWORD` 只在 bootstrap 读取一次并从环境中删除。
- Cookie 签名密钥由 64 位十六进制随机数生成在 `data/secret`，默认 HttpOnly、SameSite=Lax、30 天；设置 `CATCALL_COOKIE_SECURE=1` 后可开启 Secure。
- 默认只绑定 `127.0.0.1`；没有内置 TLS，部署文档推荐 SSH 隧道或 HTTPS 反向代理。
- 没有账号、第三方分析、CDN 请求、遥测或云端存储。运行时不调用外部网络；唯一的可选外部网络行为是**手动运行** `tools/generate_voice_pack.py` 时访问 `edge-tts`。
- 上传音频保存在本地 `sounds/`；网页用 `textContent` 和 `createElement` 渲染文件名/描述，避免把上传名直接拼进 HTML 或 `onclick`，减少 XSS 风险。
- FastAPI 自动生成的 `/docs`、`/redoc`、`/openapi.json` 已关闭，只暴露产品需要的路由和 `/healthz`。

## 前端

- 页面 CSS/JS 全在 `APP_PAGE`，移动优先，支持 `prefers` 无关的深色主题；无需 npm。
- 状态每 5 秒刷新；`playing` / `playing_sound` 驱动“正在播放”、停止按钮的启用/禁用。
- 设置表单不使用“保存”按钮：`change` 事件把改动加入串行 Promise 队列逐条 POST，避免快速拖动音量造成响应乱序。
- 时间显示会区分今天 / 明天 / 具体日期；因此夜间看到的“下次播放”是下一场开场后的时间，而不是一直转“计算中…”。
- 声音库用 DOM API 构建：文件名、描述、播放按钮三列。上传后刷新列表与顶部下拉框。

## 扩展指南

| 想做的事 | 建议落点 |
|---|---|
| 加新的声音 | 放进 `CATCALL_SOUNDS_DIR` 并在 `SOUND_DESC` 增补描述；或写一个生成器脚本 |
| 支持更多音频后端（ALSA、MPV、HomePod） | 抽象 `do_play` 里的音频适配层，提供统一 `play(path, sink, volume)` / `stop()` 接口 |
| 星期排程 / 多个时段 | 扩展 `in_window` 与 `next_window_start_epoch`，保持纯函数，补充时区/跨午夜测试 |
| MQTT / Home Assistant | 在 `play_async`, `stop_playback`, `reschedule_next` 周围新增事件适配器，不直接改 UI 内部状态 |
| 英文 / 其他语言 | 先把提示文案从 `APP_PAGE` 抽成字典，再替换前端文本；测试需覆盖关键控件 |

运行 `pytest` 查看当前行为契约。提交 PR 时请保持改动聚焦并更新文档/测试。
