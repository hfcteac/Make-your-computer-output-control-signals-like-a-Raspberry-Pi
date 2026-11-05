"""模拟 STM32 固件行为的假传输层，用于无硬件单元测试。"""

from __future__ import annotations

import threading
import time
from collections import deque

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rpigpio._transport import Transport  # noqa: E402

# BCM -> (实例名, adc 通道, pwm 名, exti 线)
PIN_TABLE = {
    0: ("PA8", None, "TIM1_CH1", 8),
    1: ("PA11", None, "TIM1_CH4", 11),
    2: ("PA0", 0, "TIM2_CH1", 0),
    3: ("PA1", 1, "TIM2_CH2", 1),
    4: ("PA3", 3, "TIM2_CH4", 3),
    5: ("PA12", None, None, 12),
    6: ("PA15", None, None, 15),
    7: ("PB15", None, None, 15),
    8: ("PB13", None, None, 13),
    9: ("PB12", None, None, 12),
    10: ("PB10", None, None, 10),
    11: ("PB14", None, None, 14),
    12: ("PB3", None, None, 3),
    13: ("PB4", None, None, 4),
    14: ("PA2", 2, "TIM2_CH3", 2),
    15: ("PA4", 4, None, 4),
    16: ("PB6", None, "TIM4_CH1", 6),
    17: ("PA6", 6, "TIM3_CH1", 6),
    18: ("PA5", 5, None, 5),
    19: ("PB5", None, None, 5),
    20: ("PB8", None, "TIM4_CH3", 8),
    21: ("PB9", None, "TIM4_CH4", 9),
    22: ("PB1", 9, "TIM3_CH4", 1),
    23: ("PB0", 8, "TIM3_CH3", 0),
    24: ("PB2", None, None, 2),
    25: ("PB11", None, None, 11),
    26: ("PB7", None, "TIM4_CH2", 7),
    27: ("PA7", 7, "TIM3_CH2", 7),
}

VALID_MODES = {"IN", "OUT", "OD", "PU", "PD", "AIN", "FREE"}


