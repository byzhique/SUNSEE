<p align="center">
  <img src="assets/sunsee.png" width="96" alt="SUNSEE Logo" />
</p>

<h1 align="center">SUNSEE · 声息</h1>

<p align="center">
  免费开源的桌面端离线 AI 语音输入 & 双路会议纪要工具（Windows / macOS）
</p>

<p align="center">
  <a href="README.md"><strong>简体中文</strong></a> · <a href="README_EN.md">English</a> · <a href="https://github.com/byzhique/SUNSEE/releases">下载最新版本 (Releases)</a> · <a href="https://github.com/byzhique/SUNSEE/issues">问题反馈</a>
</p>

<p align="center">
  <img src="docs/quote_wave.gif" width="340" alt="SUNSEE 双引号声波胶囊动效" />
</p>

---

> [!IMPORTANT]
> **官方下载与安全校验**：请仅从本仓库的 [GitHub Releases](https://github.com/byzhique/SUNSEE/releases) 下载安装包，警惕第三方不明站点。由于本项目暂未购买商业代码签名证书，Windows 首次运行时可能弹出 SmartScreen 提示，点击「更多信息 → 仍要运行」即可。下载后可用同版本提供的 **`SHA256SUMS.txt`** 核对文件完整性。

## 两个核心功能

### 1. 任意软件按住说话，松手秒上屏
- 点进微信、文档、邮件或任意输入框，按住 **右 Option（⌥，macOS）或鼠标中键（Windows）**（可在设置改成任意键或鼠标侧键）直接开口说话，松手文字直接输入到光标处。
- 说话时光标上方会浮出轻量毛玻璃微条：**不抢窗口焦点、不污染剪贴板**。
- **默认纯本地离线转写**（基于 SenseVoice-Small int8，CPU 运行、**0 显存占用**）。
- **可选 AI 整理**：接入自己的云端 API（DeepSeek / 通义千问 / 智谱 / 硅基流动 / Gemini / OpenAI）或本地 Ollama，自动剔除口水词、折叠中途改口，并支持**标准标点**与**空格隔开**两种习惯：
  - *原话*：`呃那个明天下午三点…哦不对四点吧，跟客户核对一下报价单，顺便把测试包发群里。`
  - *输出*：`明天下午四点跟客户核对报价单，并把测试包发到群里。`

### 2. 线上会议双路内录 & AI 自动纪要
- 戴耳机开腾讯会议、飞书或微信语音时，打开「**录电脑声音**」即可同时录下你的麦克风和对方的声音，并自动标注 **「我」 / 「对方」**。
- 基于 **Silero VAD 按说话停顿（气口）自然断句**，避免机械按秒硬切劈断句子。
- 每说一句自动保存在本机，关窗口不丢失；会议结束一键生成排版干净的**会议摘要、关键结论与待办事项**，支持复制或导出 `.md / .txt`。

<p align="center">
  <img src="docs/meeting_preview.png" width="820" alt="SUNSEE 会议记录工作台" />
</p>

## 3 步快速上手

1. **下载解压**
   - **Windows**：前往 [Releases](https://github.com/byzhique/SUNSEE/releases) 下载免安装 `.zip`，解压后双击 `SUNSEE.exe` 即可使用（可在「设置 → 通用与外观」一键发送桌面快捷方式）。
   - **macOS**：下载内测 `.zip`，双击包内安装脚本自动部署至「应用程序」，并按系统提示授予「麦克风」与「辅助功能」权限。
2. **开始说话**
   - 先点进任意输入框，MacBook 上按住空格键右侧的 **Option（⌥）**，Windows 上按住 **鼠标中键** 说话，松开自动上屏。
3. **按需接入 AI 密钥**
   - 默认离线免费转文字；如需 AI 去废话改顺逻辑与生成会议纪要，打开右上角 `⚙ 设置 → AI 改写大脑` 填入你自己的 API Key 即可。

## 后台语音输入

启动后即可在输入框按住快捷键说话。首次打开可选择登录后静默启动，也可在「设置 → 通用与外观」中调整。点击 × 默认隐藏到托盘，快捷键继续生效。点击托盘图标可打开首页，使用托盘菜单「退出 SUNSEE」可停止运行。Windows 免安装版请先解压到固定位置，升级后手动打开新版一次以更新已有的自启动路径。

## 隐私与数据安全

- **不内置任何开发者或赞助密钥**，未填写个人 Key 时软件绝不发起任何联网请求。
- **程序与数据分离**：个人密钥、专属热词库与历史会议存档均独立保存在你的本机系统目录（Windows: `%LOCALAPPDATA%\SUNSEE`；macOS: `~/Library/Application Support/SUNSEE`，旧版沿用 VOX-ShengXi），后续升级新版本直接替换程序文件夹，配置与记录永不丢失。
- **防掉线与高权限兼容**：支持手动选择麦克风及拔插/睡眠唤醒自动重连；遇到管理员权限窗口时自动将识别文字复制进剪贴板兜底，并支持一键提权重启。

## 校验下载文件（Windows PowerShell）

```powershell
Get-FileHash .\SUNSEE-3.0.2-Windows-x64.zip -Algorithm SHA256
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
