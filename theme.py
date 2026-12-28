"""SUNSEE v3.0 Adaptive Dual-Theme System, Exact 05B Vector Renderer & Custom Controls.
- 4 live appearance modes (zero restart):
  "light" (Porcelain Light) | "dark" (Obsidian Dark) | "system" | "time" (07:00-19:00 Light)
- Exact mathematical 05B G1-tangent SVG mark renderer via QtSvg (zero Bezier approximation distortion).
- Shared CloseChoiceDialog (Minimize to Tray vs Quit SUNSEE) for consistent window close UX.
- Tactile ToggleSwitch, SegmentedControl, and crisp 1.7px vector stroke icons.
"""
from __future__ import annotations

import datetime
import math
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

if sys.platform == "win32":
    import winreg


# Exact 3-circle G1 tangent path from SUNSEE-05B-Master/05B-white.svg
_SUNSEE_HALF_PATH = (
    "M 480.00 286.00 L 358.00 286.00 "
    "A 122.00 122.00 0 0 0 332.63 527.33 "
    "A 65.91 65.91 0 0 1 370.08 633.37 "
    "A 286.00 286.00 0 0 0 480.00 408.00 Z"
)
_SVG_CACHE: dict[tuple[str, float], QSvgRenderer] = {}


DARK_PALETTE: dict[str, str] = {
    "name": "dark",
    "bg": "#0E1014",
    "shell_border": "#262932",
    "sidebar": "#13151B",
    "sidebar_border": "#21242C",
    "surface": "#171920",
    "surface_border": "#242832",
    "surface_hover": "#1E222B",
    "inset": "#101217",
    "inset_border": "#252934",
    "divider": "#21242D",
    "text": "#F5F5F7",
    "text_secondary": "#9CA1AC",
    "text_muted": "#6C717E",
    "accent": "#FF5424",
    "accent_hover": "#FF6B42",
    "accent_soft": "rgba(255, 84, 36, 0.14)",
    "accent_text": "#FF764D",
    "accent_ink": "#FFFFFF",
    "seg_bg": "#20232C",
    "seg_active": "#2E323E",
    "seg_text": "#9CA1AC",
    "seg_active_text": "#FFFFFF",
    "toggle_off": "#2C303B",
    "toggle_knob": "#FFFFFF",
    "btn_ghost_bg": "#1E212A",
    "btn_ghost_hover": "#282C37",
    "btn_ghost_text": "#E5E7EB",
    "capsule_bg": "#181A20",
    "capsule_border": "#2F333E",
    "capsule_text": "#F5F5F7",
    "danger_hover": "#E11D48",
    "nav_icon": "#7F8491",
    "nav_active_bg": "rgba(255, 84, 36, 0.15)",
    "nav_active_text": "#FFFFFF",
    "nav_active_icon": "#FF6333",
    "keycap_bg": "#20232C",
    "keycap_border": "#303440",
    "pill_bg": "#181B22",
    "peer_tag": "#60A5FA",
}

LIGHT_PALETTE: dict[str, str] = {
    "name": "light",
    "bg": "#F5F4F0",
    "shell_border": "#DCDAD2",
    "sidebar": "#ECEBE6",
    "sidebar_border": "#DFDDD5",
    "surface": "#FFFFFF",
    "surface_border": "#E7E5DD",
    "surface_hover": "#F9F8F5",
    "inset": "#F2F1EC",
    "inset_border": "#E1DFD7",
    "divider": "#EEEDE8",
    "text": "#14161A",
    "text_secondary": "#5C606A",
    "text_muted": "#8A8E96",
    "accent": "#FF5424",
    "accent_hover": "#E64617",
    "accent_soft": "rgba(255, 84, 36, 0.11)",
    "accent_text": "#E64617",
    "accent_ink": "#FFFFFF",
    "seg_bg": "#EAE9E3",
    "seg_active": "#FFFFFF",
    "seg_text": "#6B707D",
    "seg_active_text": "#14161A",
    "toggle_off": "#D6D4CD",
    "toggle_knob": "#FFFFFF",
    "btn_ghost_bg": "#ECEBE6",
    "btn_ghost_hover": "#E2E0D8",
    "btn_ghost_text": "#1C1F24",
    "capsule_bg": "#FFFFFF",
    "capsule_border": "#E2E0D8",
    "capsule_text": "#14161A",
    "danger_hover": "#E11D48",
    "nav_icon": "#787C86",
    "nav_active_bg": "rgba(255, 84, 36, 0.12)",
    "nav_active_text": "#14161A",
    "nav_active_icon": "#E64617",
    "keycap_bg": "#F4F3EF",
    "keycap_border": "#DFDDD5",
    "pill_bg": "#FFFFFF",
    "peer_tag": "#2563EB",
}


