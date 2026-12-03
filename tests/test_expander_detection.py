"""Discover AW9523 identity without resets; resolve expander(n) lazily."""
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from components import pins
from components.drivers import AW9523B as driver


class DetectionTests(unittest.TestCase):
    def bus(self, responses):
        bus=Mock()
        bus.try_lock.return_value=True
        def read(address, register, result):
            self.assertEqual(register, bytes([0x10]))
            if address not in responses:
                raise OSError('No response')
            result[0]=responses[address]
        bus.writeto_then_readfrom.side_effect=read
        return bus

    def test_board_without_i2c_uses_busio_for_detection_scan_and_control(self):
        bus=self.bus({0x59:0x23});bus.scan.return_value=[0x59]
        constructor=Mock(return_value=bus)
        aw=Mock()
        scl,sda=object(),object()
        with patch.dict(sys.modules,{
            'board':types.SimpleNamespace(SCL=scl,SDA=sda),
            'busio':types.SimpleNamespace(I2C=constructor),
            'adafruit_aw9523':types.SimpleNamespace(AW9523=aw),
        }):
            self.assertEqual(driver.detect_aw9523(),[0x59])
            self.assertEqual(driver.scan_i2c(),[0x59])
            device=driver.AW9523B();device.setup_pins(0x59)
            aw.assert_called_once_with(bus,address=0x59)
            self.assertEqual(constructor.call_count,3)
            constructor.assert_called_with(scl,sda)

    def test_wrong_board_module_reports_import_location(self):
        with patch.dict(sys.modules,{'board':types.SimpleNamespace(__file__='/tmp/board.py')}):
            with self.assertRaisesRegex(RuntimeError,r'/tmp/board.py.*no I2C or SCL/SDA'):
                driver.detect_aw9523()

    def test_hardware_bus_error_is_preserved(self):
        factory=Mock(side_effect=OSError('I2C disabled'))
        with patch.dict(sys.modules,{'board':types.SimpleNamespace(I2C=factory)}):
            with self.assertRaisesRegex(OSError,'I2C disabled'):
                driver.open_i2c()

    def test_identifies_all_four_addresses_and_ignores_other_devices(self):
        for address in driver.ADDRESSES:
            with self.subTest(address=address):
                bus=self.bus({address:0x23,0x40:0x23})
                with patch.dict(sys.modules,{'board':types.SimpleNamespace(I2C=lambda:bus)}):
                    self.assertEqual(driver.detect_aw9523(),[address])
                self.assertEqual([call.args[0] for call in bus.writeto_then_readfrom.call_args_list],list(driver.ADDRESSES))
                bus.unlock.assert_called_once_with()
                bus.writeto.assert_not_called() # no reset/output/direction writes
        bus=self.bus({0x58:0x11,0x59:0x23})
        with patch.dict(sys.modules,{'board':types.SimpleNamespace(I2C=lambda:bus)}):
            self.assertEqual(driver.detect_aw9523(),[0x59])

    def test_no_board_multiple_boards_and_busy_bus_have_clear_errors(self):
        for found, message in (([], 'No AW9523'),([0x58,0x5B],'Multiple AW9523')):
            with patch.object(driver,'detect_aw9523',return_value=found):
                with self.assertRaisesRegex(RuntimeError,message):driver.auto_address()
        bus=self.bus({});bus.try_lock.return_value=False
        with patch.dict(sys.modules,{'board':types.SimpleNamespace(I2C=lambda:bus)}):
            with self.assertRaisesRegex(RuntimeError,'busy'):driver.detect_aw9523()
        bus.unlock.assert_not_called()

    def test_unlocks_bus_on_unexpected_failure(self):
        bus=self.bus({});bus.writeto_then_readfrom.side_effect=RuntimeError('I2C fault')
        with patch.dict(sys.modules,{'board':types.SimpleNamespace(I2C=lambda:bus)}):
            with self.assertRaisesRegex(RuntimeError,'I2C fault'):driver.detect_aw9523()
        bus.unlock.assert_called_once_with()

    def test_declarations_do_not_touch_hardware_and_detect_once_on_first_use(self):
        pins._board.cache_clear()
        try:
            with patch.object(pins,'auto_address',return_value=0x5A) as detect, patch.object(pins,'AW9523B') as board:
                first=pins.expander(1);second=pins.expander(2)
                explicit=pins.expander(3,address=0x5A)
                detect.assert_not_called();board.assert_not_called()
                a=pins.Pin(first,output=True)
                b=pins.Pin(second,output=True)
                c=pins.Pin(explicit,output=True)
                detect.assert_called_once_with()
                board.assert_called_once_with()
                board.return_value.setup_pins.assert_called_once_with(0x5A)
                self.assertEqual([call.args for call in board.return_value.get_pin.call_args_list],[(1,),(2,),(3,)])
                a.write(True);a.close();b.close();c.close()
        finally:
            pins._board.cache_clear()

    def test_shared_pin_controls_detected_board_at_every_possible_address(self):
        from tools.demo_hardware import DemoExpander
        for address in driver.ADDRESSES:
            with self.subTest(address=address):
                pins._board.cache_clear()
                bus=self.bus({address:0x23})
                hardware=DemoExpander()
                constructor=Mock(return_value=hardware)
                try:
                    with patch.dict(sys.modules,{
                        'board':types.SimpleNamespace(I2C=lambda:bus),
                        'adafruit_aw9523':types.SimpleNamespace(AW9523=constructor),
                    }):
                        output=pins.Pin(pins.expander(1),output=True)
                        constructor.assert_called_once_with(bus,address=address)
                        self.assertFalse(hardware.get_pin(1).value)
                        output.write(True)
                        self.assertTrue(hardware.get_pin(1).value)
                        output.close()
                        self.assertFalse(hardware.get_pin(1).value)
                        # A later explicit assignment reuses the same board,
                        # without resetting other channels or rescanning I2C.
                        pins.Pin(pins.expander(2,address=address),output=True).close()
                        self.assertEqual(constructor.call_count,1)
                        self.assertEqual(bus.writeto_then_readfrom.call_count,4)
                finally:
                    pins._board.cache_clear()

    def test_explicit_addresses_bypass_detection_and_missing_board_can_be_retried(self):
        pins._board.cache_clear()
        try:
            with patch.object(pins,'auto_address',side_effect=[RuntimeError('No AW9523'),0x59]) as detect, patch.object(pins,'AW9523B') as board:
                with self.assertRaisesRegex(RuntimeError,'No AW9523'):
                    pins.Pin(pins.expander(0),output=True)
                board.assert_not_called()
                pins.Pin(pins.expander(0),output=True).close()
                pins.Pin(pins.expander(0,address=0x58),output=True).close()
                self.assertEqual(detect.call_count,2)
                self.assertEqual([call.args for call in board.return_value.setup_pins.call_args_list],[(0x59,),(0x58,)])
        finally:
            pins._board.cache_clear()

    def test_auto_and_explicit_aliases_cannot_bypass_conflict_check(self):
        with self.assertRaisesRegex(ValueError,'Pin conflict'):
            pins.check_pin_assignments(a=pins.expander(1),b=pins.expander(1,address=0x59))
        pins.check_pin_assignments(a=pins.expander(1,address=0x58),b=pins.expander(1,address=0x59))

    def test_tester_preserves_auto_until_shared_pin_initialization(self):
        from tools import component_test as tester
        data={'component':'io','pins':{'pin':{'type':'expander','number':1}}}
        validated=tester.validate(data)
        self.assertIsNone(validated['pins']['pin']['address'])
        assignment=tester.output_assignments(validated)[0]
        self.assertEqual(assignment,pins.expander(1))
        with patch('components.pins.Pin') as pin:
            manager=tester.TestManager();manager.prepare(data)
            pin.assert_called_once_with(pins.expander(1),output=True,initial=False)
            manager.release()

    def test_cli_defaults_to_auto_and_explicit_address_is_supported(self):
        with patch.object(sys,'argv',['AW9523B','write','1','1']), patch.object(driver,'auto_address',return_value=0x5B) as detect, patch.object(driver,'AW9523B') as board:
            driver.main()
            detect.assert_called_once_with()
            board.return_value.setup_pins.assert_called_once_with(0x5B)
            board.return_value.get_pin.return_value.switch_to_output.assert_called_once_with(value=True)
        self.assertEqual(driver.parse_address('0x59'),0x59)
        self.assertEqual(driver.parse_address('auto'),'auto')
