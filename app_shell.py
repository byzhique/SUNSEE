"""Resizable SUNSEE home, meeting and settings window."""
from __future__ import annotations

from math import sin, pi
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPropertyAnimation, QEasingCurve, QElapsedTimer, QRectF, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QRegion, QFont, QColor, QIcon, QPixmap, QPainter, QPen, QLinearGradient, QRadialGradient, QPainterPath
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget, QScrollArea,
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


class _ShellCard(QFrame):
    home = True
    dark = False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
        path = QPainterPath()
        path.addRoundedRect(rect, 26, 26)
        painter.setClipPath(path)
        base = QColor("#181b23" if self.dark else "#f6f7fb")
        base.setAlpha(250)
        painter.fillPath(path, base)
        for x, y, radius, tint in [
            (0.06, 0.46, 0.62, "#ff9568"),
            (0.97, 0.83, 0.66, "#87b7ff"),
            (0.57, 0.95, 0.46, "#cfb3fb"),
        ]:
            glow = QRadialGradient(x * rect.width(), y * rect.height(), radius * rect.width())
            color = QColor(tint)
            color.setAlpha(38 if self.dark else 54)
            glow.setColorAt(0, color)
            color.setAlpha(0)
            glow.setColorAt(1, color)
            painter.fillPath(path, glow)
        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 48 if self.dark else 220), 1))
        painter.drawPath(path)
        painter.end()


def _glass_fill(top, bottom, dark):
    fill = QLinearGradient(0, top, 0, bottom)
    fill.setColorAt(0, QColor(255, 255, 255, 40 if dark else 216))
    fill.setColorAt(1, QColor(255, 255, 255, 15 if dark else 110))
    return fill


