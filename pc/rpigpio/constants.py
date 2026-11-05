"""与 RPi.GPIO 对齐的常量。"""

from __future__ import annotations

# 编号方式
BCM = "bcm"
BOARD = "board"

# 引脚方向（与 RPi.GPIO 一致：OUT=0, IN=1）
OUT = 0
IN = 1

# 内部上下拉
PUD_OFF = "pud_off"
PUD_DOWN = "pud_down"
PUD_UP = "pud_up"

# 电平
LOW = 0
HIGH = 1

# 边沿
RISING = "rising"
FALLING = "falling"
BOTH = "both"

# 树莓派 40P 物理针脚 -> BCM 编号（只列出 GPIO，电源针脚不在此表）
BOARD_TO_BCM = {
    3: 2, 5: 3, 7: 4, 8: 14, 10: 15, 11: 17, 12: 18, 13: 27,
    15: 22, 16: 23, 18: 24, 19: 10, 21: 9, 22: 25, 23: 11,
    24: 8, 26: 7, 27: 0, 28: 1, 29: 5, 31: 6, 32: 12, 33: 13,
    35: 19, 36: 16, 37: 26, 38: 20, 40: 21,
}

# 40P 上的电源/地针脚，BOARD 模式用它们会报错
BOARD_POWER_PINS = {1, 2, 4, 6, 9, 14, 17, 20, 25, 30, 34, 39}

PIN_COUNT = 28

# gpio_function() 的返回值（与 RPi.GPIO 的常量取相同语义）
MODE_UNKNOWN = "unknown"
MODE_HARD_PWM = "hard_pwm"
MODE_SERIAL = "serial"
MODE_SPI = "spi"
MODE_I2C = "i2c"

# 引脚占用者编号（与固件一致）
OWNER_I2C1 = 1
OWNER_I2C2 = 2
OWNER_SPI1 = 3
OWNER_SPI2 = 4

# 固件 setup 模式字符串
_MODE_IN = {PUD_OFF: "IN", PUD_DOWN: "PD", PUD_UP: "PU"}
_MODE_OUT = "OUT"

_EDGE = {RISING: "RISE", FALLING: "FALL", BOTH: "BOTH"}

_EDGE_OFF = "OFF"
