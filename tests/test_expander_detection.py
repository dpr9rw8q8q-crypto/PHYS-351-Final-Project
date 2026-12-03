"""Verify fixed 0x58 addressing and compatible I2C initialization."""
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
        bus=self.bus({0x58:0x23});bus.scan.return_value=[0x58]
        constructor=Mock(return_value=bus)
        aw=Mock()
        scl,sda=object(),object()
        with patch.dict(sys.modules,{
            'board':types.SimpleNamespace(SCL=scl,SDA=sda),
            'busio':types.SimpleNamespace(I2C=constructor),
            'adafruit_aw9523':types.SimpleNamespace(AW9523=aw),
        }):
            self.assertEqual(driver.detect_aw9523(),[0x58])
            self.assertEqual(driver.scan_i2c(),[0x58])
            device=driver.AW9523B();device.setup_pins(0x58)
            aw.assert_called_once_with(bus,address=0x58)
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

    def test_detection_checks_only_0x58_without_output_writes(self):
        bus=self.bus({0x58:0x23,0x59:0x23})
        with patch.dict(sys.modules,{'board':types.SimpleNamespace(I2C=lambda:bus)}):
            self.assertEqual(driver.detect_aw9523(),[0x58])
        self.assertEqual([call.args[0] for call in bus.writeto_then_readfrom.call_args_list],[0x58])
        bus.writeto.assert_not_called()
        bus.unlock.assert_called_once_with()

    def test_missing_or_wrong_identity_at_0x58_is_not_reported(self):
        for responses in ({},{0x58:0x11},{0x59:0x23}):
            bus=self.bus(responses)
            with patch.dict(sys.modules,{'board':types.SimpleNamespace(I2C=lambda:bus)}):
                self.assertEqual(driver.detect_aw9523(),[])

    def test_declarations_are_hardware_free_and_share_fixed_board_without_scan(self):
        from tools.demo_hardware import DemoExpander
        pins._board.cache_clear()
        hardware=DemoExpander()
        try:
            with patch.object(driver,'detect_aw9523',side_effect=AssertionError('must not scan')), patch.object(pins,'AW9523B') as board:
                first=pins.expander(1);second=pins.expander(2)
                self.assertEqual(first.address,0x58)
                board.assert_not_called()
                board.return_value.get_pin.side_effect=hardware.get_pin
                a=pins.Pin(first,output=True);b=pins.Pin(second,output=True)
                board.assert_called_once_with()
                board.return_value.setup_pins.assert_called_once_with(0x58)
                self.assertFalse(hardware.get_pin(1).value)
                a.write(True);self.assertTrue(hardware.get_pin(1).value)
                a.close();b.close();self.assertFalse(hardware.get_pin(1).value)
        finally:
            pins._board.cache_clear()

    def test_other_addresses_are_rejected_everywhere(self):
        for address in (None,0x59,0x5A,0x5B,'auto'):
            with self.subTest(address=address):
                with self.assertRaisesRegex(ValueError,'fixed address 0x58'):
                    pins.expander(1,address=address)
                with self.assertRaisesRegex(ValueError,'fixed address 0x58'):
                    driver.AW9523B().setup_pins(address)

    def test_tester_defaults_to_fixed_address(self):
        from tools import component_test as tester
        data={'component':'io','pins':{'pin':{'type':'expander','number':1}}}
        validated=tester.validate(data)
        self.assertEqual(validated['pins']['pin']['address'],0x58)
        self.assertEqual(tester.output_assignments(validated),[pins.expander(1)])
        data['pins']['pin']['address']=0x59
        with self.assertRaisesRegex(ValueError,'fixed at 0x58'):
            tester.validate(data)

    def test_cli_read_write_uses_fixed_address_without_scan(self):
        with patch.object(sys,'argv',['AW9523B','write','1','1']), patch.object(driver,'detect_aw9523',side_effect=AssertionError('must not scan')), patch.object(driver,'AW9523B') as board:
            driver.main()
            board.return_value.setup_pins.assert_called_once_with(0x58)
            board.return_value.get_pin.return_value.switch_to_output.assert_called_once_with(value=True)
        self.assertEqual(driver.parse_address('0x58'),0x58)
        import argparse
        for value in ('auto','0x59'):
            with self.assertRaises(argparse.ArgumentTypeError):driver.parse_address(value)
