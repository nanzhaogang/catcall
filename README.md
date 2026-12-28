<div align="center">

<img src="docs/assets/hero.svg" alt="CatCall — gentle sounds for indoor cats" width="100%">

### 一个控制蓝牙音箱的开源陪伴项目

**CatCall** 是一个可以完全自托管的「猫咪声音陪伴」服务。  
在设定的时段里，让它用家里的蓝牙音箱随机播放一段温柔的声音；想听时随时手动播放，想安静时一键停止。

[功能](#-为什么是-catcall) · [快速开始](#-快速开始) · [声音设计](#-声音库与设计依据) · [部署](#-部署与配置) · [贡献](#-参与贡献)

<br>

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-single%20service-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/License-MIT-f4b860?style=flat-square)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Linux%20%C2%B7%20systemd-4a90e2?style=flat-square&logo=linux&logoColor=white)](#-环境要求)
[![Tests](https://img.shields.io/badge/tests-pytest-5bbd72?style=flat-square&logo=pytest&logoColor=white)](tests/)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-ff69b4?style=flat-square)](CONTRIBUTING.md)

<sub>为爱猫的人而做 · 零遥测 · 无需 Node 构建 · 克隆后一条命令部署</sub>
</div>

---

<div align="center">
<video poster="https://cdn.jsdelivr.net/gh/nanzhaogang/catcall@main/docs/assets/promo-poster.jpg" controls muted playsinline width="100%">
  <source src="https://cdn.jsdelivr.net/gh/nanzhaogang/catcall@main/docs/assets/catcall-promo-16x9.mp4" type="video/mp4">
  <source src="docs/assets/catcall-promo-16x9.mp4" type="video/mp4">
</video>
<br>
<sub>CatCall 60 秒宣传片 · 1080p · 16:9 · 如果视频未自动播放，可 <a href="docs/assets/catcall-promo-16x9.mp4">点此打开 MP4</a></sub>
</div>

---

<div align="center">
<img src="docs/assets/ui-preview.png" alt="CatCall 手机优先控制台功能示意：自动模式、立即播放、一键停止、客厅音箱与声音库" width="88%">
<br>
<sub>控制台功能示意插画（与宣传片同风格）：自动模式、下次播放、即时音量、带描述的声音库与一键停止。</sub>
</div>

## ✨ 为什么是 CatCall

给猫放声音不难，难的是**不打扰、不重复、不吓到它**。

CatCall 不做 24 小时循环播放的噪音机。它把「声音陪伴」拆成一套克制的小工具：白天在设定时段内随机响一声；短促的鸟鸣、沙沙声引起好奇；几段长的呼噜、微雨和花园声用来安静休息；任何时候都可以停下。

| | 能力 | 说明 |
|---|---|---|
| 🕰️ | **定时 + 随机间隔** | 开始/结束时间、随机间隔 20–45 分钟可调；支持跨午夜时段；非播放时段也会告诉你下一次预计播放时间。 |
| ▶️ | **立即播放 / 一键停止** | 从下拉框或声音库逐条播放。停止按钮会立刻结束当前音频，手动和自动播放都能打断，停止后马上可重新播放。 |
| 🎚️ | **设置即生效** | 松开音量滑块立即应用到蓝牙 sink；时段、间隔修改后自动保存，没有“保存设置”按钮。 |
| 🎵 | **可读的声音库** | 文件、中文描述、时长、操作一目了然。支持上传自己的 WAV / MP3 / OGG / FLAC / M4A / AAC / Opus。 |
| 📚 | **开箱用 14 段原创音轨** | 4 条短提示音 + 10 条原创合成长/玩耍音轨，总时长约 19 分半；无外部录音素材、无版权采样。 |
| 🗣️ | **可选语音包** | 附带 `edge-tts` 工具，生成 6 条呼唤声，可用 `--cat-name` 自定义名字。 |
| 🔵 | **蓝牙自动重连** | 记录音箱 MAC；播放前检查连接、重试连接并用 `pactl` / `paplay` 输出到对应 sink。 |
| 📱 | **手机优先的控制台** | 单进程内嵌的响应式界面，深色主题、无需 Node、无需外部 CDN 或字体；登录保护、30 天会话。 |
| 🛡️ | **隐私与安全默认值** | 仅监听 `127.0.0.1`；无默认密码；PBKDF2-SHA256 哈希；随机会话密钥；无遥测、无运行期外联。 |
| 📦 | **一条命令部署** | `scripts/install.sh` 安装依赖、创建 venv、生成演示声音、建 systemd 服务并启动；还有 Caddy HTTPS 示例。 |
| 🧪 | **有测试的工程** | 认证、设置校验、调度、停止播放、进程组清理等 pytest 自动化；GitHub Actions CI。 |

> CatCall 不承诺“治愈”或“治疗”任何行为问题。它是一份温和的陪伴工具，是否喜欢要交给你的猫自己决定。

## 🚀 快速开始

### 环境要求

- Linux（Debian / Ubuntu 系可用自动安装脚本；其他发行版见[部署文档](docs/deployment.md)）
- Python **3.10+**、`systemd`、`ffmpeg`
- **PulseAudio** 或带 PulseAudio 兼容层的 PipeWire（提供 `pactl` / `paplay`）
- 一只可用的蓝牙 A2DP 音箱（或系统默认音频输出；蓝牙不是硬性要求）
- 一个登录在桌面音频会话中的普通用户（用它来运行 `pactl` / `paplay`）

> 仅支持 Linux 音频栈。macOS / Windows 不是测试目标；但你可以在任意系统上运行前端界面与单元测试。

### 安装（推荐）

```bash
git clone https://github.com/nanzhaogang/catcall.git
cd catcall

# 需要 sudo；会自动安装所需系统包
sudo bash scripts/install.sh
```

安装脚本会：

1. 安装 `python3-venv`、`pulseaudio-utils`、`bluez`、`ffmpeg` 等系统依赖
2. 把程序放到 `/opt/catcall`，创建独立 Python 虚拟环境
3. 询问并生成**加盐哈希**的管理员密码
4. 现场合成 14 条原创演示音轨（ARM 板约 1–2 分钟）并做响度检查
5. 写入 `/etc/catcall.env`、安装并启动 `catcall.service`

安装完后，服务**默认只监听服务器本机** `127.0.0.1:8077`。最安全的访问方式是 SSH 隧道：

```bash
# 在你自己电脑上执行；把 user、server 换成你的
ssh -L 8077:127.0.0.1:8077 user@server
```

然后在本机浏览器打开 **http://127.0.0.1:8077**。

想直接从手机 / 局域网访问？给 `127.0.0.1:8077` 套一层 HTTPS 反向代理即可，仓库提供 [Caddy 示例](deploy/Caddyfile.example) 和[详细说明](docs/deployment.md#三局域网或公网访问https)。

### 想先在本机玩一玩？

在 Linux 桌面上以**当前登录用户**运行（不需要 root）：

```bash
cd catcall
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-sounds.txt

# 首次启动的初始密码；只在配置生成时读取一次，配置文件里保存的是哈希
export CATCALL_ADMIN_PASSWORD='choose-a-strong-password'
python tools/generate_demo_sounds.py
python app.py
```

打开 **http://127.0.0.1:8077**，用密码 `choose-a-strong-password` 登录。  
想让呼唤声带上你家小猫的名字？`python tools/generate_voice_pack.py --cat-name 你的猫名`（需 `pip install edge-tts` + 网络）。

### 接上蓝牙音箱

1. 把音箱进入蓝牙配对模式，在主机上用 `bluetoothctl` 配对并信任（具体命令和“确认 passkey”注意事项见[部署文档](docs/deployment.md#四蓝牙音箱配对)）。
2. 确认 PulseAudio 里出现 `bluez_...a2dp_sink`。
3. 在 CatCall 网页「蓝牙音箱 MAC」填入音箱地址，点保存；再点“重连音箱”或直接“立即播放”。

没有蓝牙音箱也能用：留空 MAC 就会使用当前系统默认音频输出。

## 🐾 它长什么样

控制台采用**单进程、服务端渲染的轻量方案**：FastAPI 同时提供 API 和 HTML/CSS/JS，没有构建步骤，没有前端依赖树，也不需要外部字体或 CDN。手机浏览器可以直接使用。

```mermaid
flowchart LR
    subgraph Home["你的家 / 自托管"]
        B["手机或电脑浏览器"] -->|HTTPS 反向代理或 SSH 隧道| A["CatCall  /  FastAPI"]
        A --- UI["响应式控制台"]
        A --- S["随机调度器"]
        A --- P["播放控制器"]
        S --> P
        P -->|paplay / pactl| PA["PulseAudio 或 PipeWire"]
        PA --> BT["蓝牙 A2DP 音箱"]
        A --- F["config.json / play.log"]
        A --- L["sounds/ 声音库"]
    end
```

自动模式的状态机非常小：时段内安排下一次播放 → 到点尝试播放 → 播完或失败后重新随机安排 → 时段外给出下一场开场后的预计时间。调度器与播放控制器是两个独立组件；播放中按停止会终止独立的 `paplay` 进程组并释放状态，自动模式本身不会被关闭。

更多设计细节见 **[docs/architecture.md](docs/architecture.md)**。

## 🎧 声音库与设计依据

CatCall 的默认 14 条音轨由仓库里的脚本即时合成，不随 Git 提交大体积音频文件。它们围绕三个原则设计：

1. **用猫感兴趣的声学线索**：高频、细小、带停顿的鸟鸣、窸窣和吱声接近猎物线索；2015 年一项猫专属音乐研究发现，按猫的发声频率与节奏设计的声音能引起更多靠近和探究（Snowdon 等，*Applied Animal Behaviour Science*）。
2. **张弛有度**：短的玩耍提示（0:55–1:25）之后，是 2:30–3:30 的呼噜、细雨、鸟鸣和虫鸣长音景，节奏和密度都更低。
3. **不突然吓到猫**：避免爆响、低频撞击和凄厉叫声；长音轨有 1–4 秒淡入淡出；玩耍音有自然停顿与较慢起音。新音轨响度约 −22.4 至 −24.7 LUFS，真实峰值不超过 −6 dBFS，并由 `tools/qa_sounds.py` 校验。

<details>
<summary><b>展开查看 14 条演示音轨</b></summary>

| 类别 | 音轨 | 时长 | 适合什么时候 |
|---|---|---:|---|
| 短提示 | 鸟叫 · 短促叽喳 | 0:02 | 想快速吸引注意 |
| 短提示 | 鸟叫 · 连续快鸣 | 0:01 | 好奇抬头找声音 |
| 短提示 | 老鼠吱吱声 | 0:01 | 短促追踪线索 |
| 短提示 | 塑料袋沙沙声 | 0:02 | 熟悉、能引起兴趣的玩耍声 |
| 放松长轨 | 呼噜暖阳 | 3:20 | 趴卧休息、安静陪伴 |
| 放松长轨 | 呼噜微雨 | 3:30 | 低缓呼噜 + 细雨，休息时分 |
| 放松长轨 | 晨间花园 | 3:00 | 忽远忽近的鸟鸣与微风 |
| 放松长轨 | 夏夜虫鸣 | 2:30 | 观察、发呆 |
| 观察 | 窗边鸟语 | 1:25 | 短促清脆、停顿自然的鸟鸣 |
| 玩耍 / 捕猎 | 落叶小鼠 | 1:10 | 落叶沙沙 + 很轻的吱声 |
| 玩耍 / 捕猎 | 纸团沙沙 | 1:20 | 间断的纸声，适合扑玩 |
| 玩耍 / 捕猎 | 羽毛轻颤 | 1:00 | 忽快忽慢的扑动 |
| 玩耍 / 捕猎 | 铃铛滚球 | 1:15 | 小铃铛轻轻滚动 |
| 玩耍 / 捕猎 | 零食罐轻摇 | 0:55 | 圆润的颗粒轻碰 |

</details>

**重要：默认包里不包含任何人声语音，也不含任何个人录音。** 需要语音时运行可选工具，使用通用称呼（默认“小猫”）或你自己的猫名重新生成。上传与录制的声音永远留在你的服务器上。

<details>
<summary><b>让声音真正好用的 4 个建议</b></summary>

- **先小声试**：第一次先调低音量，和猫同屋观察；压耳、躲藏、炸毛就停。
- **捕猎声配合玩具**：只听到猎物却永远抓不到，可能让猫受挫；给它一个逗猫棒或纸团完成“追踪 → 扑到”。
- **不要 24 小时轰炸**：播放时段和间隔是设计给陪伴用的，不是背景噪音机。长时间无人看管时建议保持 20 分钟以上间隔。
- **个体差异很大**：年龄、听力、过去经历都会影响反应。呼噜或雨声不是“保证放松”的处方，也请留意猫自己的选择。

</details>

研究来源、设计取舍和所有 14 条音轨的质检数据：[**docs/sound-guide.md**](docs/sound-guide.md)。

## 🧰 部署与配置

### 常用环境变量

所有路径、运行身份和监听地址都可以配置，**源码内不写死任何域名、IP、蓝牙 MAC 或用户名**。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `CATCALL_HOME` | `app.py` 所在目录 | 数据、声音和配置的根目录 |
| `CATCALL_DATA_DIR` | `$CATCALL_HOME/data` | `config.json`、`secret`、`play.log` |
| `CATCALL_SOUNDS_DIR` | `$CATCALL_HOME/sounds` | 可播放的声音文件 |
| `CATCALL_AUDIO_USER` | 当前进程用户 | 通过 `sudo -n -u` 以桌面登录用户身份运行 `pactl` / `paplay`；适合 root 服务 |
| `CATCALL_HOST` / `CATCALL_PORT` | `127.0.0.1` / `8077` | uvicorn 监听地址；默认不暴露到公网 |
| `CATCALL_COOKIE_SECURE` | `0` | 在 HTTPS 反向代理后设为 `1`，登录 Cookie 仅走 HTTPS |
| `CATCALL_ADMIN_PASSWORD` | 无 | **仅首次启动**：未设密码时读入并转成 PBKDF2 哈希，不留在环境里 |

配置文件字段、API 列表、systemd 运维、反向代理和常见故障排查见 **[docs/deployment.md](docs/deployment.md)** 与 **[docs/configuration.md](docs/configuration.md)**。

### 安全提醒

- 不要把 `8077` 直接裸露到公网：CatCall 自带密码登录，但没有 TLS，也没有多因素认证。
- 推荐使用 **SSH 隧道**（单用户使用）或 **HTTPS 反向代理**（手机 / 多设备使用），并在代理后设置 `CATCALL_COOKIE_SECURE=1`。
- 仓库不包含任何真实配置、密钥、个人域名、IP、蓝牙地址或录音。`data/`、`sounds/`、`secret` 被 [`.gitignore`](.gitignore) 忽略。
- 漏洞报告方式见 [SECURITY.md](SECURITY.md)。

## 🤝 参与贡献

CatCall 是一个欢迎新贡献者的小项目。无论你会写 Python、前端、音频 DSP，还是只想改进中文/English 文案，都很欢迎：

- 🐛 **报告 Bug**：用 [Bug 模板](.github/ISSUE_TEMPLATE/bug_report.yml)，附上复现步骤、系统环境、相关日志（记得删掉密码和音箱 MAC）。
- 💡 **提功能建议**：用 [Feature 模板](.github/ISSUE_TEMPLATE/feature_request.yml)，讲清使用场景比只给方案更有帮助。
- 🔧 **提交代码**：先读 [CONTRIBUTING.md](CONTRIBUTING.md)，小步提交、带测试、`pytest` 全绿即可。
- 🎨 **改进声音 / 翻译**：音轨脚本在 [`tools/`](tools/)，所有新声音请保持来源清晰、无版权问题，并遵守“温和不惊吓”的设计原则。
- ⭐ **点一个 Star**：如果 CatCall 让你家的小猫多了点乐趣，Star 是对这个小项目最直接的鼓励，也能让更多养猫的开发者看到它。

**适合第一次贡献的方向：** 增加 `deployment` 的 Docker Compose 示例（PulseAudio socket 透传）、接入 Home Assistant / MQTT、支持 weekday 排程、把 UI 翻译成英文、为更多音频后端抽象适配层。欢迎在 Issue 里先聊聊再动手。

### 本地开发与测试

```bash
pip install -r requirements-dev.txt
pytest                    # 11+ tests；有 Node 时会额外检查页面 JS 语法
python tools/qa_sounds.py sounds/     # 对生成的演示音轨做格式、时长、响度检查
```

第一次运行测试前如果没有 `sounds/`，`pytest` 不依赖音频文件；测试用临时 `CATCALL_HOME`，不会动你的真实数据。更详细的开发环境说明见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 🙏 设计参考与致谢

- Cornell Feline Health Center — [猫的听觉与耳科健康](https://www.vet.cornell.edu/departments-centers-and-institutes/cornell-feline-health-center/health-information/feline-health-topics/feline-ear-disorders)
- Snowdon, Teie & Savage (2015), [Cats prefer species-appropriate music](https://www.sciencedirect.com/science/article/abs/pii/S016815911500060X), *Applied Animal Behaviour Science*
- AAHA — [Noise aversion in pets](https://www.aaha.org/resources/safe-and-sound-noise-aversion-in-pets/)
- RSPCA ACT — [A guide to interactive string toy play](https://www.rspcansw.org.au/wp-content/uploads/2026/01/RSPCA25_0822-Feline-Handouts_Guide-to-Interactive-String-Toy-Play_Final-2.pdf)
- 感谢所有愿意把时间花在让家养动物生活更丰富的人，以及每一个提交 Issue / PR / Star 的贡献者。

以上研究帮助我们决定“尝试什么声音、避免什么声音”，不代表 CatCall 有兽医或行为治疗资质。

## 📄 License

[MIT](LICENSE) © 2026 CatCall contributors

<div align="center">
<br>

**给每一只小猫，也给你。** 🐱

<sub>如果你也在家里为猫写过一小段代码，这个故事大概会很合你胃口。</sub>
</div>
