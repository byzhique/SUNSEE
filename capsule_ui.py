"""Top standby pill and focus-anchored voice feedback."""
from __future__ import annotations

from focus_anchor import FocusProbe, native_geometry, logical, QRect, QCursor
from collections import deque
import ctypes
import math
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal, QObject
from PySide6.QtGui import QFontMetrics, QLinearGradient, QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QMenu, QPushButton, QSystemTrayIcon, QWidget
import pyperclip

from platform_bridge import DEFAULT_TRIGGER_KEY, IS_MAC, IS_WIN, describe_trigger_spec, get_bundle_resource_dir, open_file_in_os
from theme import CloseChoiceDialog, DARK_PALETTE, draw_sunsee_mark, load_sunsee_icon

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008

user32 = ctypes.WinDLL("user32", use_last_error=True) if IS_WIN else None


def make_sunsee_icon(base_dir: Path | None = None) -> QIcon:
    if base_dir is not None:
        return load_sunsee_icon(base_dir)
    return load_sunsee_icon(get_bundle_resource_dir())


class UiSignals(QObject):
    state_changed = Signal(str, str)   # (state: idle|listening|smart_listening|thinking|done|warn, label)
    level_updated = Signal(float)
    toast_requested = Signal(str, str)


class BreathingCapsuleOverlay(QWidget):
    """Single unified Dynamic Island-style capsule for SUNSEE."""

    def __init__(
        self,
        get_cfg: Callable[[], dict] | None = None,
        on_open_home: Callable[[], None] | None = None,
        on_quit_app: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)

        self.get_cfg = get_cfg or (lambda: {})
        self.on_open_home = on_open_home or (lambda: None)
        self.on_quit_app = on_quit_app or (lambda: None)

        self._first_use = False
        self._guide_timer = QTimer(self, singleShot=True)
        self._guide_timer.timeout.connect(self._fade_guide)
        self._guide_fade = QTimer(self, interval=16)
        self._guide_fade.timeout.connect(self._fade_step)
        self._standby_pinned = False
        self._hovered = False
        self._user_moved = False
        self._drag_offset: QPoint | None = None

        self._state = "idle"
        self._label = "聆听中…"
        self._levels: deque[float] = deque([0.16] * 5, maxlen=5)
        self._phase = 0.0
        self._palette = DARK_PALETTE

        self._compact_width=96
        self.resize(96, 32)
        self._probe = FocusProbe(self)
        self._probe.result.connect(self._focus_result)
        self._serial = 0
        self._waiting = False
        self._rest = None
        self._bars = [3.0]*7
        self._amplitude = 0.0
        self._fold=0.0
        self._fade = 1.0
        self._deadline = QTimer(self, singleShot=True)
        self._deadline.timeout.connect(lambda: self._focus_result(self._serial, None))

        # Hover-only top-right micro controls (active in standby mode)
        self.btn_min = QPushButton("–", self)
        self.btn_min.setFixedSize(20, 20)
        self.btn_min.setToolTip("收起悬浮框（后台仍可按键说话）")
        self.btn_min.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_min.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_min.clicked.connect(self.dismiss_standby)
        self.btn_min.setVisible(False)

        self.btn_close = QPushButton("×", self)
        self.btn_close.setFixedSize(20, 20)
        self.btn_close.setToolTip("关闭或退出")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_close.clicked.connect(on_close or self._on_close_clicked)
        self.btn_close.setVisible(False)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._settle_to_idle)

        self.apply_palette(self._palette)

    def _layout_hover_buttons(self) -> None:
        self.btn_min.move(self.width() - 48, 6)
        self.btn_close.move(self.width() - 25, 6)

    def _sync_geometry_for_mode(self):
        if self._state != 'idle':return
        self._compact_width=278 if self._first_use else self._caption_width()
        self.resize(self._compact_width,62 if self._first_use else 32)
        if self._rest is not None and QApplication.screenAt(self._rest):
            self.move(self._rest)
        else:
            a=QApplication.primaryScreen().availableGeometry()
            self.move(a.x()+(a.width()-self.width())//2,a.y()+round(a.height()*.043))
        self._layout_hover_buttons()
        self.setToolTip('')

    def _locate(self):
        self._serial+=1
        caret,win=native_geometry() if QApplication.platformName()=='windows' else (QRect(),QRect())
        mouse=QCursor.pos()
        screen=QApplication.screenAt(win.center() if win.isValid() else mouse) or QApplication.primaryScreen()
        area=screen.availableGeometry()
        if not win.isValid():win=area
        win=win.intersected(area)
        self._window=win
        self._fallback=QRect(win.center().x(),win.bottom()-min(72,win.height()//6),1,1)
        if caret.isValid() and win.contains(caret.center()):
            self._place_feedback(caret)
        elif QApplication.platformName()=='windows':
            self._waiting=True
            self._deadline.start(85)
            self._probe.request(self._serial)
        else:self._place_feedback(self._fallback)

    def _focus_result(self,serial,box):
        if not self._waiting or serial!=self._serial:return
        rect=logical(box) if box else QRect()
        if not rect.isValid() or not self._window.contains(rect.center()) or rect.height()>min(210,self._window.height()*.52):
            rect=self._fallback
        self._place_feedback(rect)

    def _place_feedback(self,rect):
        self._deadline.stop();self._waiting=False
        area=(QApplication.screenAt(rect.center()) or QApplication.primaryScreen()).availableGeometry()
        w,h=92,28
        x=rect.center().x()-w//2
        y=rect.top()-h-12
        if y<area.top()+6:y=rect.bottom()+12
        self.setGeometry(max(area.left()+6,min(x,area.right()-w-5)),
                         max(area.top()+6,min(y,area.bottom()-h-5)),w,h)
        self.show();self._apply_native_window_flags(interactive=False)
        self.update()

    def _apply_native_window_flags(self, interactive: bool) -> None:
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not interactive)
        if IS_WIN and user32 is not None:
            hwnd = int(self.winId())
            if hwnd:
                ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                base = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
                if interactive:
                    base &= ~WS_EX_TRANSPARENT
                else:
                    base |= WS_EX_TRANSPARENT
                user32.SetWindowLongW(hwnd, GWL_EXSTYLE, base)
        elif IS_MAC:
            try:
                import objc
                from AppKit import NSStatusWindowLevel
                ns_view = objc.objc_object(c_void_p=int(self.winId()))
                ns_win = ns_view.window()
                if ns_win is not None:
                    ns_win.setLevel_(NSStatusWindowLevel)
                    ns_win.setIgnoresMouseEvents_(not interactive)
                    ns_win.setCollectionBehavior_((1 << 0) | (1 << 8))
            except Exception:
                pass

    def _guide_title(self):
        return f"按住{self._standby_hint_text().split('（')[0]}说话，松开输入"

    def _fade_guide(self):
        if self._state=='idle' and self._standby_pinned and not self._hovered:
            self._guide_fade.start()

    def _fade_step(self):
        self._fade=max(0.,self._fade-.09)
        if not self._fade:self.dismiss_standby()
        else:self.update()

    def _cancel_guide(self):
        self._guide_timer.stop()
        self._guide_fade.stop()
        self._fade=1.

    def enter_standby_mode(self, first_use=False):
        if self._state != 'idle':return
        self._cancel_guide()
        self._first_use=first_use
        self._hovered=False
        self.btn_min.hide();self.btn_close.hide()
        self._guide_timer.start(8000 if first_use else 2000)
        self._user_moved = False
        self._drag_offset = None
        self._rest = None
        self._standby_pinned = True
        if self._state != "idle":return
        self._sync_geometry_for_mode()
        self._layout_hover_buttons()
        self.show()
        self._apply_native_window_flags(interactive=True)
        self.raise_()
        self.update()

    def dismiss_standby(self) -> None:
        """Collapses standby mode back into 0-pixel silent tray mode."""
        self._cancel_guide()
        self._standby_pinned = False
        self._hovered = False
        self.btn_min.setVisible(False)
        self.btn_close.setVisible(False)
        if self._state == "idle":
            self.hide()
        else:
            self._sync_geometry_for_mode()
            self._apply_native_window_flags(interactive=False)
            self.update()

    def apply_palette(self, palette: dict[str, str]) -> None:
        self._palette = palette
        is_dark = palette["name"] == "dark"
        fg = "#FFFFFF"
        hbg = "rgba(255,255,255,0.16)" if is_dark else "rgba(20,22,26,0.10)"
        btn_qss = f"""
            QPushButton {{
                background: transparent;
                color: {fg};
                border: none;
                border-radius: 10px;
                font-size: 13px;
                font-weight: 700;
                padding-bottom: 2px;
            }}
            QPushButton:hover {{
                background: {hbg};
            }}
        """
        self.btn_min.setStyleSheet(btn_qss)
        self.btn_close.setStyleSheet(btn_qss)
        if self.isVisible():
            self.update()

    def set_capsule_state(self, state: str, label: str = "") -> None:
        self._hide_timer.stop()
        if state == "idle":
            self._settle_to_idle()
            return

        self._cancel_guide()
        self._standby_pinned=False
        self._first_use=False
        fresh = self._state == 'idle' or (state in ('listening','smart_listening') and self._state in ('done','warn','thinking'))
        self._state=state; self._label=label; self._fade=1.0
        self.btn_min.hide();self.btn_close.hide()
        if fresh:
            self._bars=[3.0]*7;self._amplitude=0.0;self._fold=0.0
            self._hovered=False;self._drag_offset=None
            self.hide();self.setToolTip('')
            self._deadline.stop();self._waiting=False
            self._locate()
        if state in ('done','warn'):self._hide_timer.start(440 if state=='done' else 1150)
        if not self._anim_timer.isActive():self._anim_timer.start()
        self.update()

    def push_level(self,level):
        self._amplitude=max(self._amplitude,min(1.,max(0.,level)*1.8))

    def _settle_to_idle(self):
        self._deadline.stop();self._waiting=False
        self._state='idle';self._fade=1.0
        self._anim_timer.stop();self._hide_timer.stop()
        self.hide()
        if self._standby_pinned:
            self._sync_geometry_for_mode();self.show()
            self._apply_native_window_flags(interactive=True)
            self.update()

    def _tick(self):
        self._phase+=.125
        if self._state in ('done','warn'):
            self._fade=max(0.,min(1.,self._hide_timer.remainingTime()/150))
        self._fold+=((1.0 if self._state=="thinking" else 0.0)-self._fold)*.23
        for i,h in enumerate(self._bars):
            level=(self._amplitude**.6)*(1-abs(i-3)*.19)
            target=3+12*level*(.76+.24*math.sin(self._phase*1.65-i*1.23))
            if self._state=='thinking':target=3
            self._bars[i]+=(target-h)*(.38 if target>h else .18)
        self._amplitude*=.89
        self.update()

    def _standby_hint_text(self) -> str:
        spec = str(self.get_cfg().get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY))
        desc = describe_trigger_spec(spec)
        short = desc.split("（")[0].split("(")[0].strip()
        return '鼠标中键（滚轮按下）' if short=='鼠标中键' else short

    def _status_text(self):
        return {'listening':'聆听中', 'smart_listening':'聆听中',
                'thinking':'整理中', 'done':'已输入'}.get(self._state,self._label)

    def _on_close_clicked(self) -> None:
        dlg = CloseChoiceDialog(self._palette, None)
        dlg.exec()
        if dlg.choice == "tray":
            self.dismiss_standby()
        elif dlg.choice == "quit":
            self.dismiss_standby()
            self.on_quit_app()

    def enterEvent(self, event) -> None:
        self._hovered = True
        if self._standby_pinned and self._state == "idle":
            self._cancel_guide()
            if not self._first_use and self.width()==self._compact_width:
                area=(QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()).availableGeometry()
                self._compact_pos=self.pos()
                left=max(area.left(),min(self.x()-(176-self.width())//2,area.right()-175))
                self.setGeometry(left,self.y(),176,32)
            self._layout_hover_buttons()
            self.btn_min.setVisible(True)
            self.btn_close.setVisible(True)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.btn_min.setVisible(False)
        self.btn_close.setVisible(False)
        self.update()
        if self._standby_pinned and self._state=='idle':
            self._guide_timer.start(4000 if self._first_use else 2000)
        if self._state=='idle' and self.width()==176:
            pos=self._compact_pos
            self._compact_width=self._caption_width()
            if not self._user_moved:
                area=QApplication.primaryScreen().availableGeometry()
                pos=QPoint(area.x()+(area.width()-self._compact_width)//2,pos.y())
            self.setGeometry(pos.x(),pos.y(),self._compact_width,32)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if self._standby_pinned and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._standby_pinned and self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._user_moved = True
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self._rest=self.pos()+QPoint((self.width()-self._compact_width)//2,0)
            self._compact_pos=self._rest
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if self._standby_pinned and event.button() == Qt.MouseButton.LeftButton:
            self.dismiss_standby()
            self.on_open_home()
        super().mouseDoubleClickEvent(event)

    def _standby_caption(self):
        if self._hovered:
            return '双击打开首页'
        key=self._standby_hint_text().split('（')[0]
        key={'鼠标中键':'中键','鼠标后退侧键':'后退键','鼠标前进侧键':'前进键'}.get(key,key)
        key=key.removesuffix(' 键').replace(' ','').replace('Space','空格键')
        return '按住'+key

    def _caption_width(self):
        font=QFont('Microsoft YaHei UI' if not IS_MAC else 'PingFang SC')
        font.setPixelSize(11)
        return min(170,max(96,50+QFontMetrics(font).horizontalAdvance(self._standby_caption())))

    def refresh_binding(self):
        if self._standby_pinned and self._state=='idle' and not self._hovered:
            self._sync_geometry_for_mode()
        self.update()

    def paintEvent(self,event):
        idle=self._state=='idle'
        if idle and not self._standby_pinned:return
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setOpacity(self._fade)
        r=QRectF(self.rect()).adjusted(.6,.6,-.6,-.6);cy=r.center().y()
        if idle and self._first_use:
            p.setPen(QPen(QColor(255,255,255,120),.9));p.setBrush(QColor(35,35,35,198))
            p.drawRoundedRect(r,19,19)
            draw_sunsee_mark(p,15,23,19,QColor('#ffffff'))
            font=QFont('PingFang SC' if IS_MAC else 'Microsoft YaHei UI')
            font.setPixelSize(12);font.setWeight(QFont.Weight.DemiBold);p.setFont(font);p.setPen(Qt.white)
            p.drawText(QRectF(46,9,184,21),Qt.AlignLeft|Qt.AlignVCenter,self._guide_title())
            font.setPixelSize(11);font.setWeight(QFont.Weight.Normal);p.setFont(font);p.setPen(QColor(255,255,255,208))
            p.drawText(QRectF(46,31,228,19),Qt.AlignLeft|Qt.AlignVCenter,'先点输入框，提示消失后仍可按键输入。')
            p.end();return
        if idle:
            p.setPen(QPen(QColor(255,255,255,113),.95))
            p.setBrush(QColor(25,31,38,170 if self._hovered else 76))
            p.drawRoundedRect(r,r.height()/2,r.height()/2)
            ink=QColor(255,255,255,228)
            draw_sunsee_mark(p,12,9,16,ink)
            p.setPen(QPen(QColor(255,255,255,92),1));p.drawLine(36,10,36,22)
            font=QFont('Microsoft YaHei UI' if not IS_MAC else 'PingFang SC')
            font.setPixelSize(11);p.setFont(font);p.setPen(ink)
            width=85 if self._hovered else self.width()-47
            text=p.fontMetrics().elidedText(self._standby_caption(), Qt.ElideRight, width)
            p.drawText(QRectF(39,0,width,32),Qt.AlignCenter,text)
            p.end()
            return
        # Translucent tint, bright inner rim and a fine shadow for white backgrounds.
        fill=QLinearGradient(0,0,0,self.height())
        fill.setColorAt(0,QColor(255,255,255,208))
        fill.setColorAt(.54,QColor(251,250,247,162))
        fill.setColorAt(1,QColor(241,240,237,176))
        radius=r.height()/2
        p.setPen(QPen(QColor(42,53,68,42),.85));p.setBrush(fill)
        p.drawRoundedRect(r,radius,radius)
        rim=QLinearGradient(0,0,0,self.height())
        rim.setColorAt(0,QColor(255,255,255,232));rim.setColorAt(.68,QColor(255,255,255,40))
        rim.setColorAt(1,QColor(255,255,255,135))
        p.setBrush(Qt.NoBrush);p.setPen(QPen(rim,1.0))
        p.drawRoundedRect(r.adjusted(.85,.85,-.85,-.85),radius-.85,radius-.85)
        ink=QColor('#3B3A38');voice=QColor('#53524F')
        font=QFont('PingFang SC' if IS_MAC else 'Microsoft YaHei UI')
        font.setPixelSize(11);font.setWeight(QFont.Weight.Medium);p.setFont(font)
        if self._state=='warn':
            p.setPen(ink);p.drawText(r,Qt.AlignCenter,self._status_text())
        else:
            # The original mark frames the live voice, then rejoins on completion.
            finish = self._state == 'done'
            closed = max(0., min(1., (440-self._hide_timer.remainingTime())/165)) if finish else 0.
            gap = (1-closed)**3 * (9.2-1.1*self._fold)
            offset=(9.2-gap)/2
            p.setPen(ink)
            p.drawText(QRectF(47-offset,0,37,28),Qt.AlignCenter,self._status_text())
            for side in (-1, 1):
                p.save()
                center=25+offset+side*gap
                p.setClipRect(QRectF(center-8 if side<0 else center,6,8,16))
                draw_sunsee_mark(p,center-6,cy-4.91,12,voice)
                p.restore()
            if not finish:
                p.setPen(Qt.NoPen)
                for i in range(1,6):
                    pulse=.5+.5*math.sin(self._phase*1.25-i*1.35)
                    alpha=1-self._fold if abs(i-3)>1 else 1-self._fold*(.65-.65*pulse)
                    color=QColor(voice);color.setAlpha(round((255-abs(i-3)*18)*alpha));p.setBrush(color)
                    width=1.8+self._fold*(.35+.55*pulse)
                    h=max(width,self._bars[i]*.69)
                    xpos=25+offset+(i-3)*(3.05+1.0*self._fold)
                    p.drawRoundedRect(QRectF(xpos-width/2,cy-h/2,width,h),width/2,width/2)
        p.end()


class SunseeTrayController:
    """System tray menu for SUNSEE."""

    def __init__(
        self,
        app: QApplication,
        project_dir: Path,
        get_cfg: Callable[[], dict],
        save_cfg: Callable[[], None],
        get_mic_name: Callable[[], str],
        on_open_dashboard: Callable[[int], None],
        on_quit: Callable[[], None],
        on_theme_changed: Callable[[str], None] | None = None,
        on_open_meeting: Callable[[], None] | None = None,
        on_open_settings: Callable[[int], None] | None = None,
        on_open_capsule: Callable[[], None] | None = None,
    ):
        self.app = app
        self.project_dir = project_dir
        self.get_cfg = get_cfg
        self.save_cfg = save_cfg
        self.get_mic_name = get_mic_name
        self.on_open_dashboard = on_open_dashboard
        self.on_open_meeting = on_open_meeting
        self.on_open_settings = on_open_settings
        self.on_open_capsule = on_open_capsule
        self.on_quit = on_quit
        self.on_theme_changed = on_theme_changed

        self.history: deque[str] = deque(maxlen=30)
        self.icon = make_sunsee_icon(get_bundle_resource_dir())
        self.tray = QSystemTrayIcon(self.icon, self.app)
        self.tray.setToolTip("SUNSEE · 声息")
        self.tray.activated.connect(self._on_tray_activated)

        self.menu = QMenu()
        self.tray.setContextMenu(self.menu)
        self.menu.aboutToShow.connect(self.rebuild_menu)
        self.rebuild_menu()
        self.tray.show()

    def _on_tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.on_open_dashboard(0)

    def add_history(self, text: str) -> None:
        if text:
            self.history.appendleft(text)

    def notify(self, title: str, msg: str) -> None:
        self.tray.showMessage(title, msg, self.icon, 3000)

    def rebuild_menu(self) -> None:
        self.menu.clear()
        cfg = self.get_cfg()

        open_main = QAction("打开 SUNSEE 主界面", self.menu)
        f = open_main.font()
        f.setBold(True)
        open_main.setFont(f)
        open_main.triggered.connect(lambda: self.on_open_dashboard(0))
        self.menu.addAction(open_main)

        if self.on_open_capsule:
            open_cap = QAction("查看语音输入提示", self.menu)
            open_cap.triggered.connect(self.on_open_capsule)
            self.menu.addAction(open_cap)

        open_mtg = QAction("会议记录", self.menu)
        open_mtg.triggered.connect(
            lambda: self.on_open_meeting() if self.on_open_meeting else self.on_open_dashboard(0)
        )
        self.menu.addAction(open_mtg)

        open_ai = QAction("设置", self.menu)
        open_ai.triggered.connect(
            lambda: self.on_open_settings(0) if self.on_open_settings else self.on_open_dashboard(0)
        )
        self.menu.addAction(open_ai)
        self.menu.addSeparator()

        header = QAction(f"麦克风：{self.get_mic_name()}", self.menu)
        header.setEnabled(False)
        self.menu.addAction(header)
        self.menu.addSeparator()

        theme_menu = self.menu.addMenu("外观主题")
        cur_theme = cfg.get("ui", {}).get("theme_mode", "time")
        for key, title in [
            ("light", "浅色瓷白 (Porcelain Light)"),
            ("dark", "深色曜石 (Obsidian Dark)"),
            ("system", "跟随系统"),
            ("time", "按时间自动 (07:00–19:00 浅色)"),
        ]:
            act = QAction(title, theme_menu, checkable=True)
            act.setChecked(cur_theme == key)
            act.triggered.connect(lambda checked=False, k=key: self._set_theme(k))
            theme_menu.addAction(act)

        mode_menu = self.menu.addMenu("单按热键模式")
        cur_mode = cfg.get("mode", {}).get("default_mode", "direct")
        for key, title in [
            ("direct", "极速直出 (0.1s 本地秒出 + 热词纠偏)"),
            ("smart", "AI 逻辑重构 (去口水词 / 合改口)"),
        ]:
            act = QAction(title, mode_menu, checkable=True)
            act.setChecked(cur_mode == key)
            act.triggered.connect(lambda checked=False, k=key: self._set_mode(k))
            mode_menu.addAction(act)

        punc_menu = self.menu.addMenu("输出标点风格")
        cur_punc = cfg.get("mode", {}).get("punctuation_style", "standard")
        for key, title in [
            ("standard", "标准标点符号"),
            ("space", "空格隔开不加标点"),
            ("auto_scene", "随软件自动切换"),
        ]:
            act = QAction(title, punc_menu, checkable=True)
            act.setChecked(cur_punc == key)
            act.triggered.connect(lambda checked=False, k=key: self._set_punc_style(k))
            punc_menu.addAction(act)

        hk_menu = self.menu.addMenu("触发热键")
        cur_hk = cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY)
        hk_choices = (
            [
                ("rmenu", "右 Option 键 (Right ⌥)"),
                ("rcmd", "右 Command 键 (Right ⌘)"),
                ("fn", "Fn / 地球键"),
                ("capital", "CapsLock 键"),
                ("f9", "F9 键"),
            ]
            if IS_MAC
            else [
                ("rmenu", "右 Alt (Right Alt)"),
                ("capital", "长按 CapsLock"),
                ("xbutton2", "鼠标前进侧键 (XButton2)"),
                ("xbutton1", "鼠标后退侧键 (XButton1)"),
                ("f9", "F9 键"),
            ]
        )
        hk_choices.insert(0, ("mbutton", "鼠标中键（按下滚轮）"))
        for key, title in hk_choices:
            act = QAction(title, hk_menu, checkable=True)
            act.setChecked(cur_hk == key)
            act.triggered.connect(lambda checked=False, k=key: self._set_hotkey(k))
            hk_menu.addAction(act)

        gg_on = bool(cfg.get("game_guard", {}).get("enabled", True))
        gg_act = QAction("游戏全屏免打扰", self.menu, checkable=True)
        gg_act.setChecked(gg_on)
        gg_act.triggered.connect(self._toggle_game_guard)
        self.menu.addAction(gg_act)

        self.menu.addSeparator()
        hist_menu = self.menu.addMenu(f"最近语音记录 ({len(self.history)})")
        if not self.history:
            empty_act = QAction("暂无记录", hist_menu)
            empty_act.setEnabled(False)
            hist_menu.addAction(empty_act)
        else:
            for item in self.history:
                preview = item.replace("\n", " ")
                if len(preview) > 34:
                    preview = preview[:34] + "…"
                act = QAction(preview, hist_menu)
                act.triggered.connect(lambda checked=False, full=item: self._copy_history(full))
                hist_menu.addAction(act)

        self.menu.addSeparator()
        open_hw = QAction("编辑专属热词库 (hotwords.yaml)", self.menu)
        open_hw.triggered.connect(lambda: open_file_in_os(self.project_dir / "hotwords.yaml"))
        self.menu.addAction(open_hw)

        open_cfg = QAction("打开配置文件 (config.yaml)", self.menu)
        open_cfg.triggered.connect(lambda: open_file_in_os(self.project_dir / "config.yaml"))
        self.menu.addAction(open_cfg)

        self.menu.addSeparator()
        quit_act = QAction("退出 SUNSEE", self.menu)
        quit_act.triggered.connect(self.on_quit)
        self.menu.addAction(quit_act)

    def _set_theme(self, mode: str) -> None:
        cfg = self.get_cfg()
        cfg.setdefault("ui", {})["theme_mode"] = mode
        self.save_cfg()
        if self.on_theme_changed:
            self.on_theme_changed(mode)

    def _set_mode(self, mode_key: str) -> None:
        cfg = self.get_cfg()
        cfg.setdefault("mode", {})["default_mode"] = mode_key
        self.save_cfg()

    def _set_punc_style(self, style_key: str) -> None:
        cfg = self.get_cfg()
        cfg.setdefault("mode", {})["punctuation_style"] = style_key
        self.save_cfg()

    def _set_hotkey(self, hk: str) -> None:
        cfg = self.get_cfg()
        cfg.setdefault("hotkey", {})["trigger_key"] = hk
        self.save_cfg()

    def _toggle_game_guard(self, checked: bool) -> None:
        cfg = self.get_cfg()
        cfg.setdefault("game_guard", {})["enabled"] = bool(checked)
        self.save_cfg()

    def _copy_history(self, text: str) -> None:
        pyperclip.copy(text)
        self.notify("SUNSEE", "已复制到剪贴板")