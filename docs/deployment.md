# 部署与运维

CatCall 的目标是「一台常开的 Linux 主机 + 一只蓝牙音箱」就能长期运行。下面以 Debian / Ubuntu 为主，其他发行版可按同样步骤手动安装。

## 一、环境要求

| 组件 | 要求 | 检查命令 |
|---|---|---|
| 操作系统 | Linux，x86_64 或 ARM64 | `uname -m` |
| Python | 3.10 及以上 | `python3 --version` |
| 音频服务 | PulseAudio 或 PipeWire 的 PulseAudio 兼容层 | `pactl info` |
| 音频工具 | `pactl`、`paplay` | `command -v pactl paplay` |
| 蓝牙 | BlueZ，推荐 `bluetoothctl` | `bluetoothctl --version` |
| 可选 | `ffmpeg`（音轨质检、TTS 转换）、Node.js（仅开发时检查 JS 语法） | `ffmpeg -version` |

播放命令必须连到**拥有音频会话的桌面用户**的 PulseAudio / PipeWire。常见有两种部署：

- **桌面用户直接运行**：在你的桌面会话里执行 `python app.py`，最简单。
- **root systemd 服务 + `CATCALL_AUDIO_USER`**：服务以 root 运行，通过 `sudo -n -u <用户名>` 切换音频身份。安装脚本采用这一方式。

## 二、推荐：安装脚本

```bash
git clone https://github.com/nanzhaogang/catcall.git
cd catcall
sudo bash scripts/install.sh
```

脚本默认把程序装到 `/opt/catcall`，会执行：

1. `apt-get` 安装 `python3-venv`、`pulseaudio-utils`、`bluez`、`ffmpeg` 等。
2. 复制应用、工具与文档，创建 `/opt/catcall/.venv`，安装 `requirements.txt` 与 `requirements-sounds.txt`。
3. 若 `/opt/catcall/data/config.json` 不存在：询问登录密码（至少 8 位），否则读取 `CATCALL_ADMIN_PASSWORD`。密码稍后以 PBKDF2-SHA256 写入配置，不写入环境文件。
4. 若声音目录为空：运行 `tools/generate_demo_sounds.py` 合成 14 条原创演示音轨并质检（ARM 板上大约 1–2 分钟）。
5. 写入 `/etc/catcall.env` 和 `/etc/systemd/system/catcall.service`，启用并重启 `catcall.service`。

**安装时指定音频用户与监听地址：**

```bash
sudo CATCALL_AUDIO_USER=your-user \
     CATCALL_HOST=127.0.0.1 \
     CATCALL_PORT=8077 \
     bash scripts/install.sh
```

终端无法交互时，也可以非交互安装：

```bash
sudo CATCALL_ADMIN_PASSWORD='a-long-and-unique-password' \
     CATCALL_AUDIO_USER=your-user bash scripts/install.sh
```

其他可选变量：

| 变量 | 默认 | 用途 |
|---|---|---|
| `CATCALL_INSTALL_DIR` | `/opt/catcall` | 更换安装目录 |
| `CATCALL_SKIP_PACKAGES=1` | `0` | 已自行装好系统包时跳过 apt |
| `CATCALL_SKIP_DEMO_SOUNDS=1` | `0` | 不生成演示声库（之后可手动生成） |
| `CATCALL_COOKIE_SECURE=1` | `0` | 通过 HTTPS 反代访问时设 1 |

> 重跑安装脚本只会更新程序文件，保留已有 `data/config.json` 和声音文件。更新后脚本会重启服务。

## 三、局域网或公网访问（HTTPS）

**默认的 `127.0.0.1:8077` 是刻意为之。** CatCall 有登录保护，但自身不结束 TLS；不要把明文端口直接映射到公网。推荐：

### 方案 A：SSH 隧道（个人 / 最安全 / 不暴露端口）

从你的电脑执行：

```bash
ssh -L 8077:127.0.0.1:8077 your-user@your-server
```

保持终端打开，然后浏览器打开 `http://127.0.0.1:8077`。适合只需要电脑访问的场景。

### 方案 B：Caddy 反向代理（手机 / 有公网域名）

