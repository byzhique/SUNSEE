"""SUNSEE v4.0.0 Pure Settings Panel (embedded inside Frameless Single-Stage Shell).
- Zero duplicate brand header, zero redundant 试音沙盒, zero mixed-in Meeting tab!
- 4 pure settings categories:
  1. 通用与外观 (4-mode appearance, click-to-bind keycap, punctuation habit, AI logic toggle, quiet toggles)
  2. AI 改写大脑 (Cloud API primary card + progressive-disclosure Local Ollama section)
  3. 专属热词库 (Visual replacement table + AI glossary)
  4. 历史记录 (Recent 30 voice transcripts with double-click copy)
"""
from __future__ import annotations

from pathlib import Path
import plistlib
import sys
import threading
import time
from typing import Callable

if sys.platform == "win32":
    import winreg

import httpx
from PySide6.QtCore import Qt, QSize, Signal, QObject
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
import pyperclip
import yaml

from asr_engine import AudioCaptureManager
from platform_bridge import (
    DEFAULT_TRIGGER_KEY,
    IS_MAC,
    IS_WIN,
    create_desktop_shortcut,
    describe_trigger_spec,
    is_accessibility_trusted,
    is_process_elevated,
    open_macos_accessibility_settings,
)
from theme import (
    SegmentedControl,
    ToggleSwitch,
    get_palette,
    make_nav_icon,
)


