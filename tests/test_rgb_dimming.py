"""Verify real RGB mixtures, AW9523 channel masks, and LED shutdown."""
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from components import RGB, pins
from components.drivers.AW9523B import AW9523B
from tools.demo_hardware import DemoExpander


@unittest.skipUnless(hasattr(RGB.RGBLight, 'set_rgb'),
                     'Legacy RGB dimming API was reverted; digital RGB behavior is tested separately.')
class RGBDimmingTests(unittest.TestCase):
    def test_all_named_colors_mix_independent_currents_and_leave_other_pins_alone(self):
        board=DemoExpander()
        board.get_pin(0).value=True
        board.get_pin(4).value=True
        with patch('components.pins._board',return_value=board):
            light=RGB.RGBLight()
            light.setup_pins(active_high=False)
            self.assertTrue(light.dimming)
            for color,expected in light.COLORS.items():
                with self.subTest(color=color):
                    light.set_color(color)
                    self.assertEqual(tuple(board.brightness[n] for n in (1,2,3)),expected)
                    self.assertTrue(board.get_pin(0).value)
                    self.assertFalse(light.is_pressed())
            light.close()
        self.assertEqual(board.led_channels,set())
        self.assertEqual([board.brightness[n] for n in (1,2,3)],[0,0,0])
        self.assertTrue(all(board.get_pin(n).value for n in (0,1,2,3,4)))

    def test_custom_rgb_is_cached_and_off_resets_the_cache(self):
        board=DemoExpander()
        with patch('components.pins._board',return_value=board):
            light=RGB.RGBLight();light.setup_pins(active_high=False)
            with patch.object(board,'set_led_current',wraps=board.set_led_current) as write:
                light.set_rgb(170,25,90)
                self.assertEqual(tuple(board.brightness[n] for n in (1,2,3)),(170,25,90))
                self.assertEqual(write.call_count,3)
                light.set_rgb(170,25,90)
                self.assertEqual(write.call_count,3)
                light.off();light.set_rgb(170,25,90)
                self.assertEqual(write.call_count,9)
            light.close()

    def test_invalid_rgb_and_digital_only_brightness_are_rejected(self):
        light=RGB.RGBLight();light.channels=[Mock(),Mock(),Mock()]
        for levels in ((256,0,0),(-1,0,0),(1.5,0,0),(True,0,0)):
            with self.subTest(levels=levels),self.assertRaises(ValueError):
                light.set_rgb(*levels)
        with self.assertRaisesRegex(ValueError,'Brightness mixing requires'):
            light.set_rgb(255,70,0)
        light.set_color('yellow') # Still works digitally without dimming.

    def test_current_write_failure_still_cleans_every_led_channel(self):
        board=DemoExpander()
        original=board.set_led_current
        def write(number,brightness):
            if number==2 and brightness>0:
                raise OSError('LED channel failed')
            original(number,brightness)
        with patch('components.pins._board',return_value=board),patch.object(board,'set_led_current',side_effect=write):
            with self.assertRaisesRegex(OSError,'LED channel failed'):
                RGB.main(button=None,active_high=False,idle_color='orange')
        self.assertEqual(board.led_channels,set())
        self.assertEqual([board.brightness[n] for n in (1,2,3)],[0,0,0])

    def test_partial_led_configuration_failure_restores_gpio_off(self):
        board=DemoExpander()
        original=board.configure_led
        def configure(number):
            original(number)
            if number==2:
                raise OSError('Cannot configure LED')
        with patch('components.pins._board',return_value=board),patch.object(board,'configure_led',side_effect=configure):
            with self.assertRaisesRegex(OSError,'Cannot configure LED'):
                RGB.main(active_high=False)
        self.assertEqual(board.led_channels,set())
        self.assertTrue(board.get_pin(1).value)
        self.assertTrue(board.get_pin(2).value)


class AW9523LEDTests(unittest.TestCase):
    def test_modes_current_limit_and_cleanup_preserve_unrelated_bits(self):
        chip=types.SimpleNamespace(constant_current_range=0,LED_modes=1<<12,directions=1<<0,outputs=1<<0,
                                   get_pin=Mock(),set_constant_current=Mock())
        driver=AW9523B();driver.expander=chip
        driver.configure_led(2)
        self.assertEqual(chip.constant_current_range,3) # 1/4 full-scale (~9.3 mA)
        chip.set_constant_current.assert_called_once_with(2,0)
        self.assertEqual(chip.LED_modes,(1<<12)|(1<<2))
        self.assertEqual(chip.directions,(1<<0)|(1<<2))
        driver.set_led_current(2,70)
        chip.set_constant_current.assert_called_with(2,70)
        driver.disable_led(2)
        chip.set_constant_current.assert_called_with(2,0)
        self.assertEqual(chip.LED_modes,1<<12)
        self.assertEqual(chip.outputs,(1<<0)|(1<<2))
        self.assertEqual(chip.directions,(1<<0)|(1<<2))
        for value in (-1,256,1.1,True):
            with self.assertRaises(ValueError):driver.set_led_current(2,value)

    def test_cleanup_restores_gpio_even_if_dimming_write_fails(self):
        chip=types.SimpleNamespace(LED_modes=1<<2,directions=1<<2,outputs=0,
                                   get_pin=Mock(),set_constant_current=Mock(side_effect=OSError('I2C fault')))
        driver=AW9523B();driver.expander=chip
        with self.assertRaises(OSError):driver.disable_led(2)
        self.assertEqual(chip.LED_modes,0)
        self.assertEqual(chip.outputs,1<<2)

    def test_old_library_cannot_silently_enable_full_current(self):
        chip=types.SimpleNamespace(LED_modes=0,directions=0,outputs=0,get_pin=Mock(),set_constant_current=Mock())
        driver=AW9523B();driver.expander=chip
        with self.assertRaisesRegex(RuntimeError,'current-range control'):
            driver.configure_led(1)
        chip.set_constant_current.assert_not_called()
        self.assertEqual(chip.LED_modes,0)
