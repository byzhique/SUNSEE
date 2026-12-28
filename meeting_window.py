"""SUNSEE v3.0 Embedded Meeting Stage Panel (inside Frameless Single-Stage Shell).
Features:
- Left Auto-Saved Meeting Archive list (loads/creates/deletes local sessions from meetings/*.json).
- Control bar with Start / Pause / Stop & Summarize, Windows System Loopback toggle (线上会录对方声音),
  and VAD smart-breath max interval (5s / 10s / 15s / 30s).
- Dual rich-editorial HTML panes distinguishing [我] vs [对方] and clean executive AI minutes.
"""
from __future__ import annotations

import html as _html
from pathlib import Path
import re
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
import pyperclip

from theme import SegmentedControl, ToggleSwitch, get_palette


class MeetingPanel(QWidget):
    """Full closed-loop Meeting Recorder workspace embedded inside SunseeAppWindow."""

    def __init__(
        self,
        meeting_recorder,
        get_cfg: Callable[[], dict],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("PageCanvas")
        self.meeting = meeting_recorder
        self.get_cfg = get_cfg
        self._entries_cache: list[tuple[str, str, str]] = []
        self._minutes_md: str = ""
        self._loading_archive = False

        outer = QHBoxLayout(self)
        outer.setContentsMargins(20, 8, 22, 20)
        outer.setSpacing(14)

        # ── Left Archive Drawer (Auto-saved local meetings) ──
        self.archive_panel = arch = QFrame()
        arch.setObjectName("ArchivePane")
        arch.setFixedWidth(196)
        al = QVBoxLayout(arch)
        al.setContentsMargins(12, 14, 12, 12)
        al.setSpacing(8)

        self.archive_header = ah = QHBoxLayout()
        at = QLabel("历史会议")
        at.setProperty("class", "CardTitle")
        self.btn_new_session = QPushButton("+ 新建")
        self.btn_new_session.setProperty("class", "SecondaryBtn")
        self.btn_new_session.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new_session.clicked.connect(self._on_new_session)
        ah.addWidget(at)
        ah.addStretch(1)
        ah.addWidget(self.btn_new_session)
        al.addLayout(ah)

        sub_hint = QLabel("会议自动保存到本机")
        sub_hint.setProperty("class", "HintLabel")
        sub_hint.setWordWrap(True)
        al.addWidget(sub_hint)

        self.lst_archives = QListWidget()
        self.lst_archives.setObjectName("ArchiveList")
        self.lst_archives.setWordWrap(True)
        self.lst_archives.currentItemChanged.connect(self._on_archive_selected)
        al.addWidget(self.lst_archives, 1)

        self.btn_del_archive = QPushButton("删除选中记录")
        self.btn_del_archive.setProperty("class", "SecondaryBtn")
        self.btn_del_archive.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_del_archive.clicked.connect(self._on_delete_archive)
        al.addWidget(self.btn_del_archive)
        outer.addWidget(arch)

        # ── Right Main Workspace ──
        right = QVBoxLayout()
        right.setSpacing(12)

        # Control Bar Sheet
        ctrl = QFrame()
        ctrl.setProperty("class", "Sheet")
        self.tools = QHBoxLayout(ctrl)
        self.tools.setContentsMargins(14, 10, 14, 10)
        self.tools.setSpacing(8)
        cl = QHBoxLayout()
        self.tools.addLayout(cl)
        cl.setContentsMargins(0,0,0,0)
        cl.setSpacing(10)

        self.btn_start = QPushButton("开始记录")
        self.btn_start.setProperty("class", "PrimaryBtn")
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(self._on_start_or_resume)

        self.btn_pause = QPushButton("暂停")
        self.btn_pause.setProperty("class", "SecondaryBtn")
        self.btn_pause.setEnabled(False)
        self.btn_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pause.clicked.connect(self._on_pause)

        self.btn_stop = QPushButton("结束并出纪要")
        self.btn_stop.setProperty("class", "SecondaryBtn")
        self.btn_stop.setEnabled(False)
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.clicked.connect(self._on_stop_and_summarize)

        cl.addWidget(self.btn_start)
        cl.addWidget(self.btn_pause)
        cl.addWidget(self.btn_stop)

        # System Audio Loopback toggle (for online meetings on headphones/speakers)
        self.tog_loopback = ToggleSwitch()
        loop_supported = self.meeting.is_loopback_supported() if self.meeting else False
        self.tog_loopback.setChecked(
            self.meeting.is_loopback_enabled() if self.meeting else False
        )
        self.tog_loopback.setEnabled(loop_supported)
        self.tog_loopback.toggled.connect(self._on_toggle_loopback)

        lbl_lb = QLabel("录电脑声音")
        lbl_lb.setProperty("class", "HintLabel")
        lbl_lb.setToolTip("开启后同时录制耳机/扬声器里的对方发言，并自动区分「我」与「对方」")

        cl.addSpacing(6)
        cl.addWidget(lbl_lb)
        cl.addWidget(self.tog_loopback)
        cl.addStretch(1)

        lbl_freq = QLabel("智能断句上限")
        lbl_freq.setProperty("class", "HintLabel")
        lbl_freq.setToolTip("遇到说话停顿自动按完整句切分；连续说话不换气时按该秒数兜底刷新")

        self.seg_interval = SegmentedControl([
            ("5", "5秒"),
            ("10", "10秒"),
            ("15", "15秒"),
            ("30", "30秒"),
        ])
        self.seg_interval.set_value("10")
        self.seg_interval.changed.connect(self._on_interval_changed)

        self.lbl_timer = QLabel("● 待机 00:00")
        self.lbl_timer.setObjectName("StatusPill")

        cl = QHBoxLayout()
        cl.setSpacing(8)
        self.tools.addLayout(cl)
        cl.addWidget(lbl_freq)
        cl.addWidget(self.seg_interval)
        cl.addStretch(1)
        cl.addWidget(self.lbl_timer)
        right.addWidget(ctrl)

        # Dual Rich-Editorial Panes
        self.panes = panes = QHBoxLayout()
        panes.setSpacing(12)

        tr_sheet = QFrame()
        tr_sheet.setProperty("class", "Sheet")
        trl = QVBoxLayout(tr_sheet)
        trl.setContentsMargins(18, 14, 18, 14)
        trl.setSpacing(8)
        tr_head = QHBoxLayout()
        tr_t = QLabel("实时逐字记录")
        tr_t.setProperty("class", "CardTitle")
        b_copy_tr = QPushButton("复制全文")
        b_copy_tr.setProperty("class", "SecondaryBtn")
        b_copy_tr.clicked.connect(self._copy_transcript)
        tr_head.addWidget(tr_t)
        tr_head.addStretch(1)
        tr_head.addWidget(b_copy_tr)
        trl.addLayout(tr_head)

        self.txt_transcript = QTextBrowser()
        self.txt_transcript.setOpenExternalLinks(False)
        self.txt_transcript.setFrameShape(QFrame.Shape.NoFrame)
        self.txt_transcript.setStyleSheet("background: transparent; border: none;")
        trl.addWidget(self.txt_transcript, 1)
        panes.addWidget(tr_sheet, 1)

        mn_sheet = QFrame()
        mn_sheet.setProperty("class", "Sheet")
        mnl = QVBoxLayout(mn_sheet)
        mnl.setContentsMargins(18, 14, 18, 14)
        mnl.setSpacing(8)
        mn_head = QHBoxLayout()
        mn_t = QLabel("AI 会议纪要")
        mn_t.setProperty("class", "CardTitle")
        self.btn_regen = QPushButton("生成纪要")
        self.btn_regen.setProperty("class", "SecondaryBtn")
        self.btn_regen.clicked.connect(self._on_generate_minutes)
        b_copy_mn = QPushButton("复制")
        b_copy_mn.setProperty("class", "SecondaryBtn")
        b_copy_mn.clicked.connect(self._copy_minutes)
        b_export = QPushButton("导出")
        b_export.setProperty("class", "SecondaryBtn")
        b_export.clicked.connect(self._on_export)
        mn_head.addWidget(mn_t)
        mn_head.addStretch(1)
        mn_head.addWidget(self.btn_regen)
        mn_head.addWidget(b_copy_mn)
        mn_head.addWidget(b_export)
        mnl.addLayout(mn_head)

        self.txt_minutes = QTextBrowser()
        self.txt_minutes.setOpenExternalLinks(False)
        self.txt_minutes.setFrameShape(QFrame.Shape.NoFrame)
        self.txt_minutes.setStyleSheet("background: transparent; border: none;")
        mnl.addWidget(self.txt_minutes, 1)
        panes.addWidget(mn_sheet, 1)

        right.addLayout(panes, 1)
        outer.addLayout(right, 1)

        if self.meeting is not None:
            self.meeting.save_failed.connect(self._on_save_failed)
            self.meeting.loopback_failed.connect(self._on_loopback_failed)
            self.meeting.chunk_added.connect(self._on_chunk)
            self.meeting.state_changed.connect(self._on_state)
            self.meeting.elapsed_updated.connect(self._on_elapsed)
            self.meeting.minutes_ready.connect(self._on_minutes_ready)
            self.meeting.archives_changed.connect(self.refresh_archives)

        self.refresh_archives()
        self.apply_palette(self._current_palette())

    def fit_viewport(self, width):
        compact = width < 780
        self.archive_panel.setFixedWidth(146 if compact else 182)
        self.archive_header.setDirection(QHBoxLayout.TopToBottom if compact else QHBoxLayout.LeftToRight)
        margin = 10 if compact else 18
        self.layout().setContentsMargins(margin, 8, margin, 18)
        available = width - self.archive_panel.width() - 2 * margin - self.layout().spacing()
        for layout, threshold in ((self.tools, 876), (self.panes, 760)):
            direction = QHBoxLayout.LeftToRight if available >= threshold else QHBoxLayout.TopToBottom
            if layout.direction() != direction:
                layout.setDirection(direction)

    def _current_palette(self) -> dict[str, str]:
        return get_palette(str(self.get_cfg().get("ui", {}).get("theme_mode", "time")))

    def apply_palette(self, pal: dict[str, str]) -> None:
        self.tog_loopback.apply_palette(pal)
        self._render_transcript_html(pal)
        self._render_minutes_html(pal)

    def refresh_archives(self) -> None:
        if self.meeting is None:
            return
        self._loading_archive = True
        try:
            cur_sid = self.meeting.session_id
            self.lst_archives.clear()
            for info in self.meeting.list_archives():
                sid = info["session_id"]
                dt_short = str(info.get("started_at", ""))[5:]  # MM-DD HH:MM
                title = info.get("title") or "会议记录"
                badge = " · 已出纪要" if info.get("has_minutes") else ""
                it = QListWidgetItem(f"{title}\n{dt_short}{badge}")
                it.setData(Qt.ItemDataRole.UserRole, sid)
                self.lst_archives.addItem(it)
                if sid == cur_sid:
                    self.lst_archives.setCurrentItem(it)
        finally:
            self._loading_archive = False

    def _on_archive_selected(self, cur: QListWidgetItem | None, _prev=None) -> None:
        if self._loading_archive or cur is None or self.meeting is None:
            return
        if self.meeting.get_state() != "idle":
            return
        sid = cur.data(Qt.ItemDataRole.UserRole)
        data = self.meeting.load_archive(str(sid))
        if not data:
            return
        self._entries_cache = [
            (str(e.get("ts", "")), str(e.get("speaker", "")), str(e.get("text", "")))
            for e in (data.get("entries") or [])
        ]
        self._minutes_md = str(data.get("minutes", ""))
        self._render_transcript_html()
        self._render_minutes_html()
        dur = int(data.get("duration_sec", 0))
        mm, ss = divmod(dur, 60)
        self.lbl_timer.setText(f"● 历史 {mm:02d}:{ss:02d}")

    def _on_delete_archive(self) -> None:
        if self.meeting is None or self.meeting.get_state() != "idle":
            return
        cur = self.lst_archives.currentItem()
        if not cur:
            return
        sid = str(cur.data(Qt.ItemDataRole.UserRole))
        self.meeting.delete_archive(sid)
        if self.meeting.session_id == sid:
            self._on_new_session()

    def _on_new_session(self) -> None:
        if self.meeting is not None and self.meeting.get_state() != "idle":
            self.meeting.stop()
        if self.meeting is not None:
            self.meeting.session_id = ""
            self.meeting.entries.clear()
            self.meeting.minutes_text = ""
        self._entries_cache = []
        self._minutes_md = ""
        self.lst_archives.clearSelection()
        self._render_transcript_html()
        self._render_minutes_html()
        self.lbl_timer.setText("● 待机 00:00")

    def _on_save_failed(self) -> None:
        QMessageBox.warning(self, "存档失败", "无法保存会议，请检查磁盘空间和写入权限，并在关闭前导出记录。")

    def _on_loopback_failed(self) -> None:
        self.tog_loopback.setChecked(False)
        QMessageBox.warning(self, "录电脑声音失败", "当前仅录制麦克风，请检查系统音频设备。")

    def _on_toggle_loopback(self, checked: bool) -> None:
        if self.meeting is not None:
            self.meeting.set_loopback_enabled(checked)

    def _render_transcript_html(self, pal: dict[str, str] | None = None) -> None:
        if pal is None:
            pal = self._current_palette()
        if not self._entries_cache:
            self.txt_transcript.setHtml(
                f'<div style="color:{pal["text_muted"]};font-size:13px;line-height:1.8;padding:8px 2px;">'
                '开始记录后，转写内容会自动分段保存。<br>'
                '开启「录电脑声音」可同时记录对方发言。'
                '</div>'
            )
            return
        blocks = []
        for item in self._entries_cache:
            if len(item) == 2:
                ts, txt = item
                spk = ""
            else:
                ts, spk, txt = item
            spk_html = ""
            if spk == "我":
                spk_html = f'&nbsp;&nbsp;<span style="color:{pal["accent_text"]};font-weight:700;">我</span>'
            elif spk:
                spk_html = f'&nbsp;&nbsp;<span style="color:{pal["peer_tag"]};font-weight:700;">{_html.escape(spk)}</span>'
            blocks.append(
                f'<div style="margin-bottom:13px;">'
                f'<div style="font-family:Consolas,monospace;font-size:11px;color:{pal["text_muted"]};'
                f'letter-spacing:0.4px;margin-bottom:2px;">{_html.escape(ts)}{spk_html}</div>'
                f'<div style="font-size:13px;color:{pal["text"]};line-height:1.68;">{_html.escape(txt)}</div>'
                f'</div>'
            )
        self.txt_transcript.setHtml(
            '<div style="font-family:\'PingFang SC\',\'Microsoft YaHei UI\',sans-serif;padding:4px 2px;">'
            + "".join(blocks)
            + '</div>'
        )
        sb = self.txt_transcript.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _format_inline_md(self, text: str, pal: dict[str, str]) -> str:
        safe = _html.escape(text)
        return re.sub(r"\*\*(.+?)\*\*", rf'<b style="color:{pal["text"]};">\1</b>', safe)

    def _render_minutes_html(self, pal: dict[str, str] | None = None) -> None:
        if pal is None:
            pal = self._current_palette()
        md = self._minutes_md.strip()
        if not md:
            self.txt_minutes.setHtml(
                f'<div style="color:{pal["text_muted"]};font-size:13px;line-height:1.8;padding:8px 2px;">'
                '生成纪要后，这里将显示摘要、结论和待办事项。'
                '</div>'
            )
            return

        parts: list[str] = []
        in_list = False
        accent = pal["accent"]
        txt_col = pal["text"]
        sub_col = pal["text_secondary"]

        def _close_list():
            nonlocal in_list
            if in_list:
                parts.append("</ul>")
                in_list = False

        for raw_line in md.splitlines():
            line = raw_line.strip()
            if not line:
                _close_list()
                continue
            if line.startswith("#"):
                _close_list()
                heading = re.sub(r"^#+\s*", "", line)
                if parts:
                    parts.append('<div style="margin-top:14px;"></div>')
                parts.append(
                    f'<div style="font-size:14px;font-weight:700;color:{txt_col};margin:2px 0 8px 0;">'
                    f'<span style="color:{accent};font-size:10px;">●</span>&nbsp;&nbsp;{_html.escape(heading)}'
                    f'</div>'
                )
            elif re.match(r"^[-*•]\s+", line):
                item_body = re.sub(r"^[-*•]\s+", "", line)
                m_kv = re.match(r"^([^：:]{1,12}[：:])\s*(.+)$", item_body)
                if m_kv and "**" not in m_kv.group(1):
                    rendered = (
                        f'<b style="color:{txt_col};">{_html.escape(m_kv.group(1))}</b> '
                        f'{self._format_inline_md(m_kv.group(2), pal)}'
                    )
                else:
                    rendered = self._format_inline_md(item_body, pal)
                if not in_list:
                    parts.append(f'<ul style="margin:4px 0 8px 0;padding-left:18px;color:{sub_col};">')
                    in_list = True
                parts.append(f'<li style="font-size:13px;line-height:1.72;margin-bottom:6px;color:{txt_col};">{rendered}</li>')
            else:
                _close_list()
                parts.append(
                    f'<p style="font-size:13px;line-height:1.72;color:{sub_col};margin:0 0 8px 0;">'
                    f'{self._format_inline_md(line, pal)}</p>'
                )
        _close_list()

        self.txt_minutes.setHtml(
            '<div style="font-family:\'PingFang SC\',\'Microsoft YaHei UI\',sans-serif;padding:4px 2px;">'
            + "".join(parts)
            + '</div>'
        )

    def _on_interval_changed(self, val: str) -> None:
        if self.meeting is not None:
            self.meeting.set_interval(int(val))

    def _on_start_or_resume(self) -> None:
        if self.meeting is None:
            return
        self.meeting.set_interval(int(self.seg_interval.value()))
        self.meeting.set_loopback_enabled(self.tog_loopback.isChecked())
        if self.meeting.get_state() == "paused":
            self.meeting.resume()
        else:
            self._entries_cache = []
            self._minutes_md = ""
            self._render_transcript_html()
            self._render_minutes_html()
            self.meeting.start(clear_previous=True)

    def _on_pause(self) -> None:
        if self.meeting is not None:
            self.meeting.pause()

    def _on_stop_and_summarize(self) -> None:
        if self.meeting is None:
            return
        self.meeting.stop()
        if self.meeting.entries:
            self.meeting.generate_minutes_async()

    def _on_generate_minutes(self) -> None:
        if self.meeting is not None:
            self.meeting.generate_minutes_async()

    def _on_chunk(self, ts: str, speaker: str, text: str) -> None:
        self._entries_cache.append((ts, speaker, text))
        self._render_transcript_html()

    def _on_elapsed(self, sec: int) -> None:
        mm, ss = divmod(sec, 60)
        hh, mm = divmod(mm, 60)
        t_str = f"{hh:02d}:{mm:02d}:{ss:02d}" if hh else f"{mm:02d}:{ss:02d}"
        st = self.meeting.get_state() if self.meeting else "idle"
        prefix = "● 录制中" if st == "recording" else "● 已暂停"
        self.lbl_timer.setText(f"{prefix} {t_str}")

    def _on_state(self, st: str) -> None:
        is_idle = st == "idle"
        self.lst_archives.setEnabled(is_idle)
        self.btn_new_session.setEnabled(is_idle)
        self.btn_del_archive.setEnabled(is_idle)
        if st == "recording":
            self.btn_start.setEnabled(False)
            self.btn_start.setText("录制中")
            self.btn_pause.setEnabled(True)
            self.btn_stop.setEnabled(True)
            self.btn_regen.setEnabled(True)
        elif st == "paused":
            self.btn_start.setEnabled(True)
            self.btn_start.setText("继续")
            self.btn_pause.setEnabled(False)
            self.btn_stop.setEnabled(True)
        elif st == "summarizing":
            self.btn_start.setEnabled(False)
            self.btn_pause.setEnabled(False)
            self.btn_stop.setEnabled(False)
            self.btn_regen.setEnabled(False)
            self.lbl_timer.setText("● 提炼纪要中…")
        else:
            self.btn_start.setEnabled(True)
            self.btn_start.setText("开始记录")
            self.btn_pause.setEnabled(False)
            self.btn_stop.setEnabled(False)
            self.btn_regen.setEnabled(True)
            self.lbl_timer.setText("● 已自动归档")

    def _on_minutes_ready(self, ok: bool, content: str) -> None:
        self.btn_regen.setEnabled(True)
        if ok:
            self._minutes_md = content
            self._render_minutes_html()
        else:
            QMessageBox.warning(self, "AI 纪要生成提示", content)

    def _copy_transcript(self) -> None:
        lines = []
        for item in self._entries_cache:
            ts, spk, txt = item if len(item) == 3 else (item[0], "", item[1])
            tag = f" {spk}：" if spk else " "
            lines.append(f"[{ts}]{tag}{txt}")
        raw = "\n".join(lines)
        if raw.strip():
            pyperclip.copy(raw)
            QMessageBox.information(self, "已复制", "已复制会议逐字记录。")

    def _copy_minutes(self) -> None:
        if self._minutes_md.strip():
            pyperclip.copy(self._minutes_md)
            QMessageBox.information(self, "已复制", "已复制 AI 会议纪要。")

    def _on_export(self) -> None:
        if self.meeting is None:
            return
        if not self._entries_cache and not self._minutes_md.strip():
            QMessageBox.information(self, "暂无内容", "请先录制会议或选择一条历史记录后再导出。")
            return
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "导出会议记录",
            str(Path.home() / "Desktop" / "SUNSEE_会议纪要.md"),
            "Markdown 文件 (*.md);;文本文件 (*.txt)",
        )
        if not path_str:
            return
        self.meeting.minutes_text = self._minutes_md
        self.meeting.export_to_file(Path(path_str))
        QMessageBox.information(self, "导出成功", f"已导出至：\n{path_str}")