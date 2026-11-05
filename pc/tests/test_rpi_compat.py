"""验证 `import RPi.GPIO as GPIO` 这层垫片的行为。"""

from __future__ import annotations

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import RPi.GPIO as GPIO  # noqa: E402
import rpigpio  # noqa: E402

from tests.fake_device import FakeDevice  # noqa: E402


class TestRPiShim(unittest.TestCase):
    def setUp(self):
        rpigpio.close()
        self.dev = FakeDevice()
        rpigpio.initialize(transport=self.dev, timeout=0.5, ping=False)

    def tearDown(self):
        rpigpio.close()

    def test_constants(self):
        self.assertEqual(GPIO.BCM, "bcm")
        self.assertEqual(GPIO.BOARD, "board")
        self.assertEqual(GPIO.OUT, 0)
        self.assertEqual(GPIO.IN, 1)
        self.assertEqual(GPIO.HIGH, 1)
        self.assertEqual(GPIO.LOW, 0)
        self.assertEqual(GPIO.PUD_UP, "pud_up")
        self.assertEqual(GPIO.PUD_DOWN, "pud_down")
        self.assertEqual(GPIO.RISING, "rising")
        self.assertEqual(GPIO.FALLING, "falling")
        self.assertEqual(GPIO.BOTH, "both")
        self.assertEqual(GPIO.I2C, "i2c")
        self.assertEqual(GPIO.SPI, "spi")
        self.assertEqual(GPIO.HARD_PWM, "hard_pwm")
        self.assertEqual(GPIO.SERIAL, "serial")
        self.assertEqual(GPIO.UNKNOWN, "unknown")
        self.assertTrue(GPIO.RPI_INFO.get("TYPE"))

    def test_basic_flow(self):
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(17, GPIO.OUT)
        GPIO.output(17, GPIO.HIGH)
        self.assertEqual(self.dev.levels[17], 1)
        self.assertEqual(GPIO.input(17), 1)
        GPIO.cleanup()

    def test_pwm(self):
        GPIO.setmode(GPIO.BCM)
        pwm = GPIO.PWM(17, 2000)
        pwm.start(25)
        self.assertEqual(self.dev.pwm[17], (2000, 250))

        pwm.ChangeDutyCycle(99.9)
        self.assertEqual(self.dev.pwm[17], (2000, 999))
        pwm.stop()
        self.assertNotIn(17, self.dev.pwm)

    def test_event_detected_polling(self):
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(2, GPIO.IN)
        GPIO.add_event_detect(2, GPIO.BOTH)

        self.assertFalse(GPIO.event_detected(2))
        self.dev.inject_event(2, 1)
        time.sleep(0.2)
        self.assertTrue(GPIO.event_detected(2))
        self.assertFalse(GPIO.event_detected(2))

    def test_gpio_function(self):
        GPIO.setmode(GPIO.BCM)

        GPIO.setup(17, GPIO.OUT)
        self.assertEqual(GPIO.gpio_function(17), GPIO.OUT)

        GPIO.setup(3, GPIO.IN)
        self.assertEqual(GPIO.gpio_function(3), GPIO.IN)

        pwm = GPIO.PWM(2, 1000)
        pwm.start(10)
        self.assertEqual(GPIO.gpio_function(2), GPIO.HARD_PWM)
        pwm.stop()

    def test_wait_for_edge_positional_compat(self):
        GPIO.setmode(GPIO.BCM)
        # RPi.GPIO 的第三个位置参数是 bouncetime，不是 timeout
        result = GPIO.wait_for_edge(3, GPIO.RISING, 100, timeout=0.1)
        self.assertIsNone(result)

    def test_board_mode(self):
        GPIO.setmode(GPIO.BOARD)
        GPIO.setup(11, GPIO.OUT)      # 物理 11 号 = BCM17
        GPIO.output(11, 1)
        self.assertEqual(self.dev.levels[17], 1)
        GPIO.setmode(GPIO.BCM)

    def test_extensions_available(self):
        self.assertTrue(hasattr(GPIO, "info"))
        self.assertTrue(hasattr(GPIO, "capability"))
        self.assertTrue(hasattr(GPIO, "close"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
