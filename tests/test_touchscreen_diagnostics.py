"""Validate the diagnostics' interpretation without touching real input devices."""
from collections import Counter
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tests import touchscreen_test as diagnostic


class TouchscreenDiagnosticTests(unittest.TestCase):
    def test_interrupt_parser_distinguishes_missing_zero_and_multicpu_counts(self):
        self.assertIsNone(diagnostic.interrupt_count('184: 1 0 pinctrl-rp1 17 Edge keyboard'))
        self.assertEqual(diagnostic.interrupt_count('184: 0 0 0 0 pinctrl-rp1 17 Edge ads7846'), 0)
        self.assertEqual(diagnostic.interrupt_count('184: 14849 3 0 2 pinctrl-rp1 17 Edge ads7846'), 14854)

    def test_dynamic_event_number_from_sysfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for event, name in (('event12','ADS7846 Touchscreen'), ('event7','Keyboard')):
                target = root/event/'device'
                target.mkdir(parents=True)
                (target/'name').write_text(name)
            self.assertEqual(diagnostic.find_touchscreens(root),
                             [(Path('/dev/input/event12'),'ADS7846 Touchscreen')])

    def test_raw_readings_and_irq_only_results_are_distinct(self):
        self.assertIn('reached Linux', diagnostic.conclusion(10,Counter(absolute=2)))
        self.assertIn('reached Linux', diagnostic.conclusion(None,Counter(touch=2)))
        self.assertIn('interrupts arrived but no raw', diagnostic.conclusion(10,Counter()))
        self.assertIn('No raw touch', diagnostic.conclusion(0,Counter()))
        self.assertIn('not proof', diagnostic.conclusion(None,Counter()))

    def test_monitor_decodes_raw_events_and_compares_irq_counts(self):
        read_fd, write_fd = os.pipe()
        os.write(write_fd, diagnostic.EVENT.pack(0,0,diagnostic.EV_ABS,0,123) +
                 diagnostic.EVENT.pack(0,0,diagnostic.EV_KEY,diagnostic.BTN_TOUCH,1))
        output = io.StringIO()
        try:
            with patch.object(diagnostic.os,'open',return_value=read_fd), \
                 patch.object(diagnostic.time,'monotonic',side_effect=[0,0,0,2]), \
                 patch.object(diagnostic,'irq_snapshot',side_effect=[100,102]), redirect_stdout(output):
                diagnostic.monitor('/dev/input/event12',1)
        finally:
            os.close(write_fd)
        self.assertIn('ABS code=0 value=123',output.getvalue())
        self.assertIn('TOUCH DOWN',output.getvalue())
        self.assertIn('increase: 2',output.getvalue())
        self.assertIn('absolute=1, touch=1',output.getvalue())
