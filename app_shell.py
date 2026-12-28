"""SUNSEE v3.0 Frameless Unified Single-Stage Window Shell.
- Eliminates the ugly native Windows system titlebar and duplicate headers.
- Eliminates multi-window pop-up chaos: Home (500x344), Meeting (1140x720), and Settings (1000x680)
  all live inside ONE rounded frameless stage that smoothly animates its size around its center!
- Consistent window controls (⚙ / – / ×) with unified CloseChoiceDialog (Minimize to Tray vs Quit).
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEasingCurve, QPoint, QRect, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dashboard_ui import SettingsPanel, preset_for_url
from meeting_window import MeetingPanel
from platform_bridge import DEFAULT_TRIGGER_KEY, describe_trigger_spec, get_bundle_resource_dir
from theme import (
    CloseChoiceDialog,
    build_dashboard_qss,
    get_palette,
    make_nav_icon,
)


class _ActionTile(QFrame):
    """Tactile borderless action card on the Home view."""

    def __init__(
        self,
        icon_kind: str,
        title: str,
        subtitle: str,
        on_click: Callable[[], None],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("ActionTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon_kind = icon_kind
        self._on_click = on_click

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 18)
        lay.setSpacing(0)

        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(36, 36)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_lbl.setObjectName("TileIconBadge")
        lay.addWidget(self.icon_lbl)
        lay.addSpacing(14)

        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("TileTitle")
        lay.addWidget(self.title_lbl)
        lay.addSpacing(5)

        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setObjectName("TileSub")
        self.sub_lbl.setWordWrap(True)
        lay.addWidget(self.sub_lbl)
        lay.addStretch(1)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self._on_click()
        super().mouseReleaseEvent(event)

    def set_subtitle(self, text: str) -> None:
        self.sub_lbl.setText(text)

    def refresh_icon(self, color_hex: str) -> None:
        ic = make_nav_icon(self._icon_kind, color_hex, 20)
        self.icon_lbl.setPixmap(ic.pixmap(20, 20))


class _TitleBar(QFrame):
    """Custom draggable frameless titlebar integrated into the rounded shell."""

    def __init__(self, host_window: QWidget, icon: QIcon):
        super().__init__(host_window)
        self.setObjectName("TitleBar")
        self._host = host_window
        self._drag_offset: QPoint | None = None
        self.setFixedHeight(52)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 10, 14, 6)
        lay.setSpacing(8)

        self.btn_back = QPushButton("← 返回")
        self.btn_back.setProperty("class", "TopBackBtn")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setVisible(False)
        lay.addWidget(self.btn_back)

        self.logo_lbl = QLabel()
        self.logo_lbl.setFixedSize(28, 28)
        png_path = get_bundle_resource_dir() / "assets" / "sunsee.png"
        if png_path.exists():
            pm = QPixmap(str(png_path)).scaled(
                56, 56,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            pm.setDevicePixelRatio(2.0)
            self.logo_lbl.setPixmap(pm)
        else:
            self.logo_lbl.setPixmap(icon.pixmap(28, 28))
        lay.addWidget(self.logo_lbl)

        b_col = QVBoxLayout()
        b_col.setSpacing(0)
        self.lbl_brand = QLabel("SUNSEE")
        self.lbl_brand.setObjectName("BrandTitle")
        self.lbl_sub = QLabel("声息")
        self.lbl_sub.setObjectName("BrandSub")
        b_col.addWidget(self.lbl_brand)
        b_col.addWidget(self.lbl_sub)
        lay.addLayout(b_col)

        lay.addStretch(1)

        self.btn_gear = QPushButton()
        self.btn_gear.setProperty("class", "WinCtrlBtn")
        self.btn_gear.setFixedSize(32, 32)
        self.btn_gear.setIconSize(QSize(17, 17))
        self.btn_gear.setToolTip("设置")
        self.btn_gear.setCursor(Qt.CursorShape.PointingHandCursor)
        lay.addWidget(self.btn_gear)

        self.btn_min = QPushButton()
        self.btn_min.setProperty("class", "WinCtrlBtn")
        self.btn_min.setFixedSize(32, 32)
        self.btn_min.setIconSize(QSize(15, 15))
        self.btn_min.setToolTip("最小化到任务栏")
        self.btn_min.setCursor(Qt.CursorShape.PointingHandCursor)
        lay.addWidget(self.btn_min)

        self.btn_close = QPushButton()
        self.btn_close.setProperty("class", "WinCloseBtn")
        self.btn_close.setFixedSize(32, 32)
        self.btn_close.setIconSize(QSize(15, 15))
        self.btn_close.setToolTip("关闭")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        lay.addWidget(self.btn_close)

    def refresh_icons(self, pal: dict[str, str]) -> None:
        col = pal["text_secondary"]
        self.btn_gear.setIcon(make_nav_icon("gear", col, 17))
        self.btn_min.setIcon(make_nav_icon("minus", col, 15))
        self.btn_close.setIcon(make_nav_icon("close", col, 15))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self._host.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._host.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class SunseeAppWindow(QWidget):
    """Unified Frameless Rounded Single-Stage Window (Home <-> Meeting <-> Settings)."""

    VIEW_HOME = 0
    VIEW_MEETING = 1
    VIEW_SETTINGS = 2

    STAGE_SIZES = {
        VIEW_HOME: QSize(512, 344),
        VIEW_MEETING: QSize(1140, 720),
        VIEW_SETTINGS: QSize(990, 748),
    }
    SHADOW_MARGIN = 12

    def __init__(
        self,
        project_dir: Path,
        icon: QIcon,
        get_cfg: Callable[[], dict],
        save_cfg: Callable[[], None],
        get_mic_name: Callable[[], str],
        get_history: Callable[[], list[str]],
        reload_hotwords_cb: Callable[[], None],
        start_key_capture_cb: Callable[[Callable[[object], None]], None],
        meeting_recorder,
        on_activate_dictation_capsule: Callable[[], None],
        on_palette_changed: Callable[[dict[str, str]], None],
        on_quit_app: Callable[[], None],
        switch_mic_cb: Callable[[str], str] | None = None,
        relaunch_admin_cb: Callable[[], None] | None = None,
    ):
        super().__init__(
            None,
            Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("SUNSEE · 声息")
        self.setWindowIcon(icon)

        self.project_dir = project_dir
        self.get_cfg = get_cfg
        self.save_cfg = save_cfg
        self.get_mic_name = get_mic_name
        self.on_activate_dictation_capsule = on_activate_dictation_capsule
        self.on_palette_changed = on_palette_changed
        self.on_quit_app = on_quit_app

        self._prev_view = self.VIEW_HOME
        self._current_palette_name = ""
        self._anim: QVariantAnimation | None = None
        self._centered_once = False

        outer = QVBoxLayout(self)
        m = self.SHADOW_MARGIN
        outer.setContentsMargins(m, m, m, m)
        outer.setSpacing(0)

        self.card = QFrame()
        self.card.setObjectName("ShellCard")
        self.shadow = QGraphicsDropShadowEffect(self.card)
        self.shadow.setBlurRadius(28)
        self.shadow.setOffset(0, 8)
        self.shadow.setColor(QColor(0, 0, 0, 95))
        self.card.setGraphicsEffect(self.shadow)
        outer.addWidget(self.card)

        card_lay = QVBoxLayout(self.card)
        card_lay.setContentsMargins(0, 0, 0, 0)
        card_lay.setSpacing(0)

        # Seamless Top Titlebar
        self.titlebar = _TitleBar(self, icon)
        self.titlebar.btn_back.clicked.connect(self._on_back_clicked)
        self.titlebar.btn_gear.clicked.connect(lambda: self.navigate_to(self.VIEW_SETTINGS))
        self.titlebar.btn_min.clicked.connect(self.showMinimized)
        self.titlebar.btn_close.clicked.connect(self._on_close_clicked)
        card_lay.addWidget(self.titlebar)

        self.top_divider = QFrame()
        self.top_divider.setProperty("class", "RowDivider")
        self.top_divider.setFrameShape(QFrame.Shape.HLine)
        card_lay.addWidget(self.top_divider)

        # 3-Stage Stack
        self.stack = QStackedWidget()
        self.home_page = self._build_home_view()
        self.meeting_panel = MeetingPanel(meeting_recorder, get_cfg)
        self.settings_panel = SettingsPanel(
            project_dir=project_dir,
            get_cfg=get_cfg,
            save_cfg=self._save_and_refresh_home,
            get_mic_name=get_mic_name,
            get_history=get_history,
            reload_hotwords_cb=reload_hotwords_cb,
            start_key_capture_cb=start_key_capture_cb,
            on_theme_selected=lambda mode: self.apply_theme_mode(mode, save=True),
            switch_mic_cb=switch_mic_cb,
            relaunch_admin_cb=relaunch_admin_cb,
        )

        self.stack.addWidget(self.home_page)       # 0
        self.stack.addWidget(self.meeting_panel)   # 1
        self.stack.addWidget(self.settings_panel)  # 2
        card_lay.addWidget(self.stack, 1)

        # Auto theme watcher (60s check for OS change or 07:00/19:00 schedule)
        self._theme_timer = QTimer(self)
        self._theme_timer.setInterval(60_000)
        self._theme_timer.timeout.connect(self._check_auto_theme)
        self._theme_timer.start()

        # Set initial compact Home size
        self._sync_stack_size_policies(self.VIEW_HOME)
        init_sz = self._window_size_for(self.VIEW_HOME)
        self.resize(init_sz)
        self.apply_theme_mode(save=False)
        self._sync_topbar_for_view(self.VIEW_HOME)
        self.refresh_home_data()

    def _window_size_for(self, view_idx: int) -> QSize:
        base = self.STAGE_SIZES[view_idx]
        pad = self.SHADOW_MARGIN * 2
        return QSize(base.width() + pad, base.height() + pad)

    def _build_home_view(self) -> QWidget:
        w = QWidget()
        w.setObjectName("PageCanvas")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(22, 16, 22, 18)
        lay.setSpacing(16)

        tiles = QHBoxLayout()
        tiles.setSpacing(14)

        self.tile_dictate = _ActionTile(
            icon_kind="sparkle",
            title="语音输入",
            subtitle="语音输入已就绪\n按住热键在任意软件说话",
            on_click=self._on_click_dictation,
        )
        self.tile_meeting = _ActionTile(
            icon_kind="mic",
            title="会议记录",
            subtitle="智能断句与电脑内录\n结束自动生成结构化纪要",
            on_click=lambda: self.navigate_to(self.VIEW_MEETING),
        )
        tiles.addWidget(self.tile_dictate, 1)
        tiles.addWidget(self.tile_meeting, 1)
        lay.addLayout(tiles, 1)

        foot = QHBoxLayout()
        foot.setContentsMargins(4, 0, 4, 0)
        foot.setSpacing(7)
        dot = QLabel("●")
        dot.setStyleSheet("color: #FF5424; font-size: 9px;")
        self.lbl_home_status = QLabel("就绪")
        self.lbl_home_status.setProperty("class", "HintLabel")
        foot.addWidget(dot)
        foot.addWidget(self.lbl_home_status, 1)
        lay.addLayout(foot)
        return w

    def _save_and_refresh_home(self) -> None:
        self.save_cfg()
        self.refresh_home_data()

    def refresh_home_data(self) -> None:
        cfg = self.get_cfg()
        hk = describe_trigger_spec(str(cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY)))
        short_hk = hk.split("（")[0].split("(")[0].strip()
        self.tile_dictate.set_subtitle(f"语音输入已就绪\n按住 {short_hk} 说话即上屏")
        self.tile_meeting.set_subtitle("气口智能断句 · 电脑内录\n结束自动生成纪要并归档")

        mic = self.get_mic_name()
        prov = str(cfg.get("llm", {}).get("active_provider", "cloud")).lower()
        cloud = cfg.get("llm", {}).get("cloud", {})
        ai_txt = "本地模型"
        if prov == "cloud":
            ai_txt = (preset_for_url(cloud.get("base_url", "")).split(" · ")[0] + " 已配置"
                      if str(cloud.get("api_key", "")).strip() else "未配置个人密钥")
        self.lbl_home_status.setText(f"{mic}  ·  {ai_txt}")

    def _on_click_dictation(self) -> None:
        self.hide()
        self.on_activate_dictation_capsule()

    def _sync_topbar_for_view(self, view_idx: int) -> None:
        is_home = view_idx == self.VIEW_HOME
        self.titlebar.btn_back.setVisible(not is_home)
        self.titlebar.logo_lbl.setVisible(is_home)
        self.top_divider.setVisible(not is_home)
        self.titlebar.btn_gear.setVisible(view_idx != self.VIEW_SETTINGS)

        if view_idx == self.VIEW_HOME:
            self.titlebar.lbl_brand.setText("SUNSEE")
            self.titlebar.lbl_sub.setText("声息")
            self.titlebar.lbl_sub.setVisible(True)
        elif view_idx == self.VIEW_MEETING:
            self.titlebar.lbl_brand.setText("会议记录")
            self.titlebar.lbl_sub.setVisible(False)
        else:
            self.titlebar.lbl_brand.setText("设置")
            self.titlebar.lbl_sub.setVisible(False)

    def _on_back_clicked(self) -> None:
        if self.stack.currentIndex() == self.VIEW_SETTINGS and self._prev_view == self.VIEW_MEETING:
            self.navigate_to(self.VIEW_MEETING)
        else:
            self.navigate_to(self.VIEW_HOME)

    def _sync_stack_size_policies(self, active_idx: int) -> None:
        for i in range(self.stack.count()):
            w = self.stack.widget(i)
            if i == active_idx:
                w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            else:
                w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.stack.updateGeometry()
        self.card.layout().activate()
        self.layout().activate()

    def navigate_to(self, view_idx: int, settings_tab: int = 0, animate: bool = True) -> None:
        cur = self.stack.currentIndex()
        if view_idx == self.VIEW_SETTINGS and cur != self.VIEW_SETTINGS:
            self._prev_view = cur

        if view_idx == self.VIEW_HOME:
            self.refresh_home_data()
        elif view_idx == self.VIEW_MEETING:
            self.meeting_panel.refresh_archives()
        elif view_idx == self.VIEW_SETTINGS:
            self.settings_panel.switch_page(settings_tab)

        self._sync_topbar_for_view(view_idx)
        self._sync_stack_size_policies(view_idx)
        self.stack.setCurrentIndex(view_idx)

        target_sz = self._window_size_for(view_idx)
        if not animate or not self.isVisible():
            self._resize_around_center(target_sz)
            return

        if self._anim is not None:
            self._anim.stop()

        start_rect = self.geometry()
        center = start_rect.center()
        end_rect = QRect(0, 0, target_sz.width(), target_sz.height())
        end_rect.moveCenter(center)
        end_rect = self._clamp_to_screen(end_rect)

        anim = QVariantAnimation(self)
        anim.setDuration(190)
        anim.setStartValue(start_rect)
        anim.setEndValue(end_rect)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(lambda val: self.setGeometry(val))
        self._anim = anim
        anim.start()

    def _clamp_to_screen(self, rect: QRect) -> QRect:
        screen = QApplication.primaryScreen()
        if not screen:
            return rect
        avail = screen.availableGeometry()
        x = max(avail.left(), min(rect.x(), avail.right() - rect.width()))
        y = max(avail.top(), min(rect.y(), avail.bottom() - rect.height()))
        return QRect(x, y, rect.width(), rect.height())

    def _resize_around_center(self, target_sz: QSize) -> None:
        screen = QApplication.primaryScreen()
        if not self._centered_once and screen is not None:
            avail = screen.availableGeometry()
            r = QRect(0, 0, target_sz.width(), target_sz.height())
            r.moveCenter(avail.center())
            self.setGeometry(r)
            self._centered_once = True
            return
        r = QRect(0, 0, target_sz.width(), target_sz.height())
        r.moveCenter(self.geometry().center())
        self.setGeometry(self._clamp_to_screen(r))

    def show_view(self, view_idx: int = VIEW_HOME, settings_tab: int = 0) -> None:
        self.apply_theme_mode(save=False)
        was_visible = self.isVisible()
        self.navigate_to(view_idx, settings_tab=settings_tab, animate=was_visible)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def load_overview_data(self) -> None:
        self.refresh_home_data()
        self.settings_panel.load_overview_data()

    def apply_theme_mode(self, mode: str | None = None, save: bool = True) -> None:
        cfg = self.get_cfg()
        if mode is None:
            mode = str(cfg.get("ui", {}).get("theme_mode", "time"))
        if save:
            cfg.setdefault("ui", {})["theme_mode"] = mode
            self.save_cfg()

        pal = get_palette(mode)
        self._current_palette_name = pal["name"]
        self.shadow.setColor(QColor(0, 0, 0, 125 if pal["name"] == "dark" else 42))
        self.setStyleSheet(build_dashboard_qss(pal))

        self.titlebar.refresh_icons(pal)
        self.tile_dictate.refresh_icon(pal["accent_text"])
        self.tile_meeting.refresh_icon(pal["accent_text"])
        self.meeting_panel.apply_palette(pal)
        self.settings_panel.apply_palette(pal)
        self.settings_panel.seg_theme.blockSignals(True)
        self.settings_panel.seg_theme.set_value(mode)
        self.settings_panel.seg_theme.blockSignals(False)

        self.on_palette_changed(pal)

    def _check_auto_theme(self) -> None:
        mode = str(self.get_cfg().get("ui", {}).get("theme_mode", "time"))
        if mode in ("system", "time"):
            pal = get_palette(mode)
            if pal["name"] != self._current_palette_name:
                self.apply_theme_mode(mode=mode, save=False)

    def _on_close_clicked(self) -> None:
        pal = get_palette(str(self.get_cfg().get("ui", {}).get("theme_mode", "time")))
        dlg = CloseChoiceDialog(pal, self)
        dlg.exec()
        if dlg.choice == "tray":
            self.hide()
        elif dlg.choice == "quit":
            self.hide()
            self.on_quit_app()

    def closeEvent(self, event) -> None:
        event.ignore()
        self.hide()