1. 准备自己的域名，将 DNS 指向服务器（IPv6-only 也可以）。
2. 参考 [`deploy/Caddyfile.example`](../deploy/Caddyfile.example)：

   ```caddyfile
   cat.example.com {
       reverse_proxy 127.0.0.1:8077
       encode zstd gzip
   }
   ```

   `cat.example.com` 是占位符，请换成自己的域名，并确认 80/443 对签发证书可达。
3. 在 `/etc/catcall.env` 中设置 `CATCALL_COOKIE_SECURE=1`，然后：

   ```bash
   sudo systemctl restart catcall
   ```

4. 打开 `https://cat.example.com`。请勿把 Caddy 管理端口暴露到公网。

> **IPv6-only 域名的现实问题**：只有 AAAA 记录时，没有可用 IPv6 的网络（例如部分手机移动流量）会连接超时。请确保你的访问网络有 IPv6，或自行提供 IPv4 入口 / 受控 VPN。这与 CatCall 本身无关。

### 方案 C：同机 LAN 明文（仅限受信家庭网络）

如果确实要在局域网内用 `http://192.168.x.x:8077`，可在 `/etc/catcall.env` 里设 `CATCALL_HOST=0.0.0.0` 并重启服务。同一 Wi‑Fi 上的任何设备都能访问登录页；请确保路由器不会把它映射到公网，并使用强密码。能上 HTTPS 时优先 HTTPS。

## 四、蓝牙音箱配对

CatCall 不会自动发现新音箱；第一次需要手动用 BlueZ 配对。

```bash
bluetoothctl
[bluetooth]# power on
[bluetooth]# agent on
[bluetooth]# default-agent
[bluetooth]# scan on
```

找到音箱的 MAC（例如 `AA:BB:CC:DD:EE:FF`）后：

```text
[bluetooth]# pair AA:BB:CC:DD:EE:FF
[bluetooth]# trust AA:BB:CC:DD:EE:FF
[bluetooth]# connect AA:BB:CC:DD:EE:FF
```

- 若出现 `Confirm passkey <六位数字> (yes/no)`，输入 `yes` 再回车。
- 有的音箱是在 `connect` **期间**弹确认而不是 `pair` 时，保持交互终端并确认。
- 配对成功后检查：

  ```bash
  bluetoothctl info AA:BB:CC:DD:EE:FF | grep -E 'Paired:|Trusted:|Connected:'
  ```

  应看到 `Paired: yes`、`Trusted: yes`、`Connected: yes`。

音频服务以桌面用户运行。配对后若没有出现蓝牙 sink：

```bash
sudo -u your-user env XDG_RUNTIME_DIR=/run/user/$(id -u your-user) \
  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u your-user)/bus \
  systemctl --user restart pulseaudio.service

pactl list short sinks | grep bluez
```

出现 `bluez_sink.AA_BB_CC_DD_EE_FF.a2dp_sink` 后，在网页填入音箱 MAC，点“重连音箱”或“立即播放”。如果 PulseAudio 没有自动创建 sink，先确认桌面会话真的在运行（以该用户执行 `systemctl --user status pulseaudio.service` / `pipewire-pulse.service`）。

**没有蓝牙音箱**：网页 MAC 留空即可，默认使用系统当前音频输出。测试播放：

```bash
paplay /opt/catcall/sounds/bird_chirp_2.wav
```

若该命令有声音，但服务没声音，通常是服务的 `CATCALL_AUDIO_USER` 指向了没有音频会话的错误用户。

## 五、手动安装（不使用脚本时）

以 root 或 sudo 执行。把仓库放到任意目录，例如 `/opt/catcall-src`：

```bash
sudo install -d -m 755 /opt/catcall
sudo cp -a app.py requirements.txt requirements-sounds.txt tools docs deploy README.md LICENSE /opt/catcall/
cd /opt/catcall
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -r requirements-sounds.txt
```

初始化数据与演示声音（如直接用当前桌面用户运行，可不设置 `CATCALL_AUDIO_USER`）：

```bash
# 以拥有桌面音频会话的用户运行更简单
CATCALL_HOME=/opt/catcall CATCALL_ADMIN_PASSWORD='your-strong-password' \
  .venv/bin/python -c 'import app'   # 首次启动时写入哈希密码
.venv/bin/python tools/generate_demo_sounds.py /opt/catcall/sounds
.venv/bin/python tools/qa_sounds.py /opt/catcall/sounds
```

