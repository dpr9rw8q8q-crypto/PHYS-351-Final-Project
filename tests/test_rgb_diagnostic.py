"""Exercise the simple RGB test loop and cleanup."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from components import RGB
from tools.demo_hardware import DemoExpander


class RGBMainTests(unittest.TestCase):
    def test_switch_changes_blue_to_green_then_back_and_closes_off(self):
        board=DemoExpander();board.get_pin(4).value=True
        snapshots=[]
        def sleep(seconds):
            snapshots.append(tuple(int(board.get_pin(n).value) for n in (1,2,3)))
            if len(snapshots)==1:
                board.get_pin(4).value=False
            if len(snapshots)==2:
                board.get_pin(4).value=True
            if len(snapshots)==3:
                raise KeyboardInterrupt
        output=StringIO()
        with patch('components.pins._board',return_value=board),patch.object(RGB,'sleep',side_effect=sleep),redirect_stdout(output):
            RGB.main()
        self.assertEqual(snapshots,[(1,1,0),(1,0,1),(1,1,0)])
        self.assertTrue(all(board.get_pin(n).value for n in (1,2,3)))

    def test_stop_during_test_still_turns_leds_off(self):
        board=DemoExpander()
        with patch('components.pins._board',return_value=board),patch.object(RGB,'sleep',side_effect=KeyboardInterrupt),redirect_stdout(StringIO()):
            RGB.main()
        self.assertTrue(all(board.get_pin(n).value for n in (1,2,3)))
