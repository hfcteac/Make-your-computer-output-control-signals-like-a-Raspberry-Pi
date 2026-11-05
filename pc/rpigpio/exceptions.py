"""异常定义。

固件返回 ``ERR <CODE>``，这里按 CODE 映射到不同异常类型，
方便上层直接 ``except rpigpio.PinError`` 精准捕获。
"""

from __future__ import annotations


class RPiGPIOError(Exception):
    """本库所有异常的基类。"""


class NotConnectedError(RPiGPIOError):
    """尚未调用 initialize() 或串口已关闭。"""


class LinkTimeoutError(RPiGPIOError):
    """等待固件回复超时。"""


class ProtocolError(RPiGPIOError):
    """回复格式不符合协议（正常情况下不会出现）。"""


class CommandError(RPiGPIOError):
    """固件返回 ERR。"""

    code = "FAIL"

    def __init__(self, command: str = "", detail: str = "") -> None:
        self.command = command
        self.detail = detail
        msg = "firmware error"
        if command:
            msg = "%s <- %r" % (msg, command)
        super().__init__(msg)


class PinError(CommandError):
    """ERR PIN：BCM 编号不存在（只支持 0~27）。"""

    code = "PIN"


class ArgumentError(CommandError):
    """ERR ARG：参数越界或格式不对。"""

    code = "ARG"


class ModeError(CommandError):
    """ERR MODE：当前引脚模式不允许该操作（例如引脚没被 IN/OUT 配置过）。"""

    code = "MODE"


class BusyError(CommandError):
    """ERR BUSY：引脚被 PWM/EXTI/I2C/SPI 占用。"""

    code = "BUSY"


class ConflictError(CommandError):
    """ERR CONFLICT：EXTI 线冲突，或同一路定时器频率不一致。"""

    code = "CONFLICT"


class NotSupportedError(CommandError):
    """ERR NOSUPPORT：该引脚没有这个功能（例如 BCM19 没有 ADC）。"""

    code = "NOSUPPORT"


class NackError(CommandError):
    """ERR NACK：I2C 从机没有应答（地址错或器件没接）。"""

    code = "NACK"


class DeviceTimeoutError(CommandError):
    """ERR TIMEOUT：固件侧总线/外设超时。"""

    code = "TIMEOUT"


_ERROR_MAP = {
    "PIN": PinError,
    "ARG": ArgumentError,
    "MODE": ModeError,
    "BUSY": BusyError,
    "CONFLICT": ConflictError,
    "NOSUPPORT": NotSupportedError,
    "NACK": NackError,
    "TIMEOUT": DeviceTimeoutError,
    "NOMEM": ArgumentError,
}


def make_error(code: str, command: str = "") -> CommandError:
    """按固件错误码构造异常实例。"""
    cls = _ERROR_MAP.get(code, CommandError)
    return cls(command)