PROVIDER_PRESETS = {
    name: {"base_url": url, "model": model, "placeholder": f"粘贴{vendor}的接口密钥"}
    for name, url, model, vendor in [
        ("DeepSeek · 深度求索", "https://api.deepseek.com/v1", "deepseek-flash", "深度求索开放平台"),
        ("通义千问 · 阿里云百炼（北京）", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-flash", "百炼北京地域"),
        ("智谱清言 · 智谱开放平台", "https://open.bigmodel.cn/api/paas/v4", "glm-4.7-flash", "智谱开放平台"),
        ("硅基流动", "https://api.siliconflow.cn/v1", "Qwen/Qwen2.5-7B-Instruct", "硅基流动"),
        ("Google Gemini · 谷歌", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash", "谷歌 AI Studio"),
        ("OpenAI 官方", "https://api.openai.com/v1", "gpt-4o-mini", "OpenAI 开放平台"),
        ("自定义兼容接口", "", "", "该服务商"),
    ]
}


def preset_for_url(url):
    return next((name for name, item in PROVIDER_PRESETS.items()
                 if item["base_url"] == url.strip().rstrip("/")), "自定义兼容接口")


AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_REG_NAME = "SUNSEE_Voice"
LEGACY_REG_NAME = "VOX_ShengXi"
MAC_LAUNCH_AGENT_PLIST = Path.home() / "Library" / "LaunchAgents" / "com.sunsee.voice.plist"


def is_autostart_enabled() -> bool:
    if IS_MAC:
        return MAC_LAUNCH_AGENT_PLIST.exists()
    if not IS_WIN:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            for name in (AUTOSTART_REG_NAME, LEGACY_REG_NAME):
                try:
                    val, _ = winreg.QueryValueEx(key, name)
                    if val:
                        return True
                except FileNotFoundError:
                    continue
        return False
    except Exception:
        return False


def set_autostart_enabled(enable: bool, project_dir: Path) -> None:
    if IS_MAC:
        MAC_LAUNCH_AGENT_PLIST.parent.mkdir(parents=True, exist_ok=True)
        if not enable:
            if MAC_LAUNCH_AGENT_PLIST.exists():
                MAC_LAUNCH_AGENT_PLIST.unlink()
            return
        if getattr(sys, "frozen", False):
            args = [str(Path(sys.executable).resolve()), "--silent"]
        else:
            py_bin = project_dir / ".venv" / "bin" / "python"
            if not py_bin.exists():
                py_bin = Path(sys.executable)
            args = [str(py_bin), str(Path(__file__).resolve().with_name("main.py")), "--silent"]
        plist_data = {
            "Label": "com.sunsee.voice",
            "ProgramArguments": args,
            "RunAtLoad": True,
            "KeepAlive": False,
        }
        payload = plistlib.dumps(plist_data)
        if not MAC_LAUNCH_AGENT_PLIST.exists() or MAC_LAUNCH_AGENT_PLIST.read_bytes() != payload:
            pending = MAC_LAUNCH_AGENT_PLIST.with_suffix(".tmp")
            pending.write_bytes(payload)
            pending.replace(MAC_LAUNCH_AGENT_PLIST)
        return

    if not IS_WIN:
        return
    if getattr(sys, "frozen", False):
        cmd = f'"{Path(sys.executable).resolve()}" --silent'
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        main_py = project_dir / "main.py"
        cmd = f'"{pythonw}" "{main_py}" --silent'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
        if enable:
            winreg.SetValueEx(key, AUTOSTART_REG_NAME, 0, winreg.REG_SZ, cmd)
        try:
            winreg.DeleteValue(key, LEGACY_REG_NAME)
        except FileNotFoundError:
            pass
        if not enable:
            try:
                winreg.DeleteValue(key, AUTOSTART_REG_NAME)
            except FileNotFoundError:
                pass


class _TestSignals(QObject):
    finished = Signal(bool, str)
    key_captured = Signal(object)


def _make_divider(cls: str = "RowDivider") -> QFrame:
    div = QFrame()
    if cls == "SidebarDivider":
        div.setObjectName("SidebarDivider")
    else:
        div.setProperty("class", cls)
    div.setFrameShape(QFrame.Shape.HLine)
    return div


def _make_setting_row(
    title: str,
    desc: str,
    control: QWidget,
    extra: QWidget | None = None,
) -> QWidget:
    row = QWidget()
    row.setObjectName("SettingRow")
    lay = QHBoxLayout(row)
    lay.setContentsMargins(20, 12, 20, 12)
    lay.setSpacing(14)

    left = QVBoxLayout()
    left.setSpacing(2)
    lbl_t = QLabel(title)
    lbl_t.setProperty("class", "FieldLabel")
    left.addWidget(lbl_t)
    if desc:
        lbl_d = QLabel(desc)
        lbl_d.setProperty("class", "HintLabel")
        lbl_d.setWordWrap(True)
        left.addWidget(lbl_d)
    lay.addLayout(left, 1)

    right = QHBoxLayout()
    right.setSpacing(8)
    right.addWidget(control)
    if extra is not None:
        right.addWidget(extra)
    lay.addLayout(right, 0)
    return row


class SettingsPanel(QWidget):
    """Pure 4-section Settings workspace embedded inside SunseeAppWindow."""

    def __init__(
        self,
        project_dir: Path,
        get_cfg: Callable[[], dict],
        save_cfg: Callable[[], None],
        get_mic_name: Callable[[], str],
        get_history: Callable[[], list[str]],
        reload_hotwords_cb: Callable[[], None],
        start_key_capture_cb: Callable[[Callable[[object], None]], None],
        on_theme_selected: Callable[[str], None],
        parent: QWidget | None = None,
        switch_mic_cb: Callable[[str], str] | None = None,
        relaunch_admin_cb: Callable[[], None] | None = None,
    ):
        super().__init__(parent)
        self.project_dir = project_dir
        self.get_cfg = get_cfg
        self.save_cfg = save_cfg
        self.get_mic_name = get_mic_name
        self.get_history = get_history
        self.reload_hotwords_cb = reload_hotwords_cb
        self.start_key_capture_cb = start_key_capture_cb
        self.on_theme_selected = on_theme_selected
        self.switch_mic_cb = switch_mic_cb
        self.relaunch_admin_cb = relaunch_admin_cb
        self.hotwords_path = project_dir / "hotwords.yaml"

        self._test_sig = _TestSignals()
        self._test_sig.finished.connect(self._on_api_test_done)
        self._test_sig.key_captured.connect(self._on_key_captured_ui)
        self._loading_ui = False
        self._toggles: list[ToggleSwitch] = []

        main_lay = QHBoxLayout(self)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Clean left navigation rail (no redundant logo/title — already in unified topbar!)
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        self.sidebar = sidebar
        sidebar.setFixedWidth(184)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(14, 14, 14, 16)
        sb_lay.setSpacing(4)

        nav_sec = QLabel("PREFERENCES")
        nav_sec.setObjectName("NavSection")
        sb_lay.addWidget(nav_sec)
        sb_lay.addSpacing(4)

        self.nav_buttons: list[tuple[QPushButton, str]] = []
        nav_items = [
            ("通用与外观", "grid"),
            ("AI 改写大脑", "sparkle"),
            ("专属热词库", "book"),
            ("历史记录", "clock"),
        ]
        for idx, (label, icon_kind) in enumerate(nav_items):
            btn = QPushButton(f"  {label}")
            btn.setProperty("class", "NavBtn")
            btn.setIconSize(QSize(17, 17))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, i=idx: self.switch_page(i))
            sb_lay.addWidget(btn)
            self.nav_buttons.append((btn, icon_kind))

        sb_lay.addStretch(1)
        sb_lay.addWidget(_make_divider("SidebarDivider"))
        sb_lay.addSpacing(8)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(8, 0, 8, 0)
        status_row.setSpacing(7)
        dot_lbl = QLabel("●")
        dot_lbl.setStyleSheet("color: #FF5424; font-size: 9px;")
        status_txt = QLabel("语音识别就绪")
        status_txt.setProperty("class", "SidebarStatus")
        status_row.addWidget(dot_lbl)
        status_row.addWidget(status_txt, 1)
        sb_lay.addLayout(status_row)

        ver_lbl = QLabel("  SUNSEE v4.0.0")
        ver_lbl.setProperty("class", "SidebarVer")
        ver_lbl.setContentsMargins(6, 2, 6, 0)
        sb_lay.addWidget(ver_lbl)
        main_lay.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_general_page())
        self.stack.addWidget(self._build_llm_page())
        self.stack.addWidget(self._build_hotwords_page())
        self.stack.addWidget(self._build_history_page())
        main_lay.addWidget(self.stack, 1)

    def fit_viewport(self, width):
        compact = width < 840
        if getattr(self, "_compact", None) == compact:
            return
        self._compact = compact
        self.sidebar.setFixedWidth(158 if compact else 184)
        direction = QHBoxLayout.TopToBottom if compact else QHBoxLayout.LeftToRight
        self.general_header.setDirection(direction)
        for row in self.findChildren(QWidget, "SettingRow"):
            layout = row.layout()
            layout.setDirection(direction)
            layout.setContentsMargins(14 if compact else 20, 12, 14 if compact else 20, 12)
            layout.setSpacing(8 if compact else 14)
            layout.setAlignment(layout.itemAt(1).layout(), Qt.AlignLeft if compact else Qt.AlignVCenter)

    def _make_toggle(self) -> ToggleSwitch:
        t = ToggleSwitch()
        self._toggles.append(t)
        return t

    def _wrap_scroll(self, content: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.verticalScrollBar().setStyleSheet("QScrollBar:vertical { margin: 4px 0 24px 0; }")
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        sc.horizontalScrollBar().setStyleSheet("QScrollBar:horizontal {height:12px;}")
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidget(content)
        return sc

    def apply_palette(self, pal: dict[str, str]) -> None:
        for t in self._toggles:
            t.apply_palette(pal)
        self._refresh_nav_icons(pal, self.stack.currentIndex())

    def _refresh_nav_icons(self, pal: dict[str, str], active_idx: int) -> None:
        for i, (btn, kind) in enumerate(self.nav_buttons):
            is_act = i == active_idx
            btn.setProperty("active", "true" if is_act else "false")
            icon_color = pal["nav_active_icon"] if is_act else pal["nav_icon"]
            btn.setIcon(make_nav_icon(kind, icon_color, 18))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def switch_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        pal = get_palette(str(self.get_cfg().get("ui", {}).get("theme_mode", "time")))
        self._refresh_nav_icons(pal, idx)
        if idx == 0:
            self.load_overview_data()
        elif idx == 1:
            self.load_llm_data()
        elif idx == 2:
            self.load_hotwords_data()
        elif idx == 3:
            self.refresh_history_list()

    # ---------------- PAGE 1: GENERAL & APPEARANCE (PURE, ZERO SANDBOX CLUTTER) ----------------
    def _build_general_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("PageCanvas")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 12, 28, 22)
        lay.setSpacing(14)

        self.general_header = head_row = QHBoxLayout()
        h_left = QVBoxLayout()
        h_left.setSpacing(2)
        h_left.setAlignment(Qt.AlignVCenter)
        t = QLabel("通用与外观")
        t.setProperty("class", "PageTitle")
        d = QLabel("自定义外观主题、说话快捷键、断句习惯与静默运行偏好。")
        d.setProperty("class", "PageDesc")
        d.setWordWrap(True)
        h_left.addWidget(t)
        h_left.addWidget(d)
        head_row.addLayout(h_left, 1)

        self.lbl_status_pill = QLabel("检测中…")
        self.lbl_status_pill.setObjectName("StatusPill")
        self.lbl_status_pill.setWordWrap(True)
        self.lbl_status_pill.setFixedWidth(258)
        head_row.addWidget(self.lbl_status_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(head_row)

        self.mac_ax_banner = QFrame()
        self.mac_ax_banner.setProperty("class", "Sheet")
        ax_lay = QHBoxLayout(self.mac_ax_banner)
        ax_lay.setContentsMargins(18, 10, 18, 10)
        ax_lbl = QLabel("macOS 尚未授予「辅助功能」权限，热键与自动上屏无法生效。")
        ax_lbl.setProperty("class", "HintLabel")
        ax_lbl.setWordWrap(True)
        btn_ax = QPushButton("打开权限设置")
        btn_ax.setProperty("class", "PrimaryBtn")
        btn_ax.clicked.connect(open_macos_accessibility_settings)
        ax_lay.addWidget(ax_lbl, 1)
        ax_lay.addWidget(btn_ax)
        self.mac_ax_banner.setVisible(False)
        lay.addWidget(self.mac_ax_banner)

        sheet1 = QFrame()
        sheet1.setProperty("class", "Sheet")
        s1 = QVBoxLayout(sheet1)
        s1.setContentsMargins(0, 0, 0, 0)
        s1.setSpacing(0)

        self.seg_theme = SegmentedControl([
            ("light", "浅色"),
            ("dark", "深色"),
            ("system", "跟随系统"),
            ("time", "按时间"),
        ])
        self.seg_theme.changed.connect(self.on_theme_selected)
        s1.addWidget(_make_setting_row(
            "外观主题",
            "按时间模式：07:00–19:00 自动瓷白浅色，其余时间自动曜石深色",
            self.seg_theme,
        ))
        s1.addWidget(_make_divider())

        self.cmb_mic = QComboBox()
        self.cmb_mic.setMinimumWidth(212)
        self.cmb_mic.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_mic.setMinimumContentsLength(16)
        self.cmb_mic.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.cmb_mic.setMaximumWidth(290)
        self.cmb_mic.currentIndexChanged.connect(self._on_mic_selected)
        btn_refresh_mic = QPushButton("刷新")
        btn_refresh_mic.setProperty("class", "SecondaryBtn")
        btn_refresh_mic.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh_mic.clicked.connect(self._populate_mic_choices)
        s1.addWidget(_make_setting_row(
            "输入麦克风",
            "支持手动指定麦克风；拔插 USB 麦或睡眠唤醒后后台会自动重连恢复",
            self.cmb_mic,
            btn_refresh_mic,
        ))
        s1.addWidget(_make_divider())

        self.btn_bind_key = QPushButton("点击绑定热键…")
        self.btn_bind_key.setProperty("class", "KeycapBtn")
        self.btn_bind_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bind_key.clicked.connect(self._begin_key_capture)

        btn_reset_key = QPushButton("恢复默认")
        btn_reset_key.setProperty("class", "SecondaryBtn")
        btn_reset_key.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset_key.clicked.connect(self._reset_default_hotkey)
        s1.addWidget(_make_setting_row(
            "按住说话主键",
            "点击键帽后按下任意键盘键或鼠标侧键即可更换",
            self.btn_bind_key,
            btn_reset_key,
        ))
        s1.addWidget(_make_divider())

        self.seg_punc = SegmentedControl([
            ("standard", "标准标点"),
            ("space", "空格隔开"),
            ("auto_scene", "智能场景"),
        ])
        self.seg_punc.changed.connect(lambda _: self._save_overview_settings())
        s1.addWidget(_make_setting_row(
            "输出标点风格",
            "按你的日常打字习惯自动断句",
            self.seg_punc,
        ))
        s1.addWidget(_make_divider())

        self.tog_smart_mode = self._make_toggle()
        self.tog_smart_mode.toggled.connect(self._save_overview_settings)
        s1.addWidget(_make_setting_row(
            "AI 逻辑重构模式",
            "开启后单按热键自动去口水词、折叠改口并理顺逻辑",
            self.tog_smart_mode,
        ))
        lay.addWidget(sheet1)

        sheet2 = QFrame()
        sheet2.setProperty("class", "Sheet")
        s2 = QVBoxLayout(sheet2)
        s2.setContentsMargins(0, 0, 0, 0)
        s2.setSpacing(0)

        self.tog_game_guard = self._make_toggle()
        self.tog_game_guard.toggled.connect(self._save_overview_settings)
        s2.addWidget(_make_setting_row(
            "游戏全屏免打扰",
            "运行全屏游戏时自动暂停热键，避免误触",
            self.tog_game_guard,
        ))
        s2.addWidget(_make_divider())

        self.tog_sound = self._make_toggle()
        self.tog_sound.toggled.connect(self._save_overview_settings)
        s2.addWidget(_make_setting_row(
            "轻柔气泡提示音",
            "按下热键开始聆听时播放低干扰微音",
            self.tog_sound,
        ))
        s2.addWidget(_make_divider())

        self.tog_autostart = self._make_toggle()
        self.tog_autostart.toggled.connect(self._on_toggle_autostart)
        s2.addWidget(_make_setting_row(
            "开机后台静默启动",
            "登录系统后直接常驻托盘待命，不弹出窗口",
            self.tog_autostart,
        ))
        s2.addWidget(_make_divider())
        self.close_action = QComboBox()
        self.close_action.addItem("隐藏到托盘", "tray")
        self.close_action.addItem("每次询问", "ask")
        self.close_action.addItem("退出 SUNSEE", "quit")
        self.close_action.currentIndexChanged.connect(self._change_close_action)
        s2.addWidget(_make_setting_row(
            "点击关闭按钮时", "隐藏后仍能按住快捷键说话，退出后停止语音输入", self.close_action,
        ))
        if IS_WIN:
            s2.addWidget(_make_divider())
            elevated = is_process_elevated()
            self.btn_admin = QPushButton("已开启管理员权限" if elevated else "以管理员身份重启")
            self.btn_admin.setProperty("class", "SecondaryBtn")
            self.btn_admin.setEnabled(not elevated)
            self.btn_admin.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_admin.clicked.connect(self._on_click_relaunch_admin)
            s2.addWidget(_make_setting_row(
                "管理员窗口输入兼容",
                "当前已提权，可在任意管理员终端或上位机直接上屏"
                if elevated
                else "遇到管理员权限窗口时自动复制文字兜底；需直接上屏可点右侧提权重启",
                self.btn_admin,
            ))
            s2.addWidget(_make_divider())
            btn_desk = QPushButton("发送到桌面")
            btn_desk.setProperty("class", "SecondaryBtn")
            btn_desk.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_desk.clicked.connect(self._on_create_desktop_shortcut)
            s2.addWidget(_make_setting_row(
                "桌面快捷方式",
                "在桌面生成带 SUNSEE 太阳橙图标的快捷启动入口",
                btn_desk,
            ))
        lay.addWidget(sheet2)

        lay.addStretch(1)
        return self._wrap_scroll(page)

    # ---------------- PAGE 2: AI BRAIN ----------------
    def _build_llm_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("PageCanvas")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 12, 28, 22)
        lay.setSpacing(14)

        t = QLabel("AI 改写大脑")
        t.setProperty("class", "PageTitle")
        d = QLabel("低延迟、0 显存占用，负责语音逻辑重构与会议纪要提炼。")
        d.setProperty("class", "PageDesc")
        d.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(d)

        self.cloud_card = QFrame()
        self.cloud_card.setProperty("class", "Sheet")
        cl = QVBoxLayout(self.cloud_card)
        cl.setContentsMargins(20, 16, 20, 16)
        cl.setSpacing(11)

        ct = QLabel("云端极速 API（推荐）")
        ct.setProperty("class", "CardTitle")
        cl.addWidget(ct)

        r_preset = QHBoxLayout()
        lp = QLabel("快捷预设")
        lp.setProperty("class", "FieldLabel")
        lp.setFixedWidth(88)
        self.cmb_preset = QComboBox()
        self.cmb_preset.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for name in PROVIDER_PRESETS:
            self.cmb_preset.addItem(name)
        self.cmb_preset.currentTextChanged.connect(self._apply_cloud_preset)
        r_preset.addWidget(lp)
        r_preset.addWidget(self.cmb_preset, 1)
        cl.addLayout(r_preset)

        r_url = QHBoxLayout()
        lu = QLabel("接口地址")
        lu.setProperty("class", "FieldLabel")
        lu.setFixedWidth(88)
        self.edt_cloud_url = QLineEdit()
        self.edt_cloud_url.textEdited.connect(self._on_url_edited)
        r_url.addWidget(lu)
        r_url.addWidget(self.edt_cloud_url, 1)
        cl.addLayout(r_url)

        r_key = QHBoxLayout()
        lk = QLabel("接口密钥")
        lk.setProperty("class", "FieldLabel")
        lk.setFixedWidth(88)
        self.edt_cloud_key = QLineEdit()
        self.edt_cloud_key.setEchoMode(QLineEdit.EchoMode.Password)
        r_key.addWidget(lk)
        r_key.addWidget(self.edt_cloud_key, 1)
        cl.addLayout(r_key)

        r_mod = QHBoxLayout()
        lm = QLabel("模型名称")
        lm.setProperty("class", "FieldLabel")
        lm.setFixedWidth(88)
        self.edt_cloud_model = QLineEdit()
        r_mod.addWidget(lm)
        r_mod.addWidget(self.edt_cloud_model, 1)
        cl.addLayout(r_mod)
        lay.addWidget(self.cloud_card)

        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        btn_save = QPushButton("保存配置")
        btn_save.setProperty("class", "PrimaryBtn")
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.clicked.connect(lambda: self._save_llm_settings(silent=False))

        self.btn_test_llm = QPushButton("一键测试连通性")
        self.btn_test_llm.setProperty("class", "SecondaryBtn")
        self.btn_test_llm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_llm.clicked.connect(self._test_llm_connection)

        act_row.addWidget(btn_save)
        act_row.addWidget(self.btn_test_llm)
        act_row.addStretch(1)
        lay.addLayout(act_row)

        self.lbl_test_result = QLabel("")
        self.lbl_test_result.setProperty("class", "HintLabel")
        self.lbl_test_result.setWordWrap(True)
        lay.addWidget(self.lbl_test_result)

        self.btn_adv_local = QPushButton("高级：接入本地离线模型 (Ollama) ▸")
        self.btn_adv_local.setProperty("class", "NavBtn")
        self.btn_adv_local.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_adv_local.setCheckable(True)
        self.btn_adv_local.toggled.connect(self._toggle_advanced_local)
        lay.addWidget(self.btn_adv_local, 0, Qt.AlignmentFlag.AlignLeft)

        self.local_card = QFrame()
        self.local_card.setProperty("class", "Sheet")
        ll = QVBoxLayout(self.local_card)
        ll.setContentsMargins(20, 14, 20, 14)
        ll.setSpacing(10)

        l_top = QHBoxLayout()
        l_meta = QVBoxLayout()
        l_meta.setSpacing(2)
        lt = QLabel("使用本地 Ollama 替代云端 API")
        lt.setProperty("class", "CardTitle")
        l_hint = QLabel("需提前在本机安装并启动 Ollama（默认端口 11434），适合完全断网环境。")
        l_hint.setProperty("class", "HintLabel")
        l_meta.addWidget(lt)
        l_meta.addWidget(l_hint)
        l_top.addLayout(l_meta, 1)

        self.tog_use_local = self._make_toggle()
        self.tog_use_local.toggled.connect(self._on_toggle_use_local)
        l_top.addWidget(self.tog_use_local)
        ll.addLayout(l_top)

        rl1 = QHBoxLayout()
        ll1 = QLabel("服务地址")
        ll1.setProperty("class", "FieldLabel")
        ll1.setFixedWidth(88)
        self.edt_local_url = QLineEdit()
        rl1.addWidget(ll1)
        rl1.addWidget(self.edt_local_url, 1)
        ll.addLayout(rl1)

        rl2 = QHBoxLayout()
        ll2 = QLabel("模型名称")
        ll2.setProperty("class", "FieldLabel")
        ll2.setFixedWidth(88)
        self.edt_local_model = QLineEdit()
        rl2.addWidget(ll2)
        rl2.addWidget(self.edt_local_model, 1)
        ll.addLayout(rl2)

        self.local_card.setVisible(False)
        lay.addWidget(self.local_card)
        lay.addStretch(1)
        return self._wrap_scroll(page)

    # ---------------- PAGE 3: HOTWORDS ----------------
    def _build_hotwords_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("PageCanvas")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 12, 28, 22)
        lay.setSpacing(12)

        t = QLabel("专属热词库")
        t.setProperty("class", "PageTitle")
        d = QLabel("修正易错专有名词与行业术语，保存后立即生效。")
        d.setProperty("class", "PageDesc")
        d.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(d)

        hw_sheet = QFrame()
        hw_sheet.setProperty("class", "Sheet")
        hl = QVBoxLayout(hw_sheet)
        hl.setContentsMargins(16, 14, 16, 14)
        hl.setSpacing(10)

        self.tbl_hotwords = QTableWidget(0, 2)
        self.tbl_hotwords.setHorizontalHeaderLabels(["识别错词 / 同音词", "自动纠正为"])
        self.tbl_hotwords.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_hotwords.verticalHeader().setVisible(False)
        hl.addWidget(self.tbl_hotwords, 1)

        row_btns = QHBoxLayout()
        row_btns.setSpacing(8)
        b_add = QPushButton("新增规则")
        b_add.setProperty("class", "SecondaryBtn")
        b_add.clicked.connect(self._add_hotword_row)
        b_del = QPushButton("删除选中")
        b_del.setProperty("class", "SecondaryBtn")
        b_del.clicked.connect(self._del_hotword_row)
        b_save = QPushButton("保存并生效")
        b_save.setProperty("class", "PrimaryBtn")
        b_save.clicked.connect(self._save_hotwords_ui)
        row_btns.addWidget(b_add)
        row_btns.addWidget(b_del)
        row_btns.addStretch(1)
        row_btns.addWidget(b_save)
        hl.addLayout(row_btns)
        lay.addWidget(hw_sheet, 1)

        gl_sheet = QFrame()
        gl_sheet.setProperty("class", "Sheet")
        gll = QVBoxLayout(gl_sheet)
        gll.setContentsMargins(16, 12, 16, 14)
        gll.setSpacing(6)
        gt = QLabel("AI 改写提示词典（每行一个术语）")
        gt.setProperty("class", "CardTitle")
        self.txt_glossary = QPlainTextEdit()
        self.txt_glossary.setFixedHeight(86)
        gll.addWidget(gt)
        gll.addWidget(self.txt_glossary)
        lay.addWidget(gl_sheet)
        return page

    # ---------------- PAGE 4: HISTORY ----------------
    def _build_history_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("PageCanvas")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 12, 28, 22)
        lay.setSpacing(12)

        head = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(2)
        t = QLabel("历史记录")
        t.setProperty("class", "PageTitle")
        d = QLabel("双击任意卡片即可重新复制到剪贴板（保留最近 30 条语音输入）。")
        d.setProperty("class", "PageDesc")
        d.setWordWrap(True)
        left.addWidget(t)
        left.addWidget(d)
        head.addLayout(left, 1)

        b_copy = QPushButton("复制选中")
        b_copy.setProperty("class", "SecondaryBtn")
        b_copy.clicked.connect(self._copy_selected_history)
        head.addWidget(b_copy, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(head)

        self.lst_history = QListWidget()
        self.lst_history.setWordWrap(True)
        self.lst_history.itemDoubleClicked.connect(lambda it: self._copy_hist_item(it.text()))
        lay.addWidget(self.lst_history, 1)
        return page

    # ---------------- DATA BINDING ----------------
    def load_overview_data(self) -> None:
        self._loading_ui = True
        try:
            cfg = self.get_cfg()
            mic = self.get_mic_name()
            llm = cfg.get("llm", {})
            prov = llm.get("active_provider", "cloud")
            if prov == "cloud":
                has_key = bool(str(llm.get("cloud", {}).get("api_key", "")).strip())
                if has_key:
                    model_name = llm.get("cloud", {}).get("model", "deepseek-flash")
                    ai_txt = f"{model_name} 已配置"
                else:
                    ai_txt = "离线转写 · 未配置密钥"
            else:
                ai_txt = f"Ollama ({llm.get('local', {}).get('model', 'qwen2.5:3b')})"
            self.lbl_status_pill.setText(f"{mic}  ·  {ai_txt}")

            if IS_MAC:
                self.mac_ax_banner.setVisible(not is_accessibility_trusted())

            cur_theme = str(cfg.get("ui", {}).get("theme_mode", "time"))
            self.seg_theme.blockSignals(True)
            self.seg_theme.set_value(cur_theme)
            self.seg_theme.blockSignals(False)

            self._populate_mic_choices()

            cur_hk = str(cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY))
            self._update_keybind_button_label(cur_hk, recording=False)

            punc = str(cfg.get("mode", {}).get("punctuation_style", "standard"))
            self.seg_punc.blockSignals(True)
            self.seg_punc.set_value(punc)
            self.seg_punc.blockSignals(False)

            self.tog_smart_mode.setChecked(cfg.get("mode", {}).get("default_mode", "direct") == "smart")
            self.tog_game_guard.setChecked(bool(cfg.get("game_guard", {}).get("enabled", True)))
            self.tog_sound.setChecked(bool(cfg.get("audio", {}).get("sound_Cue", True)))
            self.tog_autostart.setChecked(is_autostart_enabled())
            action = cfg.get("ui", {}).get("close_action", "tray")
            self.close_action.setCurrentIndex(max(0, self.close_action.findData(action)))
        finally:
            self._loading_ui = False

    def _update_keybind_button_label(self, spec: str, recording: bool = False) -> None:
        if recording:
            self.btn_bind_key.setText("●  请按下任意键或鼠标侧键…")
            return
        desc = describe_trigger_spec(spec)
        self.btn_bind_key.setText(f"●  {desc}")

    def _begin_key_capture(self) -> None:
        self._update_keybind_button_label("", recording=True)
        self.start_key_capture_cb(lambda spec: self._test_sig.key_captured.emit(spec))

    def _reset_default_hotkey(self) -> None:
        cfg = self.get_cfg()
        cfg.setdefault("hotkey", {})["trigger_key"] = DEFAULT_TRIGGER_KEY
        self.save_cfg()
        self._update_keybind_button_label(DEFAULT_TRIGGER_KEY, recording=False)

    def _on_key_captured_ui(self, spec: object) -> None:
        cfg = self.get_cfg()
        if spec:
            cfg.setdefault("hotkey", {})["trigger_key"] = str(spec)
            self.save_cfg()
        cur_hk = str(cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY))
        self._update_keybind_button_label(cur_hk, recording=False)

    def _save_overview_settings(self) -> None:
        if getattr(self, "_loading_ui", False):
            return
        cfg = self.get_cfg()
        mode_dict = cfg.setdefault("mode", {})
        mode_dict["default_mode"] = "smart" if self.tog_smart_mode.isChecked() else "direct"
        mode_dict["punctuation_style"] = self.seg_punc.value()
        cfg.setdefault("audio", {})["sound_Cue"] = self.tog_sound.isChecked()
        cfg.setdefault("game_guard", {})["enabled"] = self.tog_game_guard.isChecked()
        self.save_cfg()

    def _populate_mic_choices(self) -> None:
        cfg = self.get_cfg()
        saved_mic = str(cfg.get("audio", {}).get("selected_device", "")).strip()
        devices = AudioCaptureManager.list_input_devices()
        self.cmb_mic.blockSignals(True)
        self.cmb_mic.clear()
        self.cmb_mic.addItem("自动优选（支持热插拔自愈）", "")
        target_idx = 0
        for name in devices:
            self.cmb_mic.addItem(name, name)
            if saved_mic and name.lower() == saved_mic.lower():
                target_idx = self.cmb_mic.count() - 1
        if saved_mic and target_idx == 0:
            self.cmb_mic.addItem(f"{saved_mic} (当前未连接)", saved_mic)
            target_idx = self.cmb_mic.count() - 1
        self.cmb_mic.setCurrentIndex(target_idx)
        self.cmb_mic.blockSignals(False)

    def _on_mic_selected(self, idx: int) -> None:
        if getattr(self, "_loading_ui", False) or idx < 0:
            return
        sel = str(self.cmb_mic.itemData(idx) or "").strip()
        cfg = self.get_cfg()
        cfg.setdefault("audio", {})["selected_device"] = sel
        if self.switch_mic_cb is not None:
            self.switch_mic_cb(sel)
        self.save_cfg()
        self.load_overview_data()

    def _on_click_relaunch_admin(self) -> None:
        if self.relaunch_admin_cb is not None:
            self.relaunch_admin_cb()

    def _on_create_desktop_shortcut(self) -> None:
        ok, msg = create_desktop_shortcut(self.project_dir)
        if ok:
            QMessageBox.information(self, "快捷方式已生成", msg)
        else:
            QMessageBox.warning(self, "提示", msg)

    def _change_close_action(self, index: int) -> None:
        if not self._loading_ui and index >= 0:
            self.get_cfg().setdefault("ui", {})["close_action"] = self.close_action.itemData(index)
            self.save_cfg()

    def _on_toggle_autostart(self, checked: bool) -> None:
        if getattr(self, "_loading_ui", False):
            return
        try:
            set_autostart_enabled(checked, self.project_dir)
        except Exception as exc:
            self.tog_autostart.blockSignals(True)
            self.tog_autostart.setChecked(is_autostart_enabled())
            self.tog_autostart.blockSignals(False)
            QMessageBox.warning(self, "开机自启设置失败", str(exc))

    def load_llm_data(self) -> None:
        cfg = self.get_cfg()
        llm = cfg.get("llm", {})
        prov = str(llm.get("active_provider", "cloud")).lower()

        cloud = llm.get("cloud", {})
        self.edt_cloud_url.setText(str(cloud.get("base_url", "https://api.deepseek.com/v1")))
        self._sync_cloud_label(self.edt_cloud_url.text())
        self.edt_cloud_key.setText(str(cloud.get("api_key", "")))
        self.edt_cloud_model.setText(str(cloud.get("model", "deepseek-flash")))

        local = llm.get("local", {})
        self.edt_local_url.setText(str(local.get("base_url", "http://127.0.0.1:11434/v1")))
        self.edt_local_model.setText(str(local.get("model", "qwen2.5:3b")))

        self._active_prov_draft = prov
        self.tog_use_local.blockSignals(True)
        self.tog_use_local.setChecked(prov == "local")
        self.tog_use_local.blockSignals(False)
        self.btn_adv_local.blockSignals(True)
        self.btn_adv_local.setChecked(prov == "local")
        self.btn_adv_local.blockSignals(False)
        self._toggle_advanced_local(prov == "local")
        self.cloud_card.setEnabled(prov != "local")

    def _toggle_advanced_local(self, expanded: bool) -> None:
        self.local_card.setVisible(expanded)
        self.btn_adv_local.setText(
            "高级：接入本地离线模型 (Ollama) ▾" if expanded else "高级：接入本地离线模型 (Ollama) ▸"
        )

    def _on_toggle_use_local(self, checked: bool) -> None:
        self._active_prov_draft = "local" if checked else "cloud"
        self.cloud_card.setEnabled(not checked)
        self.get_cfg().setdefault("llm", {})["active_provider"] = self._active_prov_draft
        self.save_cfg()

    def _apply_cloud_preset(self, preset_name: str) -> None:
        info = PROVIDER_PRESETS.get(preset_name)
        if not info:
            return
        self.edt_cloud_key.clear()
        self.lbl_test_result.clear()
        self.edt_cloud_url.setText(info["base_url"])
        self.edt_cloud_model.setText(info["model"])
        self.edt_cloud_key.setPlaceholderText(info["placeholder"])

    def _sync_cloud_label(self, url):
        name = preset_for_url(url)
        blocked = self.cmb_preset.blockSignals(True)
        self.cmb_preset.setCurrentText(name)
        self.cmb_preset.blockSignals(blocked)
        self.edt_cloud_key.setPlaceholderText(PROVIDER_PRESETS[name]["placeholder"])

    def _on_url_edited(self, url):
        self.edt_cloud_key.clear()
        self.lbl_test_result.clear()
        self._sync_cloud_label(url)

    def _save_llm_settings(self, silent: bool = False) -> None:
        cfg = self.get_cfg()
        llm = cfg.setdefault("llm", {})
        llm["active_provider"] = getattr(self, "_active_prov_draft", "cloud")

        cloud = llm.setdefault("cloud", {})
        if llm["active_provider"] == "cloud":
            cloud["base_url"] = self.edt_cloud_url.text().strip()
            cloud["api_key"] = self.edt_cloud_key.text().strip()
            cloud["model"] = self.edt_cloud_model.text().strip()

        local = llm.setdefault("local", {})
        local["base_url"] = self.edt_local_url.text().strip()
        local["model"] = self.edt_local_model.text().strip()

        self.save_cfg()
        if not silent:
            self.lbl_test_result.setText("已保存，新配置立即生效。")

    def _test_llm_connection(self) -> None:
        prov = getattr(self, "_active_prov_draft", "cloud")
        if prov == "cloud":
            base_url = self.edt_cloud_url.text().strip().rstrip("/")
            model = self.edt_cloud_model.text().strip()
            api_key = self.edt_cloud_key.text().strip()
            if not api_key:
                self.lbl_test_result.setText("请先填写所选平台的密钥。留空时仅使用离线转写。")
                return
        else:
            base_url = self.edt_local_url.text().strip().rstrip("/")
            model = self.edt_local_model.text().strip()
            api_key = self.get_cfg().get("llm", {}).get("local", {}).get("api_key", "")
        if not base_url or not model:
            self.lbl_test_result.setText("请填写接口地址和模型名称。")
            return

        self.btn_test_llm.setEnabled(False)
        self.lbl_test_result.setText("正在测试连通性…")

        def worker():
            t0 = time.perf_counter()
            try:
                headers = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "去除口水词并折叠改口，只输出最终一句话。"},
                        {"role": "user", "content": "呃明天下午三点…哦不对四点跟客户开会"},
                    ],
                    "temperature": 0.1,
                }
                with httpx.Client(timeout=10.0, trust_env=(prov != "local")) as client:
                    r = client.post(f"{base_url}/chat/completions", json=payload, headers=headers)
                    r.raise_for_status()
                    out = r.json()["choices"][0]["message"]["content"].strip()
                ms = int((time.perf_counter() - t0) * 1000)
                self._test_sig.finished.emit(True, f"测试成功（{ms} 毫秒），请保存配置。示例输出：「{out}」")
            except Exception as exc:
                self._test_sig.finished.emit(False, f"连接失败：{exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_api_test_done(self, ok: bool, msg: str) -> None:
        self.btn_test_llm.setEnabled(True)
        self.lbl_test_result.setText(msg)

    def load_hotwords_data(self) -> None:
        data = {}
        if self.hotwords_path.exists():
            try:
                data = yaml.safe_load(self.hotwords_path.read_text(encoding="utf-8")) or {}
            except Exception:
                data = {}
        self._hw_raw_data = data
        reps: dict = data.get("replacements") or {}
        self.tbl_hotwords.setRowCount(0)
        for wrong, right in reps.items():
            r = self.tbl_hotwords.rowCount()
            self.tbl_hotwords.insertRow(r)
            self.tbl_hotwords.setItem(r, 0, QTableWidgetItem(str(wrong)))
            self.tbl_hotwords.setItem(r, 1, QTableWidgetItem(str(right)))

        glossary = data.get("glossary") or []
        self.txt_glossary.setPlainText("\n".join(str(x) for x in glossary))

    def _add_hotword_row(self) -> None:
        r = self.tbl_hotwords.rowCount()
        self.tbl_hotwords.insertRow(r)
        self.tbl_hotwords.setItem(r, 0, QTableWidgetItem(""))
        self.tbl_hotwords.setItem(r, 1, QTableWidgetItem(""))
        self.tbl_hotwords.scrollToBottom()
        self.tbl_hotwords.editItem(self.tbl_hotwords.item(r, 0))

    def _del_hotword_row(self) -> None:
        row = self.tbl_hotwords.currentRow()
        if row >= 0:
            self.tbl_hotwords.removeRow(row)

    def _save_hotwords_ui(self) -> None:
        reps = {}
        for r in range(self.tbl_hotwords.rowCount()):
            w_item = self.tbl_hotwords.item(r, 0)
            c_item = self.tbl_hotwords.item(r, 1)
            w = w_item.text().strip() if w_item else ""
            c = c_item.text().strip() if c_item else ""
            if w and c:
                reps[w] = c

        glossary = [line.strip() for line in self.txt_glossary.toPlainText().splitlines() if line.strip()]
        data = getattr(self, "_hw_raw_data", {})
        data["replacements"] = reps
        data["glossary"] = glossary
        if "filler_words" not in data:
            data["filler_words"] = ["呃，", "呃、", "呃 ", "啊，", "嗯，", "那个，"]

        self.hotwords_path.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        self.reload_hotwords_cb()
        QMessageBox.information(self, "保存成功", f"已保存 {len(reps)} 条专属热词纠偏规则，立即生效。")

    def refresh_history_list(self) -> None:
        self.lst_history.clear()
        for item in self.get_history():
            self.lst_history.addItem(QListWidgetItem(item))

    def _copy_selected_history(self) -> None:
        cur = self.lst_history.currentItem()
        if cur:
            self._copy_hist_item(cur.text())

    def _copy_hist_item(self, text: str) -> None:
        if text:
            pyperclip.copy(text)
            QMessageBox.information(self, "已复制", "该条语音文本已复制到剪贴板。")