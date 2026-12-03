"""Exercise the simple RGB test loop and cleanup."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from components import RGB
from tools.demo_hardware import DemoExpander


class RGBMainTests(unittest.TestCase):
    def test_switch_uses_shared_colors_then_returns_and_closes_off(self):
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
        self.assertEqual(snapshots,[tuple(bool(enabled)==RGB.RGB_ACTIVE_HIGH for enabled in RGB.RGBLight.COLORS[color]) for color in (RGB.RGB_IDLE_COLOR,RGB.RGB_PRESSED_COLOR,RGB.RGB_IDLE_COLOR)])
        self.assertTrue(all(board.get_pin(n).value == (not RGB.RGB_ACTIVE_HIGH) for n in (1,2,3)))

    def test_stop_during_test_still_turns_leds_off(self):
        board=DemoExpander()
        with patch('components.pins._board',return_value=board),patch.object(RGB,'sleep',side_effect=KeyboardInterrupt),redirect_stdout(StringIO()):
            RGB.main()
        self.assertTrue(all(board.get_pin(n).value == (not RGB.RGB_ACTIVE_HIGH) for n in (1,2,3)))


class RGBButtonUpdateTests(unittest.TestCase):
    def test_held_color_is_cached_and_release_reverts_on_first_update(self):
        light=RGB.RGBLight()
        light.channels=[Mock(),Mock(),Mock()]
        light.button=Mock()
        light.button.read.side_effect=[True,True,False,False,True]
        self.assertFalse(light.update_button())
        self.assertEqual(light._color,RGB.RGB_IDLE_COLOR)
        for pin in light.channels:pin.write.reset_mock()
        self.assertFalse(light.update_button())
        for pin in light.channels:pin.write.assert_not_called()
        self.assertTrue(light.update_button())
        self.assertEqual(light._color,RGB.RGB_PRESSED_COLOR)
        for pin in light.channels:pin.write.reset_mock()
        self.assertTrue(light.update_button())
        for pin in light.channels:pin.write.assert_not_called()
        self.assertFalse(light.update_button())
        self.assertEqual(light._color,RGB.RGB_IDLE_COLOR)

    def test_custom_colors_and_off_invalidate_cached_color(self):
        light=RGB.RGBLight();light.channels=[Mock(),Mock(),Mock()];light.button=Mock()
        light.button.read.return_value=False
        light.update_button(idle_color='red',pressed_color='yellow')
        self.assertEqual(light._color,'yellow')
        light.off()
        for pin in light.channels:pin.write.reset_mock()
        light.update_button(idle_color='red',pressed_color='yellow')
        for pin in light.channels:pin.write.assert_called_once()

    def test_color_change_turns_old_channel_off_before_enabling_new_one(self):
        events=[]
        light=RGB.RGBLight();light.active_high=False
        light.channels=[Mock(write=lambda value,n=n:events.append((n,value))) for n in range(3)]
        light.set_color('blue');events.clear()
        light.set_color('green')
        self.assertEqual(events,[(2,True),(1,False)])  # The unchanged red channel needs no I2C write.