class _DictationDemo(QWidget):
    """Illustrate the shortcut without touching the audio stream or input focus."""
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(82)
        self.setAccessibleName("按住快捷键说话，松开后文字出现在光标处的演示")
        self.colors = get_palette("light")
        self.key = "鼠标中键"
        self.mouse = True
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=16)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.update)

    def showEvent(self, event):
        self.clock.start()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()

    def paintEvent(self, event):
        t = self.clock.elapsed() % 5600 / 1000
        held = 0.45 <= t < 2.65
        colors = self.colors
        dark = colors["name"] == "dark"
        accent = QColor(colors["accent"])
        ink = QColor(colors["text"])
        line = QColor(255, 255, 255, 56 if dark else 230)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        scale = min(self.width() / 400, self.height() / 98, 1.65)
        painter.scale(scale, scale)

        def box(x, y, width, height, radius, fill, stroke=None):
            painter.setPen(QPen(stroke, 1) if stroke else Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(QRectF(x, y, width, height), radius, radius)

        def label(text, rect, size, color):
            font = painter.font()
            font.setPixelSize(size)
            painter.setFont(font)
            painter.setPen(color)
            painter.drawText(rect, Qt.AlignCenter, text)

        face = QLinearGradient(0, -33, 0, 35)
        face.setColorAt(0, QColor("#474950" if dark else "#ffffff"))
        face.setColorAt(1, QColor("#292b31" if dark else "#e9e8e5"))
        edge = QColor("#606269" if dark else "#d4d2d4")
        if self.mouse:
            box(-170, -29, 46, 68, 23, QColor(34, 39, 58, 14))
            box(-170, -34, 46, 68, 23, face, edge)
            box(-147.5, -34, 1, 31, 0, edge)
            if held:
                radius = 10 + 9 * ((t - 0.45) % 1)
                painter.setPen(QPen(QColor(255, 84, 36, int(150 * (19-radius)/9)), 1.5))
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(QRectF(-147-radius, -17-radius, radius*2, radius*2))
            box(-151, -25 + int(held)*2, 8, 16, 4, accent if held else QColor(colors["text_muted"]))
        else:
            box(-193, -20, 92, 45, 11, edge)
            key_rect = QRectF(-193, -24 + int(held)*4, 92, 44)
            box(key_rect.x(), key_rect.y(), 92, 44, 11, accent if held else face, edge)
            label(self.key, key_rect, min(14, 82 // max(1, len(self.key))), QColor("white") if held else ink)

        for x in (-87, -80, -73):
            box(x, -1.5, 3, 3, 1.5, edge)
        for spread in range(1, 6):
            box(-58-spread, -21-spread, 242+2*spread, 48+2*spread,
                20+spread, QColor(20, 28, 55, 5 if dark else 2))
        box(-58, -24, 242, 48, 20, _glass_fill(-24, 24, dark), line)
        if held:
            wave = QColor("#b0bed4" if dark else "#7688a2")
            strength = min(1.0, (t - 0.45) / 0.25, (2.65 - t) / 0.25)
            for i in range(27):
                envelope = sin(pi * i / 26)
                pulse = (0.5 + 0.5 * sin(8*t - i*0.48)) * (0.7 + 0.3*sin(11*t + i))
                height = 3 + envelope * strength * (6 + 21*pulse)
                wave.setAlphaF(0.35 + 0.58 * envelope)
                box(-16.5 + i*6, -height/2, 3, height, 1.5, wave)
        else:
            phrase = "明天就是周五了哦~"
            text = phrase[:max(0, int((t-2.65)*10))] if t < 5.25 else ""
            font = painter.font()
            font.setPixelSize(17)
            painter.setFont(font)
            painter.setPen(ink)
            painter.drawText(QRectF(-33, -23, 206, 46), Qt.AlignLeft | Qt.AlignVCenter, text)
            width = painter.fontMetrics().horizontalAdvance(text)
            if t < 3.7 or int(t*3) % 2:
                box(-30 + width, -10, 2, 20, 1, accent)
        painter.end()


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
        self.lbl_brand = _PageTitle("SUNSEE")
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


class _ResizeGrip(QWidget):
    """A drag target in the border of the frameless workspace."""
    def __init__(self, window, side):
        super().__init__(window)
        self.side = side
        self.origin = None
        self.setCursor(Qt.SizeFDiagCursor if side in ('nw','se') else
                       Qt.SizeBDiagCursor if side in ('sw','ne') else
                       Qt.SizeHorCursor if side in ('w','e') else Qt.SizeVerCursor)
        self.hide()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        w = self.window()
        self.origin = event.globalPosition().toPoint()
        self.start = w.geometry()
        self.area = w._work_area()
        minimum = QSize(404, 338) if w.stack.currentIndex() == w.VIEW_HOME else QSize(650, 440)
        self.minimum = minimum.boundedTo(self.area.size())

    def mouseMoveEvent(self, event):
        if self.origin is None or not event.buttons() & Qt.LeftButton:
            return
        w = self.window()
        delta = event.globalPosition().toPoint() - self.origin
        r, a = QRect(self.start), self.area
        mw, mh = self.minimum.width(), self.minimum.height()
        if 'w' in self.side:
            r.setLeft(max(a.left(), min(r.right()-mw+1, r.left()+delta.x())))
        if 'e' in self.side:
            r.setRight(min(a.right(), max(r.left()+mw-1, r.right()+delta.x())))
        if 'n' in self.side:
            r.setTop(max(a.top(), min(r.bottom()-mh+1, r.top()+delta.y())))
        if 's' in self.side:
            r.setBottom(min(a.bottom(), max(r.top()+mh-1, r.bottom()+delta.y())))
        w.setGeometry(w._clamp_to_screen(r))
        w._preferred_sizes[w.stack.currentIndex()] = w.size()

    def mouseReleaseEvent(self, event):
        self.origin = None


class _PageTitle(QLabel):
    def paintEvent(self, event):
        if self.text() != "SUNSEE":
            return super().paintEvent(event)
        font = QFont("Segoe UI")
        font.setPixelSize(16)
        font.setWeight(QFont.Bold)
        font.setLetterSpacing(QFont.AbsoluteSpacing, 1.15)
        font.setHintingPreference(QFont.PreferNoHinting)
        outline = QPainterPath()
        outline.addText(0, 0, font, self.text())
        bounds = outline.boundingRect()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(1 - bounds.left(), self.height()/2 - bounds.center().y())
        painter.fillPath(outline, self.palette().windowText())


class _Workspace(QScrollArea):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if isinstance(self.widget(), SettingsPanel):
            # Extend the scrolling surface to the shell edge, clipping only its feet.
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()).adjusted(1, -26, -1, -1), 25, 25)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        if isinstance(self.widget(), (MeetingPanel, SettingsPanel)):
            self.widget().fit_viewport(self.viewport().width())


class SunseeAppWindow(QWidget):
    """Unified Frameless Rounded Single-Stage Window (Home <-> Meeting <-> Settings)."""

    VIEW_HOME = 0
    VIEW_MEETING = 1
    VIEW_SETTINGS = 2

    STAGE_SIZES = {
        VIEW_HOME: QSize(488, 356),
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
        notify_tray: Callable[[str, str], None] | None = None,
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
        self.notify_tray = notify_tray

        self._prev_view = self.VIEW_HOME
        self._current_palette_name = ""
        self._centered_once = False

        outer = QVBoxLayout(self)
        m = self.SHADOW_MARGIN
        outer.setContentsMargins(m, m, m, m)
        outer.setSpacing(0)

        self.card = _ShellCard()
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
        self.transition = QPropertyAnimation(self, b"windowOpacity", self)
        self.transition.setDuration(165)
        self.transition.setEasingCurve(QEasingCurve.OutCubic)
        self.transition.setStartValue(0.66)
        self.transition.setEndValue(1.0)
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
        for panel in (self.meeting_panel, self.settings_panel):
            view = _Workspace()
            view.setFrameShape(QFrame.Shape.NoFrame)
            view.setWidgetResizable(True)
            view.setStyleSheet('QScrollArea {background: transparent;} QScrollBar:horizontal {height: 12px;}')
            view.setWidget(panel)
            self.stack.addWidget(view)
        card_lay.addWidget(self.stack, 1)

        # Auto theme watcher (60s check for OS change or 07:00/19:00 schedule)
        self._theme_timer = QTimer(self)
        self._theme_timer.setInterval(60_000)
        self._theme_timer.timeout.connect(self._check_auto_theme)
        self._theme_timer.start()

        self._preferred_sizes = {}
        self._grips = [_ResizeGrip(self, side) for side in ('n','s','e','w','nw','ne','sw','se')]
        for grip in self._grips:
            grip.show()
        self._sync_stack_size_policies(self.VIEW_HOME)
        init_sz = self._window_size_for(self.VIEW_HOME)
        self.resize(init_sz)
        self.apply_theme_mode(save=False)
        self._sync_topbar_for_view(self.VIEW_HOME)
        self.refresh_home_data()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, '_grips'):
            return
        w,h = self.width(),self.height()
        m,k = self.SHADOW_MARGIN+1,19
        for grip in self._grips:
            side = grip.side
            b = k if len(side)==2 else m
            x = w-b if 'e' in side else 0 if 'w' in side else k
            y = h-b if 's' in side else 0 if 'n' in side else k
            grip.setGeometry(x,y,b if x != k else w-2*k,b if y != k else h-2*k)
            grip.raise_()

    def _window_size_for(self, view_idx: int) -> QSize:
        if view_idx in self._preferred_sizes:
            return self._preferred_sizes[view_idx]
        base = self.STAGE_SIZES[view_idx]
        pad = self.SHADOW_MARGIN * 2
        return QSize(base.width() + pad, base.height() + pad)

    def _build_home_view(self) -> QWidget:
        w = QWidget()
        w.setObjectName("PageCanvas")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(32, 8, 32, 20)
        lay.setSpacing(0)
        lay.addSpacing(9)

        status = QHBoxLayout()
        status.setSpacing(10)
        status.addStretch()
        dot = QFrame()
        dot.setFixedSize(10, 10)
        dot.setObjectName("ReadyDot")
        status.addWidget(dot, 0, Qt.AlignVCenter)
        self.ready_title = QLabel("语音输入已就绪")
        self.ready_title.setObjectName("ReadyTitle")
        status.addWidget(self.ready_title)
        status.addStretch()
        lay.addLayout(status)
        lay.addSpacing(10)

        self.dictation_hint = QLabel()
        self.dictation_hint.setObjectName("DictationHint")
        self.dictation_hint.setAlignment(Qt.AlignCenter)
        self.dictation_hint.setWordWrap(True)
        lay.addWidget(self.dictation_hint)
        self.demo = _DictationDemo()
        lay.addWidget(self.demo, 1)

        actions = QHBoxLayout()
        actions.setSpacing(16)
        actions.setAlignment(Qt.AlignCenter)
        self.tile_dictate = QPushButton(" 隐藏到托盘")
        self.tile_dictate.clicked.connect(self._hide_to_tray)
        self.tile_meeting = QPushButton(" 会议记录")
        self.tile_meeting.clicked.connect(lambda: self.navigate_to(self.VIEW_MEETING))
        for button in (self.tile_dictate, self.tile_meeting):
            button.setProperty("class", "HomeAction")
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedHeight(44)
            button.setMaximumWidth(176)
            button.setIconSize(QSize(18, 18))
            shadow = QGraphicsDropShadowEffect(button)
            shadow.setBlurRadius(15)
            shadow.setOffset(0, 4)
            shadow.setColor(QColor(25, 32, 64, 26))
            button.setGraphicsEffect(shadow)
            actions.addWidget(button, 1)
        self.tile_meeting.setObjectName("MeetingAction")
        lay.addLayout(actions)
        lay.addSpacing(16)

        self.lbl_home_status = QLabel()
        self.lbl_home_status.setObjectName("HomeFooter")
        self.lbl_home_status.setAlignment(Qt.AlignCenter)
        self.lbl_home_status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.lbl_home_status)
        return w

    def _save_and_refresh_home(self) -> None:
        self.save_cfg()
        self.refresh_home_data()

    def refresh_home_data(self) -> None:
        cfg = self.get_cfg()
        hk = describe_trigger_spec(str(cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY)))
        short_hk = hk.split("（")[0].split("(")[0].strip()
        self.demo.mouse = cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY) == "mbutton"
        self.demo.key = short_hk
        self.dictation_hint.setText(f"任意输入框按住{short_hk}说话，松开即可输入")

        mic = self.get_mic_name()
        prov = str(cfg.get("llm", {}).get("active_provider", "cloud")).lower()
        cloud = cfg.get("llm", {}).get("cloud", {})
        ai_txt = "本地模型"
        if prov == "cloud":
            ai_txt = (preset_for_url(cloud.get("base_url", "")).split(" · ")[0] + " 已配置"
                      if str(cloud.get("api_key", "")).strip() else "未配置个人密钥")
        self.lbl_home_status.setText(f"{mic}  ·  {ai_txt}")

    def _sync_topbar_for_view(self, view_idx: int) -> None:
        is_home = view_idx == self.VIEW_HOME
        self.card.layout().setContentsMargins(0, 0, 0, 14 if view_idx == self.VIEW_MEETING else 0)
        self.card.home = is_home
        self.card.update()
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

        self.transition.stop()
        fade = animate and self.isVisible() and cur != view_idx
        self.setWindowOpacity(self.transition.startValue() if fade else 1.0)
        self._sync_topbar_for_view(view_idx)
        self._sync_stack_size_policies(view_idx)
        self.stack.setCurrentIndex(view_idx)

        # Commit geometry once so text browsers never paint intermediate widths.
        self._resize_around_center(self._window_size_for(view_idx))
        if fade:
            self.transition.start()

    def _work_area(self):
        screen = QApplication.screenAt(self.geometry().center()) if self._centered_once else None
        return (screen or self.screen() or QApplication.primaryScreen()).availableGeometry()

    def _clamp_to_screen(self, rect):
        area = self._work_area()
        r = QRect(rect)
        r.setSize(r.size().boundedTo(area.size()))
        r.moveLeft(max(area.left(), min(r.x(), area.right()+1-r.width())))
        r.moveTop(max(area.top(), min(r.y(), area.bottom()+1-r.height())))
        return r

    def _resize_around_center(self, target_sz):
        r = QRect(QPoint(), target_sz)
        r.moveCenter(self.geometry().center() if self._centered_once else self._work_area().center())
        self.setGeometry(self._clamp_to_screen(r))
        self._centered_once = True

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

        self.card.dark = pal["name"] == "dark"
        self.demo.colors = pal
        self.tile_dictate.setIcon(make_nav_icon("tray", pal["text"]))
        self.tile_meeting.setIcon(make_nav_icon("mic", pal["text"]))
        self.titlebar.refresh_icons(pal)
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
        action = self.get_cfg().get("ui", {}).get("close_action", "tray")
        if action == "ask":
            pal = get_palette(str(self.get_cfg().get("ui", {}).get("theme_mode", "time")))
            dlg = CloseChoiceDialog(pal, self)
            dlg.exec()
            action = dlg.choice
            if action not in ("tray", "quit"):
                return
        if action == "tray":
            self._hide_to_tray()
        elif action == "quit":
            self.hide()
            self.on_quit_app()

    def _hide_to_tray(self) -> None:
        self.hide()
        cfg = self.get_cfg()
        ui = cfg.setdefault("ui", {})
        if self.notify_tray and not ui.get("tray_hint_seen"):
            key = describe_trigger_spec(cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY))
            self.notify_tray("SUNSEE 已在后台待命", f"在输入框按住{key}说话。点击托盘图标可重新打开。")
            ui["tray_hint_seen"] = True
            self.save_cfg()

    def closeEvent(self, event) -> None:
        event.ignore()
        self._on_close_clicked()