写入环境文件（不要写密码）：

```bash
sudo tee /etc/catcall.env >/dev/null <<'EOF'
CATCALL_HOME=/opt/catcall
CATCALL_AUDIO_USER=your-desktop-user
CATCALL_HOST=127.0.0.1
CATCALL_PORT=8077
CATCALL_COOKIE_SECURE=0
EOF
```

安装 systemd 服务：

```bash
sed 's|__APP_DIR__|/opt/catcall|g' /opt/catcall/deploy/catcall.service.in | sudo tee /etc/systemd/system/catcall.service
sudo systemctl daemon-reload
sudo systemctl enable --now catcall
sudo systemctl status catcall --no-pager
```

运行健康检查：

```bash
curl -fsS http://127.0.0.1:8077/healthz
# {"ok":true}
```

## 六、日常运维

```bash
systemctl status catcall
journalctl -u catcall -n 80 --no-pager -f
systemctl restart catcall
```

- **播放日志**：`/opt/catcall/data/play.log`，每行 `时间 | OK/ERR | 文件名 | 错误/手动停止`。网页只展示最近 30 条。
- **修改网页密码**：

  ```bash
  sudo CATCALL_HOME=/opt/catcall /opt/catcall/.venv/bin/python \
       /opt/catcall/tools/set_password.py
  sudo systemctl restart catcall
  ```

- **更新代码**：拉取新版本后重跑 `sudo bash scripts/install.sh`；或手动覆盖 `app.py`、`tools/`、`docs/` 后 `systemctl restart catcall`。`data/` 与 `sounds/` 不受覆盖。
- **备份**：至少备份 `/opt/catcall/data/config.json`、`/opt/catcall/data/secret` 和 `/opt/catcall/sounds/`。`secret` 用于签发登录 Cookie，泄露不会泄露密码，但应和配置一起当作敏感文件。
- **卸载**：`sudo systemctl disable --now catcall`，删除 `/etc/systemd/system/catcall.service`、`/etc/catcall.env` 和安装目录；如果你不再需要录音和配置，再删 `/opt/catcall`。

## 七、故障排查

| 现象 | 排查方向 |
|---|---|
| 网页能打开但登录一直失败 | 确认初始密码设置成功；用 `tools/set_password.py` 重置。检查配置中的 `password` 是 `pbkdf2_sha256$...` 而非空。 |
| 页面正常点击播放没声音 | 先以音频用户手动 `paplay /opt/catcall/sounds/bird_chirp_2.wav` 确认硬件/音量；再确认 `CATCALL_AUDIO_USER`。 |
| `bluetoothctl` 显示未连接 | 在桌面会话执行测试；重新进入音箱配对模式；确认 `Paired/Trusted/Connected`。 |
| 播放失败说未连接 | 检查 `bluetoothctl info <mac>`；有时断开后需重新 `connect`，应用也会先重试。 |
| PulseAudio 没有 `bluez_sink` | 确认音箱已 `Paired: yes`；以音频用户重启 `pulseaudio.service` 或 `pipewire-pulse.service`；通过 `pactl list short cards` 看 `bluez_card`。 |
| 手机在外网打不开 | 默认服务仅绑定本机；需 SSH 隧道 / HTTPS 反代。IPv6-only 域名在没有 IPv6 的移动网络会超时，改用有 IPv6 的网络或提供 IPv4/VPN。 |
| 长音轨播到 2 分钟就停 | 旧版 `paplay` 超时是 120 秒；当前已默认 600 秒。确认运行的是新版 `app.py` 并重启。 |
| 上传大文件失败 | 检查反向代理的 body 限制（如 Caddy 默认一般足够；Nginx 默认 `client_max_body_size 1m` 时需调大）。 |
| 改了 `.env` 没生效 | 重启 `catcall`；用 `systemctl show catcall -p EnvironmentFiles` 核对读的是 `/etc/catcall.env`。 |

更多问题请用 GitHub Issues 提问，并附上运行环境、复现步骤和相关日志（请先删去密码、域名、IP、MAC 地址等隐私）。
