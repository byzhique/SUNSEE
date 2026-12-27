import os, unittest
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
from PySide6.QtWidgets import QApplication
from dashboard_ui import SettingsPanel, PROVIDER_PRESETS
from capsule_ui import BreathingCapsuleOverlay
app=QApplication.instance() or QApplication([])
class VoiceUI(unittest.TestCase):
    def setUp(self):
        self.cfg={}
        self.p=SettingsPanel(Path.cwd(),lambda:self.cfg,lambda:None,lambda:'',lambda:[],lambda:None,lambda cb:None,lambda m:None)
        self.c=BreathingCapsuleOverlay(lambda:self.cfg)
    def tearDown(self):
        self.c.hide();self.c.deleteLater();self.p.deleteLater()
    def test_middle(self):
        self.assertIn('鼠标中键', self.c._standby_hint_text())
        self.cfg['hotkey']={'trigger_key':'xbutton1'}
        self.p._reset_default_hotkey()
        self.assertEqual(self.cfg['hotkey']['trigger_key'],'mbutton')
        self.assertIn('中键', self.p.btn_bind_key.text())
    def test_position(self):
        c=self.c; area=app.primaryScreen().availableGeometry()
        c._user_moved=True;c.move(1,2);c.enter_standby_mode()
        self.assertLessEqual(abs(c.geometry().center().x()-area.center().x()),1)
        self.assertTrue(.03<(c.y()-area.y())/area.height()<.06)
        self.assertLessEqual(c.width(),156);self.assertLessEqual(c.height(),34)
        y=c.y();c.set_capsule_state('listening');self.assertLess(c.width(),96);c.set_capsule_state('thinking');c._settle_to_idle();self.assertFalse(c.isVisible())
        c._settle_to_idle();c.btn_min.click();self.assertFalse(c.isVisible())
    def test_preset(self):
        p=self.p;p.load_llm_data();p.edt_cloud_key.setText('test-only');p._save_llm_settings()
        for name in ('千问','智谱','硅基流动','OpenAI','自定义'):
            target=next((k for k in PROVIDER_PRESETS if name in k),None)
            self.assertIsNotNone(target,name);p.cmb_preset.setCurrentText(target)
            self.assertFalse(p.edt_cloud_key.text());self.assertFalse(p.edt_cloud_key.isReadOnly())
            if name!='自定义':
                self.assertTrue(p.edt_cloud_url.text().startswith('https://'));self.assertTrue(p.edt_cloud_model.text())
            p.edt_cloud_key.setText('draft-only')
        p.load_llm_data();self.assertEqual(p.cmb_preset.currentIndex(),0);self.assertEqual(p.edt_cloud_key.text(),'test-only')
        p.edt_cloud_url.textEdited.emit('https://example.org');self.assertFalse(p.edt_cloud_key.text())
    def test_draft(self):
        p=self.p;p.load_llm_data();p.cmb_preset.setCurrentIndex(1)
        p._test_llm_connection()
        self.assertNotIn('llm',self.cfg)
        self.assertIn('密钥',p.lbl_test_result.text())
    def test_local_toggle_keeps_saved_key(self):
        p=self.p;p.load_llm_data();p.edt_cloud_key.setText('sample');p._save_llm_settings()
        p.cmb_preset.setCurrentIndex(1);p._on_toggle_use_local(True)
        self.assertEqual(self.cfg['llm']['cloud']['api_key'],'sample')
        self.assertEqual(self.cfg['llm']['active_provider'],'local')
    def test_offline(self):
        from llm_refiner import TextRefiner
        from unittest.mock import patch
        with patch('httpx.Client',side_effect=AssertionError('network disabled')) as net:
            out,note=TextRefiner(Path('missing.yaml')).smart_rewrite('明天见',{'cloud':{'model':'x','base_url':'https://example.org','api_key':' '}})
            net.assert_not_called();self.assertEqual((out,note),('明天见','fallback_no_key'))
    def test_minutes(self):
        from meeting_recorder import MeetingRecorder
        from unittest.mock import patch
        from types import SimpleNamespace
        from PySide6.QtCore import Qt
        import threading
        m=MeetingRecorder(Path.cwd(),None,SimpleNamespace(vad_path=None),None,lambda:{})
        m.entries=[('12:00','我','开会')];done=threading.Event();result=[]
        m.minutes_ready.connect(lambda ok,msg:(result.append((ok,msg)),done.set()),Qt.DirectConnection)
        with patch('httpx.Client',side_effect=AssertionError('no network')) as net:
            m.generate_minutes_async();self.assertTrue(done.wait(3));net.assert_not_called()
        self.assertFalse(result[0][0]);self.assertIn('密钥',result[0][1]);self.assertTrue(m.entries)
    def test_cloud_ui(self):
        from PySide6.QtWidgets import QPushButton,QLineEdit
        p=self.p;p.load_llm_data();self.assertTrue(any('Gemini' in k for k in PROVIDER_PRESETS))
        self.assertFalse(any(b.text()=='显示' for b in p.cloud_card.findChildren(QPushButton)))
        self.assertEqual(p.edt_cloud_key.echoMode(),QLineEdit.EchoMode.Password)
        p.load_overview_data();self.assertNotIn('体验',p.lbl_status_pill.text())
    def test_focus_wave(self):
        from PySide6.QtCore import QRect, Qt
        c=self.c;c.enter_standby_mode();home=c.pos()
        c.set_capsule_state('smart_listening');c._place_feedback(QRect(350,650,2,20))
        self.assertTrue(590<c.y()<650);self.assertTrue(abs(c.geometry().center().x()-350)<3)
        self.assertTrue(c.testAttribute(Qt.WA_TransparentForMouseEvents))
        at=c.pos();c.set_capsule_state('thinking');self.assertEqual(c.pos(),at)
        c.set_capsule_state('done');self.assertEqual(c.pos(),at);c._settle_to_idle()
        self.assertFalse(c.isVisible());self.assertFalse(c._standby_pinned)
    def test_edge(self):
        from PySide6.QtCore import QRect
        c=self.c;c.set_capsule_state('listening');c._place_feedback(QRect(1,1,1,20))
        self.assertTrue(c.y()>21);self.assertGreaterEqual(c.x(),0)
    def test_no_focus_fallback(self):
        from PySide6.QtCore import QRect
        from unittest.mock import patch
        with patch('capsule_ui.QCursor.pos',return_value=QRect(701,650,1,1).topLeft()):
            self.c.set_capsule_state('listening')
        self.assertLessEqual(abs(self.c.geometry().center().x()-app.primaryScreen().availableGeometry().center().x()),2)
    def test_glass(self):
        c=self.c;c.enter_standby_mode()
        self.assertEqual(c._standby_hint_text(),'鼠标中键（滚轮按下）')
        for state,title in [('listening','聆听中'),('smart_listening','聆听中'),('thinking','整理中'),('done','已输入')]:
            c.set_capsule_state(state);self.assertEqual(c._status_text(),title)
            self.assertLess(c.height(),32)
            color=c.grab().toImage().pixelColor(8,14)
            self.assertGreater(color.lightness(),210);self.assertTrue(80<color.alpha()<210)
        self.cfg['hotkey']={'trigger_key':'xbutton1'}
        self.assertIn('后退',c._standby_hint_text());self.assertNotIn('中键',c._standby_hint_text())
    def test_standby_home(self):
        from PySide6.QtCore import QPoint,Qt,QEvent
        from PySide6.QtTest import QTest
        from PySide6.QtGui import QEnterEvent
        c=self.c;opens=[];c.on_open_home=lambda:opens.append(1);c.enter_standby_mode()
        self.assertEqual(c.width(),96);self.assertFalse(c.toolTip())
        center=c.geometry().center();pt=c.rect().center()
        app.sendEvent(c,QEnterEvent(pt,pt,center))
        self.assertEqual(c._standby_caption(),'双击打开首页');self.assertTrue(c.btn_close.isVisible())
        self.assertEqual(c.geometry().center(),center);c.grab()
        app.sendEvent(c,QEvent(QEvent.Leave));self.assertEqual(c.width(),96)
        self.assertEqual(c._standby_caption(),'按住中键');self.assertEqual(c.geometry().center(),center)
        QTest.mouseDClick(c,Qt.LeftButton,pos=c.rect().center());self.assertEqual(opens,[1]);self.assertFalse(c.isVisible())
    def test_branded_wave(self):
        c=self.c;c.set_capsule_state('listening');c.push_level(.8)
        for _ in range(8):c._tick()
        im=c.grab().toImage()
        def tinted(x,y):
            col=im.pixelColor(x,y);return abs(col.blue()-col.red())<10 and col.lightness()<145 and col.alpha()>200
        for left,right in [(10,18),(19,34),(35,42)]:
            self.assertTrue(any(tinted(x,y) for x in range(left,right) for y in range(6,22)))
        self.assertFalse(any(im.pixelColor(x,14).red()-im.pixelColor(x,14).blue()>50 for x in range(8,44)))
    def test_key_caption(self):
        c=self.c;c.enter_standby_mode()
        for key,caption in [('rmenu','按住右Alt'),('xbutton1','按住后退键'),('mbutton','按住中键'),('f9','按住F9')]:
            self.cfg['hotkey']={'trigger_key':key};c.refresh_binding();c.grab()
            self.assertEqual(c._standby_caption(),caption)
            self.assertEqual(c.width(),c._caption_width())
    def test_first_use(self):
        from PySide6.QtTest import QTest
        c=self.c;c.enter_standby_mode(first_use=True);self.assertGreater(c.width(),190)
        self.assertIn('中键',c._guide_title());self.assertGreaterEqual(c._guide_timer.interval(),7000)
        c.grab();c._guide_timer.start(30);QTest.qWait(290);self.assertFalse(c.isVisible())
        c.enter_standby_mode();self.assertLessEqual(c._guide_timer.interval(),2500)
        c.set_capsule_state('listening');self.assertFalse(c._guide_timer.isActive())
        c.set_capsule_state('done');QTest.qWait(560);self.assertFalse(c.isVisible())
    def test_mic_selector(self):
        from unittest.mock import patch
        switched = []
        p = SettingsPanel(
            Path.cwd(), lambda: self.cfg, lambda: None, lambda: 'USB Mic',
            lambda: [], lambda: None, lambda cb: None, lambda m: None,
            switch_mic_cb=lambda s: (switched.append(s) or s),
        )
        with patch('asr_engine.AudioCaptureManager.list_input_devices', return_value=['Mic A', 'Mic B']):
            p.load_overview_data()
            self.assertEqual(p.cmb_mic.count(), 3)
            p.cmb_mic.setCurrentIndex(2)
            self.assertEqual(self.cfg['audio']['selected_device'], 'Mic B')
            self.assertEqual(switched, ['Mic B'])
        p.deleteLater()
    def test_appdata_isolation(self):
        import tempfile, sys as _sys
        from unittest.mock import patch
        import platform_bridge as pb
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / 'bundle'
            appdata = Path(tmp) / 'appdata'
            bundle.mkdir(); appdata.mkdir()
            (bundle / 'config.yaml').write_text('ui: {theme_mode: time}\n', encoding='utf-8')
            (bundle / 'hotwords.yaml').write_text('replacements: {}\n', encoding='utf-8')
            with patch.object(_sys, 'frozen', True, create=True), \
                 patch.object(_sys, 'executable', str(bundle / 'SUNSEE.exe')), \
                 patch.object(_sys, 'argv', ['SUNSEE.exe']), \
                 patch.dict(os.environ, {'LOCALAPPDATA': str(appdata)}):
                udir = pb.get_user_data_dir()
                self.assertEqual(udir, appdata / 'SUNSEE')
                self.assertTrue((udir / 'config.yaml').exists())
                # User edits config -> future launches must NOT overwrite it!
                (udir / 'config.yaml').write_text('CUSTOM_USER_KEY: true\n', encoding='utf-8')
                udir2 = pb.get_user_data_dir()
                self.assertIn('CUSTOM_USER_KEY', (udir2 / 'config.yaml').read_text(encoding='utf-8'))
                # --offline-check stays inside bundle_dir
                with patch.object(_sys, 'argv', ['SUNSEE.exe', '--offline-check']):
                    self.assertEqual(pb.get_user_data_dir(), bundle)

