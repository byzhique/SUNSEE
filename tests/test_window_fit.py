import os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QScrollArea,QPushButton
from PySide6.QtGui import QIcon
from PySide6.QtCore import QPoint, QRect, Qt, QSize
from PySide6.QtTest import QTest
from app_shell import SunseeAppWindow
from meeting_recorder import MeetingRecorder

class Layout(unittest.TestCase):
    def setUp(self):
        self.app=QApplication.instance() or QApplication([])
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        path=Path(temp.name);n=lambda *a: None
        m=MeetingRecorder(path,None,SimpleNamespace(vad_path=None),None,dict)
        self.w=SunseeAppWindow(path,QIcon(),dict,n,lambda:'mic',lambda:[],n,n,m,n,n,n)
        self.m=m;self.w.show();self.app.processEvents()
    def tearDown(self):
        self.w.hide();self.w.deleteLater();self.app.processEvents()
    def test_tray_and_close(self):
        from unittest.mock import Mock
        cfg = {"hotkey": {"trigger_key": "f9"}}
        self.w.get_cfg = lambda: cfg
        self.w.notify_tray = Mock()
        self.w.on_quit_app = Mock()
        self.w.refresh_home_data()
        self.assertIn("F9", self.w.dictation_hint.text())
        self.assertLess(self.w.dictation_hint.geometry().bottom(), self.w.tile_dictate.y())
        self.assertLessEqual(self.w.tile_dictate.height(), 44)
        self.w.tile_dictate.click()
        self.assertFalse(self.w.isVisible())
        self.w.show()
        self.w.close()
        self.w.notify_tray.assert_called_once()
        self.w.on_quit_app.assert_not_called()
        self.assertIn("F9", self.w.notify_tray.call_args.args[1])
        cfg["ui"]["close_action"] = "quit"
        self.w.show()
        self.w.titlebar.btn_close.click()
        self.w.on_quit_app.assert_called_once()

    def test_mac_login_script(self):
        import plistlib
        from unittest.mock import patch
        import dashboard_ui
        folder = self.w.project_dir
        plist = folder / "test.plist"
        with patch.object(dashboard_ui, "IS_MAC", True), patch.object(
            dashboard_ui, "MAC_LAUNCH_AGENT_PLIST", plist
        ):
            dashboard_ui.set_autostart_enabled(True, folder)
            args = plistlib.loads(plist.read_bytes())["ProgramArguments"]
            self.assertEqual(Path(args[1]), Path(dashboard_ui.__file__).resolve().with_name("main.py"))
            self.assertEqual(args[-1], "--silent")
            dashboard_ui.set_autostart_enabled(False, folder)
            self.assertFalse(plist.exists())

    def test_fit(self):
        w=self.w;area=w.screen().availableGeometry()
        for page in (1,2):
            with self.subTest(page=page):
                w.navigate_to(page,animate=False);self.app.processEvents()
                self.assertTrue(area.contains(w.geometry()))
    def test_reflow(self):
        w=self.w
        for page in (0,1,2):
            w.navigate_to(page,animate=False);w.resize(900,540);QTest.qWait(50)
            if page==1:self.assertEqual(w.stack.currentWidget().horizontalScrollBar().maximum(),0)
            for sc in w.stack.currentWidget().findChildren(QScrollArea):
                if sc.widget() and sc.isVisible():
                    self.assertNotEqual(sc.horizontalScrollBarPolicy(),Qt.ScrollBarAlwaysOff)
    def test_resize(self):
        w=self.w
        for page in (0,1,2):
            w.navigate_to(page,animate=False);self.app.processEvents()
            w.setGeometry(8,8,650,440);self.app.processEvents()
            pos=QPoint(w.width()-9,w.height()-9);grip=w.childAt(pos) or w
            local=grip.mapFrom(w,pos)
            QTest.mousePress(grip,Qt.LeftButton,pos=local)
            QTest.mouseMove(grip,local+QPoint(45,37))
            QTest.mouseRelease(grip,Qt.LeftButton,pos=local)
            self.assertEqual(w.size(),QSize(695,477))
            w.navigate_to(0,animate=False);w.navigate_to(page,animate=False)
            self.assertEqual(w.size(),QSize(695,477))
    def test_demo_lifecycle(self):
        self.w.navigate_to(0, animate=False)
        self.assertTrue(self.w.demo.timer.isActive())
        self.w.navigate_to(1, animate=False)
        self.assertFalse(self.w.demo.timer.isActive())
        self.w.navigate_to(0, animate=False)
        self.w.hide()
        self.assertFalse(self.w.demo.timer.isActive())

    def test_general_narrow(self):
        w=self.w;w.navigate_to(2,0,False);w.resize(800,530);QTest.qWait(60)
        self.assertEqual(w.settings_panel.stack.currentWidget().horizontalScrollBar().maximum(),0)