def detect_system_dark() -> bool:
    if sys.platform == "win32":
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return int(val) == 0
        except Exception:
            return True
    elif sys.platform == "darwin":
        try:
            out = subprocess.check_output(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                stderr=subprocess.DEVNULL,
                timeout=1.5,
            )
            return "dark" in out.decode("utf-8", errors="ignore").lower()
        except Exception:
            return False
    return True


def resolve_is_dark(mode: str) -> bool:
    mode = (mode or "system").lower().strip()
    if mode == "light":
        return False
    if mode == "dark":
        return True
    if mode == "time":
        hour = datetime.datetime.now().hour
        return not (7 <= hour < 19)
    return detect_system_dark()


def get_palette(mode: str) -> dict[str, str]:
    return DARK_PALETTE if resolve_is_dark(mode) else LIGHT_PALETTE


def build_dashboard_qss(p: dict[str, str]) -> str:
    dark = p["name"] == "dark"
    glass_top, glass_bottom = (45, 18) if dark else (212, 95)
    glass_edge = 56 if dark else 236
    sheet = "rgba(255,255,255,18)" if dark else "rgba(255,255,255,157)"
    rail = "rgba(255,255,255,12)" if dark else "rgba(255,255,255,99)"
    p = dict(p, sidebar=rail, surface_border=f"rgba(255,255,255,{glass_edge})",
             btn_ghost_bg=sheet, pill_bg=sheet, inset=rail,
             seg_bg="rgba(110,120,148,34)", divider="rgba(130,140,160,35)")
    return f"""
QWidget#ShellCard {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {p['text']};
    font-family: "PingFang SC", "-apple-system", "SF Pro Text", "Microsoft YaHei UI", "Segoe UI", sans-serif;
}}
QMainWindow, QWidget#Root {{
    background-color: {p['bg']};
    color: {p['text']};
    font-family: "PingFang SC", "-apple-system", "SF Pro Text", "Microsoft YaHei UI", "Segoe UI", sans-serif;
}}
QWidget#PageCanvas, QScrollArea, QScrollArea > QWidget > QWidget {{
    background-color: transparent;
    border: none;
}}
QFrame#TitleBar {{
    background-color: transparent;
    border: none;
}}
QPushButton.WinCtrlBtn {{
    background-color: transparent;
    border: none;
    border-radius: 8px;
}}
QPushButton.WinCtrlBtn:hover {{
    background-color: {p['btn_ghost_hover']};
}}
QPushButton.WinCloseBtn {{
    background-color: transparent;
    border: none;
    border-radius: 8px;
}}
QPushButton.WinCloseBtn:hover {{
    background-color: {p['danger_hover']};
}}
QPushButton.TopBackBtn {{
    background-color: {p['btn_ghost_bg']};
    color: {p['text']};
    border: 1px solid {p['surface_border']};
    border-radius: 9px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton.TopBackBtn:hover {{
    background-color: {p['btn_ghost_hover']};
}}
QFrame#Sidebar {{
    background-color: {p['sidebar']};
    border-right: 1px solid {p['sidebar_border']};
    border-bottom-left-radius: 25px;
}}
QFrame#ArchivePane {{
    background-color: {p['sidebar']};
    border: 1px solid {p['surface_border']};
    border-radius: 18px;
}}
QLabel#BrandTitle {{
    color: {p['text']};
    font-size: 16px;
    font-weight: 800;
    letter-spacing: 1px;
}}
QLabel#BrandSub {{
    color: {p['text_muted']};
    font-size: 10.5px;
    font-weight: 500;
}}
QLabel#NavSection {{
    color: {p['text_muted']};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.3px;
    padding-left: 10px;
}}
QPushButton.NavBtn {{
    background-color: transparent;
    color: {p['text_secondary']};
    border: none;
    border-radius: 10px;
    padding: 9px 12px;
    text-align: left;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton.NavBtn:hover {{
    background-color: {p['surface_hover']};
    color: {p['text']};
}}
QPushButton.NavBtn[active="true"] {{
    background-color: {p['nav_active_bg']};
    color: {p['nav_active_text']};
    font-weight: 700;
}}
QFrame#ReadyDot {{
    background-color: {p['accent']};
    border-radius: 5px;
}}
QLabel#ReadyTitle {{
    color: {p['text']};
    font-size: 23px;
    font-weight: 600;
}}
QLabel#DictationHint {{
    color: {p['text_secondary']};
    font-size: 14px;
}}
QLabel#HomeFooter {{
    color: {p['text_secondary']};
    font-size: 11px;
}}
QPushButton.HomeAction {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,255,255,{glass_top}), stop:1 rgba(255,255,255,{glass_bottom}));
    color: {p['text']};
    border: 1px solid rgba(255,255,255,{glass_edge});
    border-radius: 20px;
    letter-spacing: 1.3px;
    font-size: 14px;
    font-weight: 500;
}}
QPushButton.HomeAction:hover {{
    background: rgba(255,255,255,{55 if dark else 225});
}}
QPushButton.HomeAction:focus {{
    border-color: {p['accent']};
}}
QPushButton.HomeAction:pressed {{
    background: {p['accent_soft']};
}}
QFrame.Sheet {{
    background-color: {sheet};
    border: 1px solid {p['surface_border']};
    border-radius: 18px;
}}
QFrame.RowDivider {{
    background-color: {p['divider']};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QFrame#SidebarDivider {{
    background-color: {p['sidebar_border']};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QLabel#StatusPill {{
    background-color: {p['pill_bg']};
    color: {p['text_secondary']};
    border: 1px solid {p['surface_border']};
    border-radius: 11px;
    padding: 4px 12px;
    font-size: 11.5px;
    font-weight: 600;
}}
QLabel.PageTitle {{
    color: {p['text']};
    font-size: 20px;
    font-weight: 800;
    letter-spacing: -0.3px;
}}
QLabel.PageDesc {{
    color: {p['text_muted']};
    font-size: 12px;
}}
QLabel.CardTitle {{
    color: {p['text']};
    font-size: 13.5px;
    font-weight: 700;
}}
QLabel.FieldLabel {{
    color: {p['text']};
    font-size: 13px;
    font-weight: 600;
}}
QLabel.HintLabel {{
    color: {p['text_muted']};
    font-size: 11.5px;
}}
QLabel.SidebarStatus {{
    color: {p['text_secondary']};
    font-size: 11.5px;
    font-weight: 600;
}}
QLabel.SidebarVer {{
    color: {p['text_muted']};
    font-size: 10.5px;
}}
QLineEdit, QComboBox, QPlainTextEdit {{
    background-color: {p['inset']};
    color: {p['text']};
    border: 1px solid {p['inset_border']};
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 12.5px;
}}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{
    border: 1.5px solid {p['accent']};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background-color: {p['surface']};
    color: {p['text']};
    selection-background-color: {p['accent']};
    selection-color: #FFFFFF;
    border: 1px solid {p['surface_border']};
    outline: none;
}}
QPushButton.PrimaryBtn {{
    background-color: {p['accent']};
    color: {p['accent_ink']};
    border: none;
    border-radius: 10px;
    padding: 7px 16px;
    font-size: 12.5px;
    font-weight: 700;
}}
QPushButton.PrimaryBtn:hover {{
    background-color: {p['accent_hover']};
}}
QPushButton.PrimaryBtn:disabled {{
    background-color: {p['toggle_off']};
    color: {p['text_muted']};
}}
QPushButton.SecondaryBtn {{
    background-color: {p['btn_ghost_bg']};
    color: {p['btn_ghost_text']};
    border: 1px solid {p['surface_border']};
    border-radius: 10px;
    padding: 6px 13px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton.SecondaryBtn:hover {{
    background-color: {p['btn_ghost_hover']};
}}
QPushButton.SecondaryBtn:disabled {{
    color: {p['text_muted']};
}}
QPushButton.KeycapBtn {{
    background-color: {p['keycap_bg']};
    color: {p['text']};
    border: 1px solid {p['keycap_border']};
    border-radius: 10px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton.KeycapBtn:hover {{
    border: 1px solid {p['accent']};
}}
QWidget#SegContainer {{
    background-color: {p['seg_bg']};
    border-radius: 10px;
}}
QPushButton.SegItem {{
    background-color: transparent;
    color: {p['seg_text']};
    border: none;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11.5px;
    font-weight: 600;
}}
QPushButton.SegItem:hover {{
    color: {p['text']};
}}
QPushButton.SegItem[active="true"] {{
    background-color: {p['seg_active']};
    color: {p['seg_active_text']};
    font-weight: 700;
}}
QTableWidget {{
    background-color: {p['inset']};
    color: {p['text']};
    border: 1px solid {p['inset_border']};
    border-radius: 11px;
    gridline-color: {p['divider']};
    font-size: 12.5px;
}}
QHeaderView::section {{
    background-color: {p['sidebar']};
    color: {p['text_secondary']};
    border: none;
    padding: 8px;
    font-size: 12px;
    font-weight: 700;
}}
QListWidget {{
    background-color: transparent;
    border: none;
    outline: none;
}}
QListWidget::item {{
    background-color: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['surface_border']};
    border-radius: 11px;
    padding: 10px 12px;
    margin: 3px 0px;
    font-size: 12px;
}}
QListWidget::item:selected {{
    border: 1px solid {p['accent']};
    background-color: {p['accent_soft']};
}}
QListWidget#ArchiveList::item {{
    background-color: transparent;
    border: none;
    border-radius: 9px;
    padding: 8px 10px;
    margin: 2px 0px;
    font-size: 11.5px;
}}
QListWidget#ArchiveList::item:hover {{
    background-color: {p['surface_hover']};
}}
QListWidget#ArchiveList::item:selected {{
    background-color: {p['nav_active_bg']};
    color: {p['nav_active_text']};
    font-weight: 700;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 4px 0px;
}}
QScrollBar::handle:vertical {{
    background: {p['text_muted']};
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{
    height: 0px;
}}
"""


