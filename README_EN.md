<p align="center">
  <img src="assets/sunsee.png" width="96" alt="SUNSEE Logo" />
</p>

<h1 align="center">SUNSEE</h1>

<p align="center">
  Free, open-source, local-first desktop AI voice dictation & dual-channel meeting notes (Windows / macOS).
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <a href="README_EN.md"><strong>English</strong></a> · <a href="https://github.com/byzhique/SUNSEE/releases">Download (Releases)</a> · <a href="https://github.com/byzhique/SUNSEE/issues">Issues</a>
</p>

<p align="center">
  <img src="docs/quote_wave.gif" width="340" alt="SUNSEE quote waveform capsule" />
</p>

---

> [!IMPORTANT]
> **Official Downloads & Integrity Verification**: Download binaries exclusively from [GitHub Releases](https://github.com/byzhique/SUNSEE/releases). Because builds are currently unsigned, Windows SmartScreen may show a warning on first launch ("More info → Run anyway"). Always verify your download against the matching **`SHA256SUMS.txt`** attached to each release.

## Two Core Features

### 1. Push-to-Talk Voice Dictation Anywhere
- Click into any text field and hold the **Middle Mouse Button** (fully customizable in Settings). Release to inject text directly at your cursor.
- A lightweight translucent capsule floats right above your cursor: **never steals focus and never overwrites your clipboard**.
- **Offline speech recognition by default** (powered by SenseVoice-Small int8 on CPU, **0 GPU VRAM**).
- **Optional AI refinement**: bring your own API key (DeepSeek, Qwen, GLM, SiliconFlow, Gemini, OpenAI) or local Ollama to remove filler words and fold mid-sentence self-corrections.

### 2. Dual-Channel Meeting Recorder & AI Minutes
- On Windows, toggle **System Audio Loopback** to capture both your microphone and remote participants in online calls (even with headphones on), automatically labeled **Me / Other**.
- Uses **Silero VAD pause detection** so sentences stay intact instead of being chopped mid-word.
- Every transcript and generated summary is auto-saved locally and exportable as `.md` / `.txt`.

<p align="center">
  <img src="docs/meeting_preview.png" width="820" alt="SUNSEE Meeting Workspace" />
</p>

## Quick Start

1. Download the archive from [Releases](https://github.com/byzhique/SUNSEE/releases) (Windows portable `.zip` or macOS installer `.zip`).
2. Hold **Middle Mouse Button** in any app to dictate, release to type.
3. Optionally open **Settings → AI Brain** to enter your own cloud API key or connect local Ollama for smart rewriting and meeting summaries.

## Privacy & Reliability

- **No embedded API keys**: without your own key, SUNSEE runs 100% offline.
- **Upgrade-safe user data**: configs, custom hotwords, and meeting archives live separately in `%LOCALAPPDATA%\SUNSEE` (Windows) or `~/Library/Application Support/VOX-ShengXi` (macOS).
- **Hot-plug mic self-healing & UAC fallback**: auto-reconnects microphones after unplug/sleep, and copies text to clipboard if the focused window runs elevated.

## Verify SHA-256 (Windows PowerShell)

```powershell
Get-FileHash .\SUNSEE-声息_3.0_微软系统免安装版.zip -Algorithm SHA256
```

## License

Released under the **[GNU GPL-3.0](LICENSE)** license.
