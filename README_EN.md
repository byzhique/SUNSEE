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
- Click into any text field and hold **Right Option (⌥) on macOS** or the **middle mouse button on Windows** (fully customizable in Settings). Release to inject text directly at your cursor.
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
2. Hold **Right Option (⌥) on macOS** or the **middle mouse button on Windows** in any app to dictate, release to type.
3. Optionally open **Settings → AI Brain** to enter your own cloud API key or connect local Ollama for smart rewriting and meeting summaries.

## Privacy & Reliability

- **No embedded API keys**: without your own key, SUNSEE runs 100% offline.
- **Upgrade-safe user data**: configs, custom hotwords, and meeting archives live separately in `%LOCALAPPDATA%\SUNSEE` (Windows) or `~/Library/Application Support/SUNSEE` (macOS, existing installations retain VOX-ShengXi).
- **Hot-plug mic self-healing & UAC fallback**: auto-reconnects microphones after unplug/sleep, and copies text to clipboard if the focused window runs elevated.

## Background dictation

Hold the shortcut in a text field whenever SUNSEE is running. Choose silent login startup on first launch or in Settings. Closing the window hides it to the tray by default. Click the tray icon to reopen, or quit from its menu. On Windows, extract to a stable folder and run the new version once after exiting the old one to refresh an existing login entry.

## Verify SHA-256 (Windows PowerShell)

```powershell
Get-FileHash .\SUNSEE-4.0.0-Windows-x64.zip -Algorithm SHA256
```

## Run from source

Install 64-bit Python 3.12 and run the commands for your OS from the repository root. Windows source builds write settings to config.yaml. Check for personal keys before committing.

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

Create models/ at the repository root, extract [SenseVoice](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17.tar.bz2) into it and save [Silero VAD](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx) there. Check the layout before running the tests and app.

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

Windows uses WASAPI. On macOS install BlackHole 2ch. In Audio MIDI Setup, create a Multi-Output Device with your headphones or speakers and BlackHole 2ch. Select it for both system and meeting playback. Grant microphone and accessibility permissions, restart SUNSEE, select a physical microphone and enable system audio. Verify remote transcription with a short playback test.

## License

Released under the **[GNU GPL-3.0](LICENSE)** license.
