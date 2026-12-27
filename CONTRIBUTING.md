# 参与贡献

谢谢你愿意让 CatCall 更好。无论是修一个错字、报告问题、改一行前端、还是贡献一段新的合成音轨，都非常欢迎。

## 开始之前

- 先在 Issues 里搜索是否已有相同问题；新的 Bug 请用 Bug 模板并附可复现步骤。
- 大功能（例如新音频后端、Docker 部署、MQTT 集成）建议先开 Issue 对齐设计，再开始写代码。
- 参与即表示同意遵守我们的 [行为准则](CODE_OF_CONDUCT.md)。请保持友善、对事不对人。

## 本地开发

项目是一个 Python FastAPI 单服务，无需 npm 构建：

```bash
git clone https://github.com/nanzhaogang/catcall.git
cd catcall
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt

# 需要一个 Linux 桌面音频环境才可实际出声；单元测试与音频输出无关
pytest
```

- `pytest` 会使用临时 `CATCALL_HOME`，不会动真实 `data/`。
- 测试里声音播放被 mock；不会占用你的音箱或真实蓝牙设备。
- 生成演示声音需要额外安装 `requirements-sounds.txt`；运行约 1–2 分钟：

  ```bash
  pip install -r requirements-sounds.txt
  python tools/generate_demo_sounds.py
  python tools/qa_sounds.py
  ```

- 页面 JavaScript 没有构建步骤；有 Node.js 时 `pytest` 会自动运行 `node --check`，没有就跳过。
- 想在本机运行完整应用：

  ```bash
  export CATCALL_ADMIN_PASSWORD='choose-a-strong-password'
  python app.py
  ```

  首次运行后会在仓库根部创建被忽略的 `data/` 与 `sounds/`。请确认 `.gitignore` 生效，不要把个人数据提交进去。

## 代码风格

- 目标是清晰、可读、便于新人理解的 Python；函数小而聚焦，复杂逻辑写一句注释说明*为什么*。
- Python 3.10+，4 空格缩进，行宽约 120；遵循现有文件风格，不强制引入大型框架/构建链。
- 前端在 `APP_PAGE` 内：不引入外部 CDN、不把用户输入直接拼进 `innerHTML` 或内联事件属性；新按钮需要可访问文本，移动端先可用。
- 不提交个人配置：域名、IP、MAC、密码、真实用户名、猫名或录音都不要出现在示例中。

## 提交 Pull Request

1. Fork 仓库，从主分支开一个聚焦的分支（如 `feat/weekday-schedule` 或 `fix/sink-reconnect`）。
2. 小步提交；commit 信息说明“做了什么、为什么”。
3. 新功能配测试；Bug 修复最好先写一个能复现失败的测试。`pytest` 全绿。
4. 更新相关文档（README、`docs/`、CHANGELOG.md 的 Unreleased 区）。
5. 在 PR 中说明验证方式、可能的影响范围、是否影响音频安全/隐私。
6. 有 PR 模板 checklist 请勾选，截图/日志请打码。

### 贡献新的声音

- 推荐合成或 Public Domain / CC0 / 允许再分发的素材；在 PR 写明来源与许可证。
- 不要直接提交大音轨；修改 `tools/generate_demo_sounds.py`（或新的生成器）并生成到本地测试，让安装脚本负责生成。
- 保持响度温和、无爆响、无削波；运行 `python tools/qa_sounds.py` 并更新 `docs/sound-guide.md` 的测量表。
- 描述写“声音用途”而不是“治疗功效”；不提交有版权/隐私风险的录音。

### 贡献翻译 / README

- 中文与英文都欢迎；修改文案时请保持功能描述准确（尤其“不保证每只猫都喜欢”的边界）。
- README 和配图不能包含用户真实域名、MAC、设备截图凭据或真实猫名。

## 开发环境的停止/重播测试

`tests/test_player.py` 用一个模拟的 `paplay` 验证：

- 独立进程组可被终止；
- 播放中 `/api/stop` 释放 busy 并记录“手动停止”；
- 停止后立即的新播放请求能正常工作；
- 播放中第二个请求返回 `busy`，不会叠音。

涉及真实 PulseAudio/蓝牙的修改，需要你至少在一种真实 Linux 音频环境做一次冒烟验证，并在 PR 写明环境特点（无需暴露设备地址）。

## 贡献者

感谢所有提交代码、报告问题、改进声音设计或帮助翻译的人。你的名字会出现在 GitHub 的 Contributors 页面；特别重要的改动可补充到 CHANGELOG。
