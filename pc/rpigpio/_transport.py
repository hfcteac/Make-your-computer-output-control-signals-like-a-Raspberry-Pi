"""传输层：把"按行读写"抽出来，方便替换成假设备做单元测试。

串口后端优先用 pyserial；Windows 上没有 pyserial 时自动退回
内置的 Win32 实现（_winserial.py），所以这个库在 Windows 上零依赖可用。
"""

from __future__ import annotations

import sys
import time

# CH340 / CH341 / CH9102 的 USB VID:PID
CH34X_IDS = ((0x1A86, 0x7523), (0x1A86, 0x5523), (0x1A86, 0x55D4))

NO_SERIAL_MSG = (
    "非 Windows 平台需要 pyserial：pip install pyserial"
)


class Transport(object):
    """最小传输接口。"""

    def write(self, data: bytes) -> None:  # pragma: no cover - 接口
        raise NotImplementedError

    def readline(self, timeout: float):
        """返回一行 bytes（含换行），超时返回 None。"""
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - 接口
        pass


class _PyserialBackend(object):
    def __init__(self, port: str, baudrate: int, read_timeout: float) -> None:
        import serial

        self.port = port
        self.baudrate = baudrate
        self._serial = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=read_timeout,
            write_timeout=2.0,
        )
        self._serial.reset_input_buffer()
        self._serial.reset_output_buffer()

    def write(self, data: bytes) -> None:
        self._serial.write(data)
        self._serial.flush()

    def readline(self, timeout: float):
        deadline = time.monotonic() + timeout
        while True:
            line = self._serial.readline()
            if line:
                return line
            if time.monotonic() >= deadline:
                return None

    def close(self) -> None:
        try:
            self._serial.close()
        except Exception:
            pass


def _make_backend(port: str, baudrate: int, read_timeout: float):
    try:
        import serial  # noqa: F401
    except ImportError:
        if sys.platform == "win32":
            from ._winserial import Win32Serial
            return Win32Serial(port, baudrate)
        raise ImportError(NO_SERIAL_MSG)
    return _PyserialBackend(port, baudrate, read_timeout)


class SerialTransport(Transport):
    """真实串口。后端由 _make_backend 决定。"""

    def __init__(self, port: str, baudrate: int = 115200,
                 read_timeout: float = 0.01) -> None:
        self.port = port
        self.baudrate = baudrate
        self._impl = _make_backend(port, baudrate, read_timeout)

    def write(self, data: bytes) -> None:
        self._impl.write(data)

    def readline(self, timeout: float):
        return self._impl.readline(timeout)

    def close(self) -> None:
        self._impl.close()


def _backend_name() -> str:
    try:
        import serial  # noqa: F401
    except ImportError:
        if sys.platform == "win32":
            return "win32"
        return "none"
    return "pyserial"


def list_serial_ports():
    """列出系统串口，返回 [(device, description, is_ch34x), ...]。"""
    if _backend_name() == "win32":
        from ._winserial import list_ports_raw
        return list_ports_raw()

    try:
        from serial.tools import list_ports
    except ImportError:
        raise ImportError(NO_SERIAL_MSG)

    result = []
    seen = set()
    for info in list_ports.comports():
        if info.device in seen:      # pyserial 有时会重复列出同一个口
            continue
        seen.add(info.device)
        is_ch34x = (info.vid, info.pid) in CH34X_IDS if info.vid else False
        result.append((info.device, info.description or "", is_ch34x))
    return result


def find_port() -> str:
    """自动挑一个串口：优先 CH340，其次唯一串口，否则报错。"""
    ports = list_serial_ports()
    if not ports:
        raise RuntimeError("没有找到任何串口，请确认 CH340 驱动已安装、板子已插上")

    for device, _desc, is_ch34x in ports:
        if is_ch34x:
            return device

    if len(ports) == 1:
        return ports[0][0]

    names = ", ".join(p[0] for p in ports)
    raise RuntimeError(
        "找到多个串口（%s），但都不是 CH340，请用 port= 显式指定" % names
    )
