<p align="center"><img src="assets/sunsee.png" width="80" alt="SUNSEE" /></p>

<h1 align="center">SUNSEE · 声息 4.0.0</h1>

<p align="center">按住说话，松开输入。语音在本机转写，会议结束后可用 AI 整理纪要。</p>

<p align="center">
  <a href="README.md">简体中文</a> · <a href="README_EN.md">English</a> · <a href="https://github.com/byzhique/SUNSEE/releases/tag/v4.0.0">更新日志</a> · <a href="https://github.com/byzhique/SUNSEE/issues">问题反馈</a>
</p>

<p align="center">
  <a href="https://github.com/byzhique/SUNSEE/releases/download/v4.0.0/SUNSEE-4.0.0-Windows-x64.zip"><strong>Windows x64 · 免安装下载</strong></a>　|　<a href="https://github.com/byzhique/SUNSEE/releases/download/v4.0.0/SUNSEE-4.0.0-macOS-beta.zip"><strong>macOS · 测试版下载</strong></a>
</p>

<p align="center"><img src="docs/v4-home.png" width="488" alt="SUNSEE 4.0 首页与语音输入演示" /></p>

## 第一次使用

1. **启动**。Windows 用户将压缩包完整解压到固定目录，双击 `SUNSEE.exe`。macOS 测试版用户解压后运行 `双击安装并启动_SUNSEE.command`，按提示授予麦克风和辅助功能权限。
2. **说一句话**。看到「语音输入已就绪」后，点进聊天框、邮件或文档。Windows 按住**鼠标中键**，MacBook 按住**右侧 Option（⌥）**。试着说「明天就是周五了哦」，松开后文字会出现在光标处。
3. **留在后台**。点「隐藏到托盘」后快捷键仍然有效。开启「开机后台静默启动」后，登录系统就能直接使用。要停止运行，在托盘菜单选择「退出 SUNSEE」。

## 4.0 的界面变化

- **首页直接显示就绪状态**。动画演示从按下滚轮、出现声波到文字上屏的过程。换了快捷键，首页提示也会跟着变。
- **三个页面共用玻璃背景和圆角**。切换页面时窗口一次调整到目标尺寸，再短暂淡入，减少文字反复换行造成的跳动。
- **窗口大小可以调整**。窄窗口下设置项上下排列，给长设备名留出空间。会议逐字稿和纪要在宽窗口并排显示，缩窄后改为上下阅读。

## 从逐字稿到会议纪要

进入「会议记录」并点击「开始记录」。SUNSEE 根据说话停顿自动分段，逐段保存到本机。开启「录电脑声音」可同时记录麦克风和电脑播放的声音，按来源标记为「我」和「对方」。Windows 使用 WASAPI，macOS 需要额外设置 BlackHole 2ch，详见下方说明。

配置 AI 后，点击「结束并出纪要」即可整理摘要、关键结论和待办事项。支持复制和导出 Markdown 或纯文本。下图用虚构会议展示逐字稿与纪要的对应关系。

<p align="center"><img src="docs/v4-meeting.png" width="1050" alt="SUNSEE 4.0 会议记录和 AI 纪要" /></p>

## 按自己的习惯输入

在「设置 → 通用与外观」中更换快捷键、指定麦克风，或选择标准标点、空格隔开和智能场景。常用人名、产品名可以加入「专属热词库」。

<p align="center"><img src="docs/v4-settings.png" width="900" alt="SUNSEE 4.0 通用与外观设置" /></p>

## 离线转写与可选 AI

发布包自带识别模型，基础语音转文字无需 API Key。如需整理口语或生成会议纪要，在「设置 → AI 改写大脑」配置模型。使用云端服务时，待处理的文字会发送给你选择的服务商。

例如，开启 AI 改写后，说「嗯，明天下午三点，不对，四点把初稿发给客户」，可以整理成「明天下午四点把初稿发给客户。」发送前请核对姓名和时间。

- **程序与数据分离**：个人密钥、专属热词库与历史会议存档均独立保存在你的本机系统目录（Windows: `%LOCALAPPDATA%\SUNSEE`；macOS: `~/Library/Application Support/SUNSEE`，旧版沿用 VOX-ShengXi）。

## 升级与下载校验

升级前先备份资料，并从托盘退出旧版。Windows 用户手动运行一次新版程序，可更新已启用的自启动路径。请从本仓库下载，将下面命令的结果与 [SHA256SUMS.txt](https://github.com/byzhique/SUNSEE/releases/download/v4.0.0/SHA256SUMS.txt) 对照。

## 校验下载文件（Windows PowerShell）

```powershell
Get-FileHash .\SUNSEE-4.0.0-Windows-x64.zip -Algorithm SHA256
```

将输出的哈希值与 Release 页面 `SHA256SUMS.txt` 中的对应行比对一致即可。

## 从源码运行与测试

安装 64 位 Python 3.12，在仓库根目录执行对应平台的命令。Windows 源码模式会把设置写回项目内的 config.yaml，提交前请检查个人密钥。

Windows PowerShell

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

macOS Terminal

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
~~~

在项目根目录创建 models 文件夹，将 [SenseVoice](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17.tar.bz2) 压缩包解压到其中，再把 [Silero VAD](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx) 放入同一目录。确认目录结构后运行测试和程序。

~~~text
models/
  silero_vad.onnx
  sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/
    model.int8.onnx
    tokens.txt
~~~

Windows PowerShell

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe main.py
~~~

macOS Terminal

~~~bash
python -m unittest discover -s tests
python main.py
~~~

Windows 通过 WASAPI 录电脑声音。macOS 需安装 BlackHole 2ch，在「音频 MIDI 设置」创建包含耳机或扬声器及 BlackHole 2ch 的多输出设备，将其设为系统输出。会议软件也需使用该输出。授权麦克风及辅助功能，重启 SUNSEE，选用实体麦克风并开启「录电脑声音」。先用一段已知音频确认「对方」转写正常。

## 开源协议

本项目基于 **[GNU GPL-3.0](LICENSE)** 协议开源。欢迎提 Issue 反馈问题或建议。

<details>
<summary>☕ 请我喝杯咖啡</summary>

如果声息帮你省下了一点时间，欢迎请我喝杯咖啡。给项目点一颗 Star 也是一份支持。谢谢你！

| 微信支付 | 支付宝 |
| :---: | :---: |
| <img src="docs/support-wechat.png" width="196" alt="微信支付" /> | <img src="docs/support-alipay.png" width="196" alt="支付宝" /> |

</details>
