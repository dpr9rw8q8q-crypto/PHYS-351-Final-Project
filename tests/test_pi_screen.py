"""Check Pi display targeting without touching a real desktop configuration."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import website


class PiScreenTests(unittest.TestCase):
    def test_prefers_enabled_configured_touchscreen_over_hdmi(self):
        outputs = [{'name':'HDMI-A-1','enabled':True}, {'name':website.OUTPUT,'enabled':True}]
        with patch.object(website.subprocess,'run',return_value=Mock(stdout=json.dumps(outputs))):
            self.assertEqual(website.touchscreen_output({}),website.OUTPUT)

    def test_uses_actual_panel_name_when_spi_name_is_different(self):
        outputs = [{'name':website.OUTPUT,'enabled':False}, {'name':'DSI-1','enabled':True}, {'name':'HDMI-A-1','enabled':True}]
        with patch.object(website.subprocess,'run',return_value=Mock(stdout=json.dumps(outputs))):
            self.assertEqual(website.touchscreen_output({}),'DSI-1')

    def test_missing_display_tool_refuses_monitor_fallback(self):
        with patch.object(website.subprocess,'run',side_effect=FileNotFoundError):
            with self.assertRaisesRegex(RuntimeError,'Cannot verify'):website.touchscreen_output({})

    def test_window_rule_moves_centers_then_fullscreens_without_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp)/'labwc/rc.xml'
            config.parent.mkdir()
            original = '<labwc_config><windowRules><windowRule identifier="other-app"/></windowRules></labwc_config>'
            config.write_text(original)
            with patch.dict(website.os.environ,{'XDG_CONFIG_HOME':tmp}), patch.object(website.subprocess,'run'):
                website.configure_touchscreen_window('DSI-1')
                website.configure_touchscreen_window('DSI-1')
            rules = ET.parse(config).getroot().find('windowRules')
            self.assertEqual(len(rules),2)
            rule = rules.find(f"windowRule[@identifier='{website.APP_ID}']")
            self.assertEqual([node.get('name') for node in rule],['UnsetFullscreen','MoveToOutput','AutoPlace','SetFullscreen'])
            self.assertEqual(rule[1].get('output'),'DSI-1')
            self.assertEqual(rule[2].get('policy'),'center')
            self.assertEqual(config.with_name('rc.xml.before-tea-maker').read_text(),original)

    def test_default_launcher_is_headerless_for_every_shortcut_page(self):
        cases = [(platform,env,page,app_id)
                 for platform,env in [('darwin',{}),('linux',{'XDG_SESSION_TYPE':'x11'})]
                 for page,app_id in [('/JScratch/canvas.html',website.APP_ID),
                                     ('/tools/app-menu.html','tea-app-menu'),
                                     ('/tools/component-test.html','tea-component-test'),
                                     ('/tools/log-viewer.html','tea-log-viewer')]]
        for platform,env,page,app_id in cases:
            with self.subTest(platform=platform),tempfile.TemporaryDirectory() as tmp:
                stop=threading.Event();stop.set()
                process=Mock();process.poll.return_value=None
                with patch.object(website.sys,'platform',platform), \
                     patch.object(website.Path,'home',return_value=Path(tmp)), \
                     patch.object(website,'find_browser',return_value='/fake/chromium'), \
                     patch.object(website,'desktop_environment',return_value=env), \
                     patch.object(website,'x11_touchscreen_geometry',return_value=('SPI-1',(1920,0,480,320))), \
                     patch.object(website,'x11_app_windows',return_value=[]), \
                     patch.object(website,'place_x11_window'), \
                     patch.object(website,'RESULTS',Mock()), \
                     patch.object(website,'ThreadingHTTPServer'), \
                     patch.object(website.subprocess,'Popen',return_value=process) as popen:
                    website.website_start(page=page,stop_event=stop,app_id=app_id)
                command=popen.call_args.args[0]
                self.assertIn('--app=http://localhost:8000'+page,command)
                self.assertIn('--new-window',command)
                self.assertNotIn('http://localhost:8000'+page,command)
                self.assertIn('--user-data-dir='+str(Path(tmp)/'.config'/app_id),command)
                if platform=='linux':
                    self.assertIn('--kiosk',command)
                    self.assertEqual('--disable-frame-rate-limit' in command,page=='/JScratch/canvas.html')
                else:self.assertIn('--start-maximized',command)

    def test_hdmi_only_session_is_rejected(self):
        with patch.object(website.subprocess,'run',return_value=Mock(stdout='[{"name":"HDMI-A-1","enabled":true}]')):
            with self.assertRaisesRegex(RuntimeError,'Refusing to use the monitor'):website.touchscreen_output({})

    def test_x11_geometry_targets_panel_not_primary_monitor(self):
        text='HDMI-1 connected primary 1920x1080+0+0\nSPI-1 connected 480x320+1920+0'
        with patch.object(website.subprocess,'run',return_value=Mock(stdout=text)):
            self.assertEqual(website.x11_touchscreen_geometry({}),('SPI-1',(1920,0,480,320)))

    def test_x11_placement_uses_only_new_matching_window(self):
        with patch.object(website,'x11_app_windows',return_value=['0x1','0x2']), \
             patch.object(website.subprocess,'run') as run:
            website.place_x11_window('tea-component-test',(1920,0,480,320),{},['0x1'])
        self.assertTrue(all(call.args[0][3]=='0x2' for call in run.call_args_list))
        self.assertIn(['wmctrl','-i','-r','0x2','-e','0,1920,0,480,320'],[call.args[0] for call in run.call_args_list])
