"""Check Pi display targeting without touching a real desktop configuration."""
import json
from pathlib import Path
import sys
import tempfile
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
