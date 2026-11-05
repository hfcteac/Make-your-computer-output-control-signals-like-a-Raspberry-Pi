"""RPi.GPIO 兼容垫片。

树莓派上写的代码，只要把库放到 PC 上，`import RPi.GPIO as GPIO` 就能原样跑：

    import RPi.GPIO as GPIO

    GPIO.setmode(GPIO.BCM)          # 这一句会自动连接串口
    GPIO.setup(17, GPIO.OUT)
    GPIO.output(17, GPIO.HIGH)
    print(GPIO.input(17))
    GPIO.cleanup()

兼容的部分：setmode / getmode / setup / output / input / cleanup /
PWM / add_event_detect / remove_event_detect / event_detected /
wait_for_edge / gpio_function / setwarnings 以及全部常量。

做不到一比一的地方见 pc/使用说明.md「与真树莓派的差异」。
"""

from __future__ import annotations

import rpigpio as _core
from rpigpio import (  # noqa: F401
    BCM,
    BOARD,
    BOTH,
    FALLING,
    HIGH,
    IN,
    LOW,
    OUT,
    PUD_DOWN,
    PUD_OFF,
    PUD_UP,
    RISING,
    ArgumentError,
    BusyError,
    CommandError,
    ConflictError,
    DeviceTimeoutError,
    I2C as I2CDevice,
    LinkTimeoutError,
    ModeError,
    NackError,
    NotConnectedError,
    NotSupportedError,
    PinError,
    ProtocolError,
    RPiGPIOError,
    SMBus,
    SPI as SPIDevice,
    analog_read,
    analog_read_voltage,
    board_info,
    pin_cap,
    reset,
)

__version__ = _core.__version__
VERSION = __version__

# ---------------------------------------------------------------- 常量
# gpio_function() 的返回值
SERIAL = "serial"
SPI = "spi"
I2C = "i2c"
HARD_PWM = "hard_pwm"
UNKNOWN = "unknown"

# 交替功能编号（真树莓派才有意义，这里只为常量齐全）
ALT0 = 4
ALT1 = 5
ALT2 = 6
ALT3 = 7
ALT4 = 3
ALT5 = 2

# 常见的机型探测量，让依赖它们的脚本不至于 AttributeError
RPI_REVISION = 3
RPI_INFO = {
    "P1_REVISION": 3,
    "REVISION": "a02082",
    "TYPE": "Pi 3 Model B",
    "MANUFACTURER": "Sony",
    "PROCESSOR": "BCM2837",
    "RAM": "1G",
}


# ---------------------------------------------------------------- 自动连接
def _ensure() -> None:
    """树莓派上没有"连接"这一步，这里在首次调用时自动连串口。"""
    if not _core.is_connected():
        _core.initialize()


# ---------------------------------------------------------------- 兼容接口
def setmode(mode):
    _ensure()
    return _core.setmode(mode)


def getmode():
    return _core.getmode()


def setwarnings(flag):
    return _core.setwarnings(flag)


def setup(channel, direction, pull_up_down=PUD_OFF, initial=None):
    _ensure()
    return _core.setup(channel, direction, pull_up_down, initial)


def output(channel, value):
    _ensure()
    return _core.output(channel, value)


def input(channel):
    _ensure()
    return _core.input(channel)


read = input


def cleanup(channel=None):
    return _core.cleanup(channel)


def add_event_detect(channel, edge, callback=None, bouncetime=None):
    _ensure()
    return _core.add_event_detect(channel, edge, callback, bouncetime)


def remove_event_detect(channel):
    return _core.remove_event_detect(channel)


def event_detected(channel):
    _ensure()
    return _core.event_detected(channel)


def gpio_function(channel):
    _ensure()
    return _core.gpio_function(channel)


def wait_for_edge(channel, edge, bouncetime=None, timeout=None):
    """签名与 RPi.GPIO 一致；bouncetime 由固件侧 EXTI 配置取代，这里忽略。"""
    _ensure()
    return _core.wait_for_edge(channel, edge, timeout=timeout)


class PWM(_core.PWM):
    """与 RPi.GPIO 同名同用法，但底层是硬件 PWM（引脚受限）。"""

    def __init__(self, channel, frequency):
        _ensure()
        _core.PWM.__init__(self, channel, frequency)


# ---------------------------------------------------------------- 本项目扩展
def close():
    """断开串口。RPi.GPIO 没有这个函数，用于释放 COM 口。"""
    return _core.close()


def info():
    """读固件信息（本项目扩展）。"""
    _ensure()
    return board_info()


def led(value=None):
    """板载 LED = PC13，高电平点亮（本项目扩展）。"""
    _ensure()
    return _core.led(value)


def led_toggle():
    """翻转板载 LED，返回新状态（本项目扩展）。"""
    _ensure()
    return _core.led_toggle()


def capability(pin):
    """查引脚能力（本项目扩展）。"""
    _ensure()
    return pin_cap(pin)


def soft_reset():
    """软复位 MCU（本项目扩展）。"""
    return reset()