class ToggleSwitch(QCheckBox):
    """Tactile Apple/iOS-style pill toggle switch in SUNSEE solar orange."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(44, 24)
        self._on_color = QColor("#FF5424")
        self._off_color = QColor("#2C303A")
        self._knob_color = QColor("#FFFFFF")

    def apply_palette(self, p: dict[str, str]) -> None:
        self._on_color = QColor(p["accent"])
        self._off_color = QColor(p["toggle_off"])
        self._knob_color = QColor(p["toggle_knob"])
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(44, 24)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        bg = self._on_color if self.isChecked() else self._off_color
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)

        d = rect.height() - 6.0
        x = (rect.right() - d - 3.0) if self.isChecked() else (rect.left() + 3.0)
        y = rect.top() + 3.0
        painter.setBrush(self._knob_color)
        painter.drawEllipse(QRectF(x, y, d, d))
        painter.end()


class SegmentedControl(QWidget):
    """Clean Apple Music-style pill segmented selector."""

    changed = Signal(str)

    def __init__(self, items: list[tuple[str, str]], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SegContainer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._buttons: dict[str, QPushButton] = {}
        self._current = items[0][0] if items else ""

        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)

        for key, label in items:
            btn = QPushButton(label)
            btn.setProperty("class", "SegItem")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda checked=False, k=key: self._select(k, emit=True))
            lay.addWidget(btn)
            self._buttons[key] = btn

        self.set_value(self._current)

    def _select(self, key: str, emit: bool = False) -> None:
        if key not in self._buttons:
            return
        self._current = key
        for k, btn in self._buttons.items():
            btn.setProperty("active", "true" if k == key else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if emit:
            self.changed.emit(key)

    def set_value(self, key: str) -> None:
        self._select(key, emit=False)

    def value(self) -> str:
        return self._current


class CloseChoiceDialog(QDialog):
    """Frameless rounded dialog unifying close behavior across Main Shell & Dynamic Capsule."""

    def __init__(self, palette: dict[str, str], parent: QWidget | None = None):
        super().__init__(parent)
        self.choice = "cancel"
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(364, 186)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        card = QFrame()
        card.setObjectName("DlgCard")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 110 if palette["name"] == "dark" else 45))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        card.setStyleSheet(f"""
            QFrame#DlgCard {{
                background-color: {palette['surface']};
                border: 1px solid {palette['shell_border']};
                border-radius: 16px;
                font-family: "PingFang SC", "Microsoft YaHei UI", "Segoe UI", sans-serif;
            }}
            QLabel#DlgTitle {{
                color: {palette['text']};
                font-size: 14.5px;
                font-weight: 800;
            }}
            QLabel#DlgDesc {{
                color: {palette['text_secondary']};
                font-size: 12px;
            }}
            QPushButton#BtnTray {{
                background-color: {palette['accent']};
                color: #FFFFFF;
                border: none;
                border-radius: 9px;
                padding: 8px 12px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#BtnTray:hover {{ background-color: {palette['accent_hover']}; }}
            QPushButton#BtnQuit {{
                background-color: {palette['btn_ghost_bg']};
                color: {palette['text']};
                border: 1px solid {palette['surface_border']};
                border-radius: 9px;
                padding: 8px 12px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#BtnQuit:hover {{ background-color: {palette['btn_ghost_hover']}; }}
            QPushButton#BtnCancel {{
                background: transparent;
                color: {palette['text_muted']};
                border: none;
                font-size: 13px;
                font-weight: 700;
            }}
            QPushButton#BtnCancel:hover {{ color: {palette['text']}; }}
        """)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 16, 20, 18)
        lay.setSpacing(8)

        top = QHBoxLayout()
        t = QLabel("关闭 SUNSEE")
        t.setObjectName("DlgTitle")
        b_x = QPushButton("×")
        b_x.setObjectName("BtnCancel")
        b_x.setFixedSize(24, 24)
        b_x.setCursor(Qt.CursorShape.PointingHandCursor)
        b_x.clicked.connect(self.reject)
        top.addWidget(t, 1)
        top.addWidget(b_x)
        lay.addLayout(top)

        d = QLabel("最小化到托盘后，仍可随时按热键在任意软件说话转文字。")
        d.setObjectName("DlgDesc")
        d.setWordWrap(True)
        lay.addWidget(d)
        lay.addStretch(1)

        row = QHBoxLayout()
        row.setSpacing(10)
        b_tray = QPushButton("最小化到托盘")
        b_tray.setObjectName("BtnTray")
        b_tray.setCursor(Qt.CursorShape.PointingHandCursor)
        b_tray.clicked.connect(lambda: self._pick("tray"))

        b_quit = QPushButton("退出 SUNSEE")
        b_quit.setObjectName("BtnQuit")
        b_quit.setCursor(Qt.CursorShape.PointingHandCursor)
        b_quit.clicked.connect(lambda: self._pick("quit"))

        row.addWidget(b_tray, 1)
        row.addWidget(b_quit, 1)
        lay.addLayout(row)

    def _pick(self, val: str) -> None:
        self.choice = val
        self.accept()


def make_nav_icon(kind: str, color_hex: str, size: int = 18) -> QIcon:
    """Minimalist 1.65px stroke monochrome icons drawn via QPainter."""
    dpr = 2
    px = size * dpr
    pix = QPixmap(px, px)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(dpr, dpr)

    pen = QPen(QColor(color_hex), 1.65)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    c = size / 2.0
    if kind == "grid":
        for x, y in [(2.5, 2.5), (10.5, 2.5), (2.5, 10.5), (10.5, 10.5)]:
            p.drawRoundedRect(QRectF(x, y, 5.0, 5.0), 1.4, 1.4)
    elif kind == "sparkle":
        path = QPainterPath()
        r_out, r_in = 6.5, 1.8
        pts = [
            (c, c - r_out), (c + r_in, c - r_in),
            (c + r_out, c), (c + r_in, c + r_in),
            (c, c + r_out), (c - r_in, c + r_in),
            (c - r_out, c), (c - r_in, c - r_in),
        ]
        path.moveTo(pts[0][0], pts[0][1])
        for pt in pts[1:]:
            path.lineTo(pt[0], pt[1])
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "book":
        p.drawRoundedRect(QRectF(3.5, 2.5, 11.0, 13.0), 1.8, 1.8)
        p.drawLine(QPointF(6.5, 6.2), QPointF(11.5, 6.2))
        p.drawLine(QPointF(6.5, 9.4), QPointF(11.5, 9.4))
    elif kind == "clock":
        p.drawEllipse(QRectF(2.5, 2.5, 13.0, 13.0))
        p.drawLine(QPointF(9.0, 5.6), QPointF(9.0, 9.3))
        p.drawLine(QPointF(9.0, 9.3), QPointF(11.8, 10.8))
    elif kind == "tray":
        p.drawRoundedRect(QRectF(1.5, 2.5, 15, 13), 3, 3)
        p.drawLine(QPointF(5, 6), QPointF(9, 6))
        p.setBrush(QColor(color_hex))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(9, 9.5, 5, 3.5), 1, 1)
    elif kind == "mic":
        p.drawRoundedRect(QRectF(6.5, 2.5, 5.0, 8.2), 2.5, 2.5)
        p.drawArc(QRectF(4.2, 6.0, 9.6, 7.6), 0, -180 * 16)
        p.drawLine(QPointF(9.0, 13.6), QPointF(9.0, 15.8))
        p.drawLine(QPointF(6.6, 15.8), QPointF(11.4, 15.8))
    elif kind == "gear":
        p.drawEllipse(QPointF(c, c), 2.6, 2.6)
        p.drawEllipse(QPointF(c, c), 5.2, 5.2)
        for i in range(8):
            ang = math.radians(i * 45.0)
            p.drawLine(
                QPointF(c + 5.4 * math.cos(ang), c + 5.4 * math.sin(ang)),
                QPointF(c + 7.0 * math.cos(ang), c + 7.0 * math.sin(ang)),
            )
    elif kind == "minus":
        p.drawLine(QPointF(4.5, c), QPointF(size - 4.5, c))
    elif kind == "close":
        p.drawLine(QPointF(5.0, 5.0), QPointF(size - 5.0, size - 5.0))
        p.drawLine(QPointF(size - 5.0, 5.0), QPointF(5.0, size - 5.0))
    elif kind == "back":
        p.drawLine(QPointF(13.5, c), QPointF(4.5, c))
        p.drawLine(QPointF(8.2, c - 3.6), QPointF(4.5, c))
        p.drawLine(QPointF(8.2, c + 3.6), QPointF(4.5, c))

    p.end()
    pix.setDevicePixelRatio(dpr)
    return QIcon(pix)


def draw_sunsee_mark(painter: QPainter, x: float, y: float, size: float, color: QColor) -> None:
    """Renders the exact 3-circle G1-tangent SUNSEE 05B vector mark via QtSvg."""
    hex_col = color.name(QColor.NameFormat.HexRgb)
    opacity = round(color.alphaF(), 3)
    key = (hex_col, opacity)
    renderer = _SVG_CACHE.get(key)
    if renderer is None:
        # Tight natural glyph viewBox: x [236, 788] (w=552), y [286, 738] (h=452)
        svg_xml = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="236 286 552 452">'
            f'<g fill="{hex_col}" fill-opacity="{opacity}">'
            f'<path d="{_SUNSEE_HALF_PATH}"/>'
            f'<path d="{_SUNSEE_HALF_PATH}" transform="rotate(180 512 512)"/>'
            f'</g></svg>'
        )
        renderer = QSvgRenderer(QByteArray(svg_xml.encode("utf-8")))
        if len(_SVG_CACHE) > 32:
            _SVG_CACHE.clear()
        _SVG_CACHE[key] = renderer

    h = size * (452.0 / 552.0)
    renderer.render(painter, QRectF(x, y, size, h))


def load_sunsee_icon(base_dir: Path) -> QIcon:
    ico = base_dir / "assets" / "sunsee.ico"
    png = base_dir / "assets" / "sunsee.png"
    if ico.exists():
        return QIcon(str(ico))
    if png.exists():
        return QIcon(str(png))
    pix = QPixmap(128, 128)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FF5424"))
    p.drawRoundedRect(QRectF(8, 8, 112, 112), 28, 28)
    draw_sunsee_mark(p, 29, 36, 70, QColor("#FFFFFF"))
    p.end()
    return QIcon(pix)
