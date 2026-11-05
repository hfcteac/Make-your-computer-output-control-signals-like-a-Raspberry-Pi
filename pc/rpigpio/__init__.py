"""rpigpio —— 把 STM32F103C8T6 当成一块树莓派来用。

快速上手：

    import rpigpio as GPIO

    GPIO.initialize()              # 自动找 CH340 串口
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(17, GPIO.OUT)
    GPIO.output(17, GPIO.HIGH)
    print(GPIO.input(17))
    GPIO.cleanup()
    GPIO.close()

支持：数字 IO、内部上下拉、硬件 PWM、12 位 ADC、边沿中断、
硬件 I2C 主机、硬件 SPI 主机。
"""

from __future__ import annotations

from .constants import (
    BCM,
    BOARD,
    BOTH,
    BOARD_TO_BCM,
    FALLING,
    HIGH,
    IN,
    LOW,
    OUT,
    PIN_COUNT,
    PUD_DOWN,
    PUD_OFF,
    PUD_UP,
    RISING,
)
from .exceptions import (
    ArgumentError,
    BusyError,
    CommandError,
    ConflictError,
    DeviceTimeoutError,
    LinkTimeoutError,
    ModeError,
    NackError,
    NotConnectedError,
    NotSupportedError,
    PinError,
    ProtocolError,
    RPiGPIOError,
)
from .gpio import (
    PWM,
    add_event_detect,
    analog_read,
    analog_read_voltage,
    board_info,
    cleanup,
    close,
    event_detected,
    getmode,
    gpio_function,
    help_text,
    initialize,
    input,
    is_connected,
    led,
    led_toggle,
    output,
    pin_cap,
    pins,
    read,
    remove_event_detect,
    reset,
    setmode,
    setup,
    setwarnings,
    wait_for_edge,
)
from .i2c import I2C, SMBus
from .spi import SPI

__version__ = "1.0.0"

__all__ = [
    # 常量
    "BCM", "BOARD", "IN", "OUT", "PUD_OFF", "PUD_UP", "PUD_DOWN",
    "LOW", "HIGH", "RISING", "FALLING", "BOTH",
    "BOARD_TO_BCM", "PIN_COUNT",
    # 连接
    "initialize", "close", "setmode", "getmode", "setwarnings",
    # 数字 IO
    "setup", "output", "input", "read", "cleanup",
    # 模拟量
    "analog_read", "analog_read_voltage",
    # 板载 LED
    "led", "led_toggle",
    # 事件
    "add_event_detect", "remove_event_detect", "wait_for_edge",
    "event_detected", "gpio_function", "is_connected",
    # 查询
    "pin_cap", "board_info", "pins", "help_text", "reset",
    # 总线
    "PWM", "I2C", "SMBus", "SPI",
    # 异常
    "RPiGPIOError", "NotConnectedError", "LinkTimeoutError",
    "ProtocolError", "CommandError", "PinError", "ArgumentError",
    "ModeError", "BusyError", "ConflictError", "NotSupportedError",
    "NackError", "DeviceTimeoutError",
]
