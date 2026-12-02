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

    def test_missing_display_tool_keeps_configured_output(self):
        with patch.object(website.subprocess,'run',side_effect=FileNotFoundError):
            self.assertEqual(website.touchscreen_output({}),website.OUTPUT)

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

    def test_component_test_uses_headerless_app_mode_and_its_own_profile(self):
        for platform,env in [('darwin',{}),('linux',{'XDG_SESSION_TYPE':'x11'})]:
            with self.subTest(platform=platform),tempfile.TemporaryDirectory() as tmp:
                stop=threading.Event();stop.set()
                process=Mock();process.poll.return_value=None
                with patch.object(website.sys,'platform',platform), \
                     patch.object(website.Path,'home',return_value=Path(tmp)), \
                     patch.object(website,'find_browser',return_value='/fake/chromium'), \
                     patch.object(website,'desktop_environment',return_value=env), \
                     patch.object(website,'RESULTS',Mock()), \
                     patch.object(website,'ThreadingHTTPServer'), \
                     patch.object(website.subprocess,'Popen',return_value=process) as popen:
                    website.website_start(page='/tools/component-test.html',stop_event=stop,
                                          app_mode=True,app_id='tea-component-test')
                command=popen.call_args.args[0]
                self.assertIn('--app=http://localhost:8000/tools/component-test.html',command)
                self.assertIn('--user-data-dir='+str(Path(tmp)/'.config/tea-component-test'),command)
                if platform=='linux':self.assertIn('--kiosk',command)
                else:self.assertIn('--start-maximized',command)
