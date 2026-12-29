<p align="center"><img src="assets/sunsee.png" width="80" alt="SUNSEE" /></p>

<h1 align="center">SUNSEE · 声息 4.0.0</h1>

<p align="center">Offline dictation and meeting transcripts for Windows and macOS</p>

<p align="center">
  <a href="README.md">简体中文</a> · <a href="README_EN.md">English</a> · <a href="https://github.com/byzhique/SUNSEE/releases/tag/v4.0.0">Release notes</a> · <a href="https://github.com/byzhique/SUNSEE/issues">Feedback</a>
</p>

<p align="center">
  <a href="https://github.com/byzhique/SUNSEE/releases/download/v4.0.0/SUNSEE-4.0.0-Windows-x64.zip"><strong>Windows x64 · Portable</strong></a>　|　<a href="https://github.com/byzhique/SUNSEE/releases/download/v4.0.0/SUNSEE-4.0.0-macOS-beta.zip"><strong>macOS · Download Beta</strong></a>
</p>

<p align="center"><img src="docs/v4-home.gif" width="488" alt="SUNSEE 4.0 · Dictation" /></p>

## Get started

1. **Launch SUNSEE.** On Windows, extract the full archive to a permanent folder and run `SUNSEE.exe`. For the macOS beta, extract the archive, run `双击安装并启动_SUNSEE.command` and grant microphone and accessibility access.
2. **Dictate.** When the home screen shows that dictation is ready, place the cursor in a text field. Hold the **middle mouse button** on Windows or **Right Option (⌥)** on macOS. Speak and release to insert the text.
3. **Keep it available.** Hide the window to the tray. Enable silent startup at login to use the shortcut without opening the window each day. Quit from the tray menu to stop SUNSEE.

## What changed in 4.0

- The home screen shows readiness and demonstrates how a press becomes a waveform and then text. The hint follows your shortcut.
- Home, meetings and settings share a translucent background and rounded corners. A short fade after resizing reduces text reflow during navigation.
- On smaller screens, settings controls move below their labels. The transcript and minutes stack vertically and return to a side-by-side view when space allows.

## From transcript to minutes

Start a recording in the meeting workspace. SUNSEE splits speech at pauses and saves each segment locally. Enable computer audio to capture both sides of a call. Labels indicate the microphone and playback channels. Windows uses WASAPI. The macOS beta requires BlackHole 2ch as described below.

With AI configured, end the recording to generate a summary, decisions and action items. Copy the results or export Markdown or plain text. This example uses a fictional meeting.

<p align="center"><img src="docs/v4-meeting.png" width="1050" alt="SUNSEE 4.0 · Meeting" /></p>

## Personalize dictation

Choose a microphone, shortcut, punctuation style and theme in Settings. Add names and product terms to your custom vocabulary.

<p align="center"><img src="docs/v4-settings.png" width="900" alt="SUNSEE 4.0 · Settings" /></p>

## Offline transcription and optional AI

The downloads include recognition models. Basic dictation needs no API key. Configure a model in AI settings for rewriting or meeting minutes. When using a cloud provider, the text to be processed is sent to that provider.

For example, a rewrite can turn “Um, send the draft at three, actually four tomorrow” into “Send the draft at four tomorrow.” Review names and times before sending.

- **Upgrade-safe user data**: configs, custom hotwords, and meeting archives live separately in `%LOCALAPPDATA%\SUNSEE` (Windows) or `~/Library/Application Support/SUNSEE` (macOS, existing installations retain VOX-ShengXi).

## Upgrading and verifying downloads

Exit the old version before opening the new one. Run the new Windows executable once to refresh an existing startup entry. Back up your data before upgrading. Compare the hash below with [SHA256SUMS.txt](https://github.com/byzhique/SUNSEE/releases/download/v4.0.0/SHA256SUMS.txt).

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

<details>
<summary>☕ Buy me a coffee</summary>

If SUNSEE saves you time, you’re welcome to buy me a coffee. A star on GitHub is also appreciated. Thank you!

| WeChat Pay | Alipay |
| :---: | :---: |
| <img src="docs/support-wechat.png" width="196" alt="WeChat Pay" /> | <img src="docs/support-alipay.png" width="196" alt="Alipay" /> |

</details>