class FakeDevice(Transport):
    def __init__(self) -> None:
        self._lines = deque()
        self._lock = threading.Lock()

        self.modes = {}
        self.levels = {}
        self.pwm = {}
        self.exti = {}
        self.i2c_ready = set()
        self.spi_ready = {}
        self.spi_cs = 1
        self.adc_value = 2048
        self.log = []
        self.drop_next = False

        # 0x3C 上挂一个假的寄存器器件
        self.i2c_devices = {0x3C: {0x00: 0xAE, 0x01: 0x55}}

    # ------------------------------------------------------------- Transport
    def write(self, data: bytes) -> None:
        # 真实固件是按行解析的，一次写入可能包含多条命令（批量事务）
        text = data.decode("ascii", "replace")
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            self.log.append(line)
            if self.drop_next:
                self.drop_next = False
                continue
            self._handle(line)

    def readline(self, timeout: float):
        with self._lock:
            if self._lines:
                return self._lines.popleft()
        time.sleep(min(timeout, 0.002))
        return None

    def close(self) -> None:
        pass

    # ------------------------------------------------------------- 测试辅助
    def inject_event(self, bcm: int, level: int) -> None:
        self._emit("EVT %d %d" % (bcm, level))

    def _emit(self, text: str) -> None:
        with self._lock:
            self._lines.append((text + "\r\n").encode("ascii"))

    # ------------------------------------------------------------- 命令处理
    def _handle(self, line: str) -> None:
        parts = line.split()
        if not parts:
            return
        cmd = parts[0].upper()

        if cmd == "INFO":
            self._emit("OK+")
            self._emit("  fw       RPi-GPIO-Emu 1.0.0")
            self._emit("  sysclk   72")
            self._emit("  pins     28")
            self._emit("  evt_drop 0")
            self._emit("END")
            return

        if cmd == "HELP":
            self._emit("OK+")
            self._emit("  PIN <n> MODE ...")
            self._emit("END")
            return

        if cmd == "PINS":
            self._emit("OK+")
            for bcm in range(28):
                name = PIN_TABLE[bcm][0]
                self._emit("  %2d %-5s %s" % (bcm, name,
                                              self.modes.get(bcm, "FREE")))
            self._emit("END")
            return

        if cmd == "PIN":
            self._cmd_pin(parts)
            return

        if cmd == "ADC":
            self._cmd_adc(parts)
            return

        if cmd == "PWM":
            self._cmd_pwm(parts)
            return

        if cmd == "EXTI":
            self._cmd_exti(parts)
            return

        if cmd == "I2C":
            self._cmd_i2c(parts)
            return

        if cmd == "SPI":
            self._cmd_spi(parts)
            return

        if cmd == "RESET":
            self._emit("OK")
            return

        self._emit("ERR ARG")

    def _cmd_pin(self, parts) -> None:
        if len(parts) < 3:
            self._emit("ERR ARG")
            return
        try:
            bcm = int(parts[1], 0)
        except ValueError:
            self._emit("ERR ARG")
            return
        if bcm not in PIN_TABLE:
            self._emit("ERR PIN")
            return

        sub = parts[2].upper()

        if sub == "MODE":
            mode = parts[3].upper() if len(parts) > 3 else ""
            if mode not in VALID_MODES:
                self._emit("ERR ARG")
                return
            self.modes[bcm] = mode
            self._emit("OK")
            return

        if sub == "SET":
            try:
                value = int(parts[3], 0)
            except (IndexError, ValueError):
                self._emit("ERR ARG")
                return
            if self.modes.get(bcm) not in ("OUT", "OD"):
                self.modes[bcm] = "OUT"
            self.levels[bcm] = 1 if value else 0
            self._emit("OK")
            return

        if sub == "GET":
            if self.modes.get(bcm) in ("PWM", "BUS"):
                self._emit("ERR MODE")
                return
            self._emit("OK %d" % self.levels.get(bcm, 0))
            return

        if sub == "TOGGLE":
            self.levels[bcm] = 0 if self.levels.get(bcm) else 1
            self._emit("OK")
            return

        if sub == "CAP":
            name, adc, pwm, exti = PIN_TABLE[bcm]
            text = "OK %s" % name
            if adc is not None:
                text += " adc=ADC_IN%d" % adc
            if pwm:
                text += " pwm=%s" % pwm
            text += " exti=%d" % exti
            self._emit(text)
            return

        self._emit("ERR ARG")

    def _cmd_adc(self, parts) -> None:
        if len(parts) < 2:
            self._emit("ERR ARG")
            return
        try:
            bcm = int(parts[1], 0)
        except ValueError:
            self._emit("ERR ARG")
            return
        if bcm not in PIN_TABLE:
            self._emit("ERR PIN")
            return
        if PIN_TABLE[bcm][1] is None:
            self._emit("ERR NOSUPPORT")
            return
        self._emit("OK %d" % self.adc_value)

    def _cmd_pwm(self, parts) -> None:
        if len(parts) < 3:
            self._emit("ERR ARG")
            return
        try:
            bcm = int(parts[1], 0)
        except ValueError:
            self._emit("ERR ARG")
            return
        if bcm not in PIN_TABLE:
            self._emit("ERR PIN")
            return

        if parts[2].upper() == "STOP":
            self.pwm.pop(bcm, None)
            self.modes[bcm] = "FREE"
            self._emit("OK")
            return

        if PIN_TABLE[bcm][2] is None:
            self._emit("ERR NOSUPPORT")
            return

        try:
            freq = int(parts[2], 0)
            duty = int(parts[3], 0)
        except (IndexError, ValueError):
            self._emit("ERR ARG")
            return
        if duty > 1000:
            self._emit("ERR ARG")
            return

        self.pwm[bcm] = (freq, duty)
        self.modes[bcm] = "PWM"
        self._emit("OK")

    def _cmd_exti(self, parts) -> None:
        if len(parts) < 3:
            self._emit("ERR ARG")
            return
        try:
            bcm = int(parts[1], 0)
        except ValueError:
            self._emit("ERR ARG")
            return
        if bcm not in PIN_TABLE:
            self._emit("ERR PIN")
            return

        edge = parts[2].upper()
        if edge == "OFF":
            self.exti.pop(bcm, None)
            self.modes[bcm] = "IN"
        else:
            self.exti[bcm] = edge
            self.modes[bcm] = "EXTI"
        self._emit("OK")

    def _cmd_i2c(self, parts) -> None:
        if len(parts) < 3:
            self._emit("ERR ARG")
            return
        try:
            bus = int(parts[1], 0)
        except ValueError:
            self._emit("ERR ARG")
            return
        sub = parts[2].upper()

        if sub == "INIT":
            self.i2c_ready.add(bus)
            self._emit("OK")
            return

        if sub == "DEINIT":
            self.i2c_ready.discard(bus)
            self._emit("OK")
            return

        if sub == "SCAN":
            found = sorted(self.i2c_devices)
            text = "OK %d" % len(found)
            for addr in found:
                text += " 0x%02X" % addr
            self._emit(text)
            return

        if sub == "W":
            addr = int(parts[3], 0)
            data = [int(x, 0) for x in parts[4:]]
            device = self.i2c_devices.get(addr)
            if device is None:
                self._emit("ERR NACK")
                return
            reg = data[0]
            for offset, value in enumerate(data[1:]):
                device[(reg + offset) & 0xFF] = value
            self._emit("OK")
            return

        if sub == "R":
            addr = int(parts[3], 0)
            count = int(parts[4], 0)
            device = self.i2c_devices.get(addr)
            if device is None:
                self._emit("ERR NACK")
                return
            values = [device.get(i, 0) for i in range(count)]
            self._emit("OK " + " ".join("0x%02X" % v for v in values))
            return

        if sub == "WR":
            addr = int(parts[3], 0)
            reg = int(parts[4], 0)
            count = int(parts[5], 0)
            device = self.i2c_devices.get(addr)
            if device is None:
                self._emit("ERR NACK")
                return
            values = [device.get((reg + i) & 0xFF, 0) for i in range(count)]
            self._emit("OK " + " ".join("0x%02X" % v for v in values))
            return

        self._emit("ERR ARG")

    def _cmd_spi(self, parts) -> None:
        if len(parts) < 3:
            self._emit("ERR ARG")
            return
        try:
            bus = int(parts[1], 0)
        except ValueError:
            self._emit("ERR ARG")
            return
        sub = parts[2].upper()

        if sub == "INIT":
            self.spi_ready[bus] = {"speed": int(parts[3], 0),
                                   "mode": int(parts[4], 0)}
            self._emit("OK")
            return

        if sub == "DEINIT":
            self.spi_ready.pop(bus, None)
            self._emit("OK")
            return

        if sub == "CS":
            self.spi_cs = int(parts[3], 0)
            self._emit("OK")
            return

        if sub == "XFER":
            data = [int(x, 0) for x in parts[3:]]
            self._emit("OK " + " ".join("0x%02X" % ((b ^ 0xFF) & 0xFF)
                                        for b in data))
            return

        self._emit("ERR ARG")
