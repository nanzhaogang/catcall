# Security Policy

## 支持的版本

| 版本 | 支持状态 |
|---|---|
| 1.0.x | ✅ 接受安全报告 |

## 报告漏洞

请**不要**在公开 Issue 中贴出可利用细节、密码、私人域名或音箱 MAC。  
GitHub 仓库公开后，请使用仓库页面的 **Security → Report a vulnerability** 私下联系维护者；如果该功能尚未启用，请先开一个不含利用细节的 Issue 说明情况。请附上受影响版本、最小复现和影响范围，我们会尽快确认并协调修复。

请勿在报告里包含真实的 `data/config.json`、`data/secret`、个人音频、域名、IP 或 MAC；需要示例时用 `example.com`、`AA:BB:CC:DD:EE:FF` 等占位值。

## 安全设计

- **默认本地监听**：`CATCALL_HOST=127.0.0.1`，不直接暴露到网络；内置服务不终结 TLS。
- **无默认密码**：首次启动需通过 `CATCALL_ADMIN_PASSWORD` 或交互输入设置至少 8 位密码；密码以 PBKDF2-HMAC-SHA256（210,000 次、随机盐）存储，比较使用 `hmac.compare_digest`。
- **会话**：`catcall_auth` Cookie 为 HttpOnly、SameSite=Lax、30 天；签名密钥存在 `data/secret`。在 HTTPS 反向代理后设置 `CATCALL_COOKIE_SECURE=1`。
- **API 默认认证**：除 `/healthz`、`/login`、`/logout` 外所有 JSON API 需要有效 Cookie。内置 Swagger/OpenAPI 页面关闭。
- **配置写入**：设置文件用同目录临时文件 + `os.replace` 原子写入，权限 `0600`。`secret` 文件权限为 `0600`。
- **XSS / 注入**：声音名、描述和上传名主要用 DOM `textContent` 渲染；上传文件名经过 basename 和白名单清洗。声音文件不会执行，只由 `paplay` 作为音频数据读取。
- **进程清理**：`paplay` 由独立进程组管理，停止与超时都发送组信号，避免残留进程。
- **无遥测**：应用不包含分析 SDK，不加载 CDN 资源，不在运行期调用外部服务。

## 部署者需要自己注意的事项

1. **必须使用 TLS 或 SSH 隧道**暴露管理界面；不要将明文 8077 映射到公网。
2. 在 HTTPS 反向代理后配置 `CATCALL_COOKIE_SECURE=1`，并限制管理入口可信来源。
3. 使用唯一、足够长的管理员密码；不要复用密码。共享主机时限制 `/opt/catcall/data` 的读权限。
4. 保持系统包、Python 依赖、浏览器与 BlueZ 更新；`pip-audit` / Dependabot 可帮助发现依赖问题。
5. 上传功能没有账号隔离；只把管理账号给可信使用者。对公网开放时，建议在反向代理加请求体大小限制和速率限制。
6. 本应用没有多因素认证、细粒度角色或审计日志，不适合暴露为公开多租户服务。
7. 定期备份 `data/` 与 `sounds/`；不要把备份或 `data/secret`、`play.log` 上传到公开仓库。
8. 音频运行用户（`CATCALL_AUDIO_USER`）应只拥有其真实的音量需求权限，不应与不受信任的本地用户共享会话密钥。

## 已知边界（非漏洞）

- 没有 TLS 时，登录密码在客户端到反向代理 / 本地回环之间由明文 HTTP 承载；请使用 HTTPS 或 SSH 隧道。
- 在 root 服务模式下为了切换音频用户会调用 `sudo -n -u <AUDIO_USER>`，这是部署者显式配置的；请确保该用户身份正确。
- `paplay` 的最大单次播放时间是 600 秒；更长文件被截断属于已知限制。
- 猫咪的行为健康不是安全边界，本项目不提供医疗建议。

## 隐私

本仓库不含真实域名、IP、蓝牙地址、密码、用户名、真实猫名、录音或运行日志。示例值均为通用占位符。声音生成与测试均在本地/隔离临时目录运行；可选 TTS 生成器需要显式手动运行并联网。
