#!/bin/bash
set -e

cd "$(dirname "$0")"
SRC_DIR="$(pwd)"
APP_SUPPORT="$HOME/Library/Application Support/SUNSEE"
if [ -d "$HOME/Library/Application Support/VOX-ShengXi" ]; then
    APP_SUPPORT="$HOME/Library/Application Support/VOX-ShengXi"
fi
RUNTIME_DIR="$APP_SUPPORT/runtime"
VENV_DIR="$APP_SUPPORT/.venv"
APP_BUNDLE="/Applications/SUNSEE.app"

echo "============================================================"
echo "  SUNSEE · 声息 (v4.0.0 macOS) —— 一键部署到「应用程序」并启动"
echo "  离线语音转写 · 智能改写与纪要请自备密钥或接入本地模型"
echo "============================================================"
echo ""



mkdir -p "$APP_SUPPORT" "$RUNTIME_DIR"

# 1. Install or locate portable uv (fast Python & package manager, zero system pollution)
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
    echo "[1/4] 正在配置独立轻量 Python 运行组件 (uv)..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

# 2. Create isolated Python 3.12 venv & install dependencies via fast domestic PyPI mirror (with official fallback)
if [ ! -x "$VENV_DIR/bin/python" ]; then
    echo "[2/4] 正在创建独立 Python 3.12 环境..."
    uv venv --python 3.12 "$VENV_DIR"
fi

echo "[3/4] 正在校验/安装 macOS 原生语音与界面依赖 (国内镜像加速，约 15~30 秒)..."
uv pip install --python "$VENV_DIR/bin/python" \
    --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
    --extra-index-url https://pypi.org/simple \
    sherpa-onnx sounddevice numpy pyyaml httpx PySide6 pyperclip psutil \
    pyobjc-framework-Cocoa pyobjc-framework-Quartz pyobjc-framework-ApplicationServices

# 3. Copy source & pre-bundled offline SenseVoice models into ~/Library/Application Support/VOX-ShengXi/app_core
CORE_DIR="$APP_SUPPORT/app_core"
mkdir -p "$CORE_DIR"
cp -f "$SRC_DIR"/app_src/*.py "$CORE_DIR/"
cp -Rf "$SRC_DIR"/app_src/models "$CORE_DIR/"
cp -Rf "$SRC_DIR"/app_src/assets "$CORE_DIR/"
[ ! -f "$APP_SUPPORT/config.yaml" ] && cp -f "$SRC_DIR/app_src/config.yaml" "$APP_SUPPORT/config.yaml"
[ ! -f "$APP_SUPPORT/hotwords.yaml" ] && cp -f "$SRC_DIR/app_src/hotwords.yaml" "$APP_SUPPORT/hotwords.yaml"
cp -f "$SRC_DIR/app_src/config.yaml" "$CORE_DIR/config.yaml"
cp -f "$SRC_DIR/app_src/hotwords.yaml" "$CORE_DIR/hotwords.yaml"

# 4. Build native macOS .icns and /Applications/SUNSEE.app bundle!
echo "[4/4] 正在生成原生 macOS 应用程序 /Applications/SUNSEE.app ..."
ICONSET_DIR="$RUNTIME_DIR/sunsee.iconset"
rm -rf "$ICONSET_DIR"
mkdir -p "$ICONSET_DIR"
PNG_SRC="$SRC_DIR/app_src/assets/sunsee.png"
if [ ! -f "$PNG_SRC" ]; then
    PNG_SRC="$SRC_DIR/app_src/vox_1024.png"
fi
for sz in 16 32 128 256 512; do
    sips -z $sz $sz "$PNG_SRC" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null 2>&1
    sz2=$((sz * 2))
    sips -z $sz2 $sz2 "$PNG_SRC" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null 2>&1
done
ICNS_OUT="$RUNTIME_DIR/sunsee.icns"
iconutil -c icns "$ICONSET_DIR" -o "$ICNS_OUT" 2>/dev/null || true

# Fall back to ~/Applications if /Applications is not writable by standard user
if [ ! -w "/Applications" ]; then
    mkdir -p "$HOME/Applications"
    APP_BUNDLE="$HOME/Applications/SUNSEE.app"
fi

rm -rf "$APP_BUNDLE"
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"
[ -f "$ICNS_OUT" ] && cp -f "$ICNS_OUT" "$APP_BUNDLE/Contents/Resources/sunsee.icns"

cat > "$APP_BUNDLE/Contents/Info.plist" << 'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>SUNSEE</string>
    <key>CFBundleDisplayName</key>
    <string>SUNSEE</string>
    <key>CFBundleIdentifier</key>
    <string>com.sunsee.voice</string>
    <key>CFBundleVersion</key>
    <string>4.0.0</string>
    <key>CFBundleShortVersionString</key>
    <string>4.0.0</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleExecutable</key>
    <string>SUNSEE</string>
    <key>CFBundleIconFile</key>
    <string>sunsee.icns</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSMicrophoneUsageDescription</key>
    <string>SUNSEE 需要使用麦克风进行本地离线语音识别。</string>
    <key>NSAppleEventsUsageDescription</key>
    <string>SUNSEE 需要辅助功能权限以监听语音快捷键并将文字输入到光标位置。</string>
</dict>
</plist>
PLIST

cat > "$APP_BUNDLE/Contents/MacOS/SUNSEE" << EOF
#!/bin/bash
export LANG=zh_CN.UTF-8
exec "$VENV_DIR/bin/python" "$CORE_DIR/main.py" "\$@"
EOF
chmod +x "$APP_BUNDLE/Contents/MacOS/SUNSEE"

# Ad-hoc codesign so macOS Privacy & Accessibility permissions persist cleanly
codesign --force --deep --sign - "$APP_BUNDLE" 2>/dev/null || true

echo ""
echo "✅ 安装完成！已放入：$APP_BUNDLE"
echo "👉 以后直接从「启动台 (Launchpad)」或「应用程序」点击 [SUNSEE] 即可启动！"
echo "👉 首次启动请在弹出的系统提示中允许「麦克风」与「辅助功能」权限。"
echo ""
open "$APP_BUNDLE"
