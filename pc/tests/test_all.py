"""无硬件自测：用 FakeDevice 顶替串口，覆盖全部对外接口。

运行：
    cd pc
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rpigpio as GPIO  # noqa: E402
from rpigpio.exceptions import (  # noqa: E402
    ArgumentError,
    LinkTimeoutError,
    NackError,
    NotSupportedError,
    PinError,
)

from tests.fake_device import FakeDevice  # noqa: E402


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.dev = FakeDevice()
        GPIO.initialize(transport=self.dev, timeout=0.5, ping=False)
        GPIO.setmode(GPIO.BCM)

    def tearDown(self):
        GPIO.close()


class TestConnection(BaseCase):
    def test_info(self):
        info = GPIO.board_info()
        self.assertEqual(info["fw"], "RPi-GPIO-Emu 1.0.0")
        self.assertEqual(info["pins"], "28")

    def test_pins(self):
        GPIO.setup(17, GPIO.OUT)
        table = GPIO.pins()
        self.assertEqual(len(table), 28)
        self.assertEqual(table[17]["mode"], "OUT")
        self.assertEqual(table[17]["name"], "PA6")

    def test_help(self):
        lines = GPIO.help_text()
        self.assertTrue(isinstance(lines, list))
        self.assertFalse(any(line == "END" for line in lines))

    def test_pin_cap(self):
        cap = GPIO.pin_cap(2)
        self.assertEqual(cap["name"], "PA0")
        self.assertEqual(cap["adc"], 0)
        self.assertEqual(cap["pwm"], "TIM2_CH1")
        self.assertEqual(cap["exti"], 0)

    def test_pin_cap_no_adc(self):
        cap = GPIO.pin_cap(19)
        self.assertIsNone(cap["adc"])
        self.assertIsNone(cap["pwm"])


class TestDigital(BaseCase):
    def test_setup_output_input(self):
        GPIO.setup(17, GPIO.OUT)
        GPIO.output(17, GPIO.HIGH)
        self.assertEqual(self.dev.modes[17], "OUT")
        self.assertEqual(self.dev.levels[17], 1)

        GPIO.output(17, GPIO.LOW)
        self.assertEqual(self.dev.levels[17], 0)

        self.dev.levels[17] = 1
        self.assertEqual(GPIO.input(17), 1)

    def test_setup_initial(self):
        GPIO.setup(22, GPIO.OUT, initial=GPIO.HIGH)
        self.assertEqual(self.dev.modes[22], "OUT")
        self.assertEqual(self.dev.levels[22], 1)

    def test_pull_up(self):
        GPIO.setup(3, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        self.assertEqual(self.dev.modes[3], "PU")

    def test_pull_down(self):
        GPIO.setup(3, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)
        self.assertEqual(self.dev.modes[3], "PD")

    def test_batch_output(self):
        GPIO.setup([17, 27], GPIO.OUT)
        GPIO.output([17, 27], [1, 0])
        self.assertEqual(self.dev.levels[17], 1)
        self.assertEqual(self.dev.levels[27], 0)

    def test_cleanup_releases(self):
        GPIO.setup(17, GPIO.OUT)
        GPIO.cleanup(17)
        self.assertEqual(self.dev.modes[17], "FREE")

    def test_bad_pin(self):
        with self.assertRaises(ValueError):
            GPIO.setup(28, GPIO.OUT)

    def test_requires_setmode(self):
        from rpigpio import gpio as gpio_mod

        saved = gpio_mod._mode
        gpio_mod._mode = None
        try:
            with self.assertRaises(RuntimeError):
                GPIO.setup(17, GPIO.OUT)
        finally:
            gpio_mod._mode = saved


class TestAnalog(BaseCase):
    def test_analog_read(self):
        self.dev.adc_value = 1234
        self.assertEqual(GPIO.analog_read(2), 1234)

    def test_analog_voltage(self):
        self.dev.adc_value = 4095
        self.assertAlmostEqual(GPIO.analog_read_voltage(2), 3.3, places=3)

    def test_analog_unsupported(self):
        with self.assertRaises(NotSupportedError):
            GPIO.analog_read(19)


class TestPWM(BaseCase):
    def test_permille(self):
        # BCM17 = PA6 = TIM3_CH1，是真正的硬件 PWM 脚
        pwm = GPIO.PWM(17, 1000)
        pwm.start(50)
        self.assertEqual(self.dev.pwm[17], (1000, 500))

        pwm.ChangeDutyCycle(12.34)
        self.assertEqual(self.dev.pwm[17], (1000, 123))

        pwm.ChangeDutyCycle(100)
        self.assertEqual(self.dev.pwm[17], (1000, 1000))

        pwm.stop()
        self.assertNotIn(17, self.dev.pwm)

    def test_context_manager(self):
        with GPIO.PWM(0, 2000) as pwm:
            pwm.start(25)
            self.assertEqual(self.dev.pwm[0], (2000, 250))
        self.assertNotIn(0, self.dev.pwm)

    def test_unsupported(self):
        pwm = GPIO.PWM(19, 1000)
        with self.assertRaises(NotSupportedError):
            pwm.start(50)


class TestEvents(BaseCase):
    def test_callback(self):
        hits = []
        GPIO.setup(2, GPIO.IN)
        GPIO.add_event_detect(2, GPIO.BOTH,
                              callback=lambda pin: hits.append(pin))
        self.assertEqual(self.dev.exti.get(2), "BOTH")

        self.dev.inject_event(2, 1)
        time.sleep(0.2)
        self.assertEqual(hits, [2])

    def test_bouncetime_filter(self):
        hits = []
        GPIO.setup(2, GPIO.IN)
        GPIO.add_event_detect(2, GPIO.RISING,
                              callback=lambda pin: hits.append(pin),
                              bouncetime=200)
        self.dev.inject_event(2, 1)
        self.dev.inject_event(2, 1)
        time.sleep(0.25)
        self.assertEqual(len(hits), 1)

    def test_remove(self):
        GPIO.setup(2, GPIO.IN)
        GPIO.add_event_detect(2, GPIO.RISING)
        GPIO.remove_event_detect(2)
        self.assertNotIn(2, self.dev.exti)

    def test_wait_for_edge(self):
        def fire():
            time.sleep(0.05)
            self.dev.inject_event(3, 0)

        threading.Thread(target=fire, daemon=True).start()
        result = GPIO.wait_for_edge(3, GPIO.FALLING, timeout=1.0)
        self.assertEqual(result, 3)
        self.assertNotIn(3, self.dev.exti)

    def test_wait_for_edge_timeout(self):
        self.assertIsNone(GPIO.wait_for_edge(3, GPIO.RISING, timeout=0.15))


class TestI2C(BaseCase):
    def test_scan(self):
        i2c = GPIO.I2C(bus=1)
        self.assertEqual(i2c.scan(), [0x3C])
        i2c.close()

    def test_read_byte_data(self):
        i2c = GPIO.I2C(bus=1)
        self.assertEqual(i2c.read_byte_data(0x3C, 0x00), 0xAE)
        self.assertEqual(i2c.read_byte_data(0x3C, 0x01), 0x55)
        i2c.close()

    def test_write_then_read(self):
        i2c = GPIO.I2C(bus=1)
        i2c.write_byte_data(0x3C, 0x02, 0x77)
        self.assertEqual(i2c.read_byte_data(0x3C, 0x02), 0x77)
        i2c.close()

    def test_block(self):
        i2c = GPIO.I2C(bus=1)
        i2c.write_i2c_block_data(0x3C, 0x10, [1, 2, 3])
        self.assertEqual(i2c.read_i2c_block_data(0x3C, 0x10, 3), [1, 2, 3])
        i2c.close()

    def test_nack(self):
        i2c = GPIO.I2C(bus=1)
        with self.assertRaises(NackError):
            i2c.read_byte_data(0x50, 0x00)
        i2c.close()

    def test_bad_bus(self):
        with self.assertRaises(ValueError):
            GPIO.I2C(bus=3)


class TestSPI(BaseCase):
    def test_xfer2(self):
        spi = GPIO.SPI(bus=1, speed=1000000, mode=0)
        out = spi.xfer2([0x9F, 0x00])
        self.assertEqual(out, [0x60, 0xFF])
        self.assertEqual(self.dev.spi_ready[1],
                         {"speed": 1000000, "mode": 0})
        spi.close()

    def test_cs_sequence(self):
        spi = GPIO.SPI(bus=1)
        spi.xfer2([0x01])
        self.assertEqual(self.dev.log[-3], "SPI 1 CS 0")
        self.assertTrue(self.dev.log[-2].startswith("SPI 1 XFER"))
        self.assertEqual(self.dev.log[-1], "SPI 1 CS 1")
        spi.close()

    def test_chunking(self):
        spi = GPIO.SPI(bus=1)
        out = spi.xfer2([0] * 40)
        self.assertEqual(len(out), 40)
        self.assertEqual(out, [0xFF] * 40)
        self.assertEqual(self.dev.spi_cs, 1)
        spi.close()

    def test_write_then_read(self):
        spi = GPIO.SPI(bus=1)
        rx = spi.write_then_read([0x03, 0x00, 0x00], 4)
        self.assertEqual(rx, [0xFF] * 4)
        spi.close()

    def test_bad_mode(self):
        with self.assertRaises(ValueError):
            GPIO.SPI(bus=1, mode=5)


class TestBoardMode(BaseCase):
    def test_board_mapping(self):
        GPIO.setmode(GPIO.BOARD)
        GPIO.setup(11, GPIO.OUT)
        GPIO.output(11, 1)
        self.assertEqual(self.dev.modes[17], "OUT")
        self.assertEqual(self.dev.levels[17], 1)
        GPIO.setmode(GPIO.BCM)

    def test_power_pin_rejected(self):
        GPIO.setmode(GPIO.BOARD)
        with self.assertRaises(ValueError):
            GPIO.setup(1, GPIO.OUT)
        GPIO.setmode(GPIO.BCM)

    def test_non_gpio_pin_rejected(self):
        GPIO.setmode(GPIO.BOARD)
        with self.assertRaises(ValueError):
            GPIO.setup(2, GPIO.OUT)   # 5V
        GPIO.setmode(GPIO.BCM)


class TestProtocol(BaseCase):
    def test_error_mapping(self):
        i2c = GPIO.I2C(bus=1)
        with self.assertRaises(NackError):
            i2c.read_byte_data(0x50, 0x01)
        i2c.close()

    def test_link_timeout(self):
        GPIO.setup(17, GPIO.OUT)
        self.dev.drop_next = True
        with self.assertRaises(LinkTimeoutError):
            GPIO.output(17, 1)

    def test_pin_error_from_firmware(self):
        from rpigpio.gpio import _cmd as raw_cmd

        with self.assertRaises(PinError):
            raw_cmd("PIN 99 MODE OUT")

    def test_argument_error(self):
        from rpigpio.gpio import _cmd as raw_cmd

        with self.assertRaises(ArgumentError):
            raw_cmd("PWM 0 1000 5000")


class TestLifecycle(unittest.TestCase):
    def test_close_and_reopen(self):
        GPIO.close()
        try:
            dev = FakeDevice()
            GPIO.initialize(transport=dev, timeout=0.5, ping=False)
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(17, GPIO.OUT)
            GPIO.close()

            dev2 = FakeDevice()
            GPIO.initialize(transport=dev2, timeout=0.5, ping=False)
            GPIO.setmode(GPIO.BCM)
            self.assertIsNone(dev2.modes.get(17))
        finally:
            GPIO.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
