"""Windows 原生串口后端（ctypes 直调 kernel32）。

没有 pyserial、或者 pip 装不上时用这个顶上。
只在 win32 平台可用。
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("_winserial 只支持 Windows")

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

PURGE_ALL = 0x0001 | 0x0002 | 0x0004 | 0x0008

CH34X_VID = "VID_1A86"
CH34X_PIDS = ("PID_7523", "PID_5523", "PID_55D4")

_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.ReadFile.argtypes = [
    wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
]
_k32.WriteFile.argtypes = [
    wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
]


class DCB(ctypes.Structure):
    _fields_ = [
        ("DCBlength", wintypes.DWORD),
        ("BaudRate", wintypes.DWORD),
        ("fBinary", wintypes.DWORD, 1),
        ("fParity", wintypes.DWORD, 1),
        ("fOutxCtsFlow", wintypes.DWORD, 1),
        ("fOutxDsrFlow", wintypes.DWORD, 1),
        ("fDtrControl", wintypes.DWORD, 2),
        ("fDsrSensitivity", wintypes.DWORD, 1),
        ("fTXContinueOnXoff", wintypes.DWORD, 1),
        ("fOutX", wintypes.DWORD, 1),
        ("fInX", wintypes.DWORD, 1),
        ("fErrorChar", wintypes.DWORD, 1),
        ("fNull", wintypes.DWORD, 1),
        ("fRtsControl", wintypes.DWORD, 2),
        ("fAbortOnError", wintypes.DWORD, 1),
        ("fDummy2", wintypes.DWORD, 17),
        ("wReserved", wintypes.WORD),
        ("XonLim", wintypes.WORD),
        ("XoffLim", wintypes.WORD),
        ("ByteSize", wintypes.BYTE),
        ("Parity", wintypes.BYTE),
        ("StopBits", wintypes.BYTE),
        ("XonChar", ctypes.c_char),
        ("XoffChar", ctypes.c_char),
        ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char),
        ("EvtChar", ctypes.c_char),
        ("wReserved1", wintypes.WORD),
    ]


class COMMTIMEOUTS(ctypes.Structure):
    _fields_ = [
        ("ReadIntervalTimeout", wintypes.DWORD),
        ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
        ("ReadTotalTimeoutConstant", wintypes.DWORD),
        ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
        ("WriteTotalTimeoutConstant", wintypes.DWORD),
    ]


class Win32Serial(object):
    """最小串口实现：8N1，读非阻塞。"""

    def __init__(self, port: str, baudrate: int = 115200) -> None:
        self.port = port
        self.baudrate = baudrate
        self._buf = b""

        path = port if port.startswith("\\\\.\\") else "\\\\.\\" + port
        handle = _k32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE,
                                  0, None, OPEN_EXISTING, 0, None)
        if handle == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            raise OSError("打开串口 %s 失败（Win32 错误码 %d）" % (port, err))
        self._handle = handle

        try:
            self._configure()
        except Exception:
            self.close()
            raise

    def _configure(self) -> None:
        dcb = DCB()
        dcb.DCBlength = ctypes.sizeof(DCB)
        if not _k32.GetCommState(self._handle, ctypes.byref(dcb)):
            raise OSError("GetCommState 失败")

        dcb.BaudRate = self.baudrate
        dcb.ByteSize = 8
        dcb.Parity = 0            # NOPARITY
        dcb.StopBits = 0          # ONESTOPBIT
        dcb.fBinary = 1
        dcb.fParity = 0
        dcb.fOutxCtsFlow = 0
        dcb.fOutxDsrFlow = 0
        dcb.fDtrControl = 1       # DTR_CONTROL_ENABLE
        dcb.fDsrSensitivity = 0
        dcb.fTXContinueOnXoff = 1
        dcb.fOutX = 0
        dcb.fInX = 0
        dcb.fErrorChar = 0
        dcb.fNull = 0
        dcb.fRtsControl = 1       # RTS_CONTROL_ENABLE
        dcb.fAbortOnError = 0

        if not _k32.SetCommState(self._handle, ctypes.byref(dcb)):
            raise OSError("SetCommState 失败（波特率 %d）" % self.baudrate)

        timeouts = COMMTIMEOUTS()
        timeouts.ReadIntervalTimeout = 1
        timeouts.ReadTotalTimeoutMultiplier = 0
        timeouts.ReadTotalTimeoutConstant = 0
        timeouts.WriteTotalTimeoutMultiplier = 0
        timeouts.WriteTotalTimeoutConstant = 1000
        _k32.SetCommTimeouts(self._handle, ctypes.byref(timeouts))

        _k32.PurgeComm(self._handle, PURGE_ALL)

    # ------------------------------------------------------------ 读写
    def write(self, data: bytes) -> None:
        raw = bytes(data)
        written = wintypes.DWORD(0)
        buf = ctypes.create_string_buffer(raw, len(raw))
        ok = _k32.WriteFile(self._handle, buf, len(raw),
                            ctypes.byref(written), None)
        if not ok:
            raise OSError("WriteFile 失败（Win32 错误码 %d）"
                          % ctypes.get_last_error())
        if written.value != len(raw):
            raise OSError("只写入了 %d/%d 字节" % (written.value, len(raw)))

    def _read_some(self, size: int = 256) -> bytes:
        buf = ctypes.create_string_buffer(size)
        got = wintypes.DWORD(0)
        ok = _k32.ReadFile(self._handle, buf, size,
                           ctypes.byref(got), None)
        if not ok:
            return b""
        return buf.raw[:got.value]

    def readline(self, timeout: float):
        deadline = time.monotonic() + timeout
        while True:
            index = self._buf.find(b"\n")
            if index >= 0:
                line = self._buf[:index + 1]
                self._buf = self._buf[index + 1:]
                return line

            chunk = self._read_some()
            if chunk:
                self._buf += chunk
                continue

            if time.monotonic() >= deadline:
                return None
            time.sleep(0.001)

    # 下面几个方法是为了和 pyserial 的用法对齐，方便直接替换
    def read(self, size: int = 256) -> bytes:
        if self._buf:
            chunk = self._buf[:size]
            self._buf = self._buf[size:]
            return chunk
        return self._read_some(size)

    def flush(self) -> None:
        pass

    def reset_input_buffer(self) -> None:
        self._buf = b""
        while self._read_some(4096):
            pass

    def reset_output_buffer(self) -> None:
        pass

    def close(self) -> None:
        if self._handle:
            _k32.CloseHandle(self._handle)
            self._handle = None


# ---------------------------------------------------------------- 端口枚举
def _enum_com_ports() -> list:
    """从注册表读出所有 COM 口名（已去重）。"""
    ports = []
    seen = set()

    try:
        import winreg
    except ImportError:  # pragma: no cover
        return ports

    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"HARDWARE\DEVICEMAP\SERIALCOMM")
    except OSError:
        return ports

    index = 0
    while True:
        try:
            _name, value, _kind = winreg.EnumValue(key, index)
        except OSError:
            break
        index += 1
        if not isinstance(value, str):
            continue
        if not value.upper().startswith("COM"):
            continue
        if value in seen:
            continue
        seen.add(value)
        ports.append(value)
    return ports


def _usb_port_map() -> dict:
    """{COM 口: (FriendlyName, VID_PID 键名)}，只覆盖 USB 枚举设备。"""
    mapping = {}
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return mapping

    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                              r"SYSTEM\CurrentControlSet\Enum\USB")
    except OSError:
        return mapping

    index = 0
    while True:
        try:
            vidpid = winreg.EnumKey(root, index)
        except OSError:
            break
        index += 1

        try:
            vid_key = winreg.OpenKey(root, vidpid)
        except OSError:
            continue

        sub_index = 0
        while True:
            try:
                instance = winreg.EnumKey(vid_key, sub_index)
            except OSError:
                break
            sub_index += 1

            base = vidpid + "\\" + instance

            friendly = ""
            try:
                inst_key = winreg.OpenKey(root, base)
                value, _kind = winreg.QueryValueEx(inst_key, "FriendlyName")
                if isinstance(value, str):
                    friendly = value
            except OSError:
                pass

            port = None
            try:
                dev_key = winreg.OpenKey(root, base + "\\Device Parameters")
                value, _kind = winreg.QueryValueEx(dev_key, "PortName")
                if isinstance(value, str):
                    port = value
            except OSError:
                port = None

            if port and port.upper().startswith("COM") and port not in mapping:
                mapping[port] = (friendly, vidpid)
    return mapping


def _is_ch34x(vidpid: str, friendly: str) -> bool:
    upper = vidpid.upper()
    if CH34X_VID in upper and any(pid in upper for pid in CH34X_PIDS):
        return True
    text = friendly.upper()
    return "CH340" in text or "CH341" in text or "CH9102" in text


def list_ports_raw() -> list:
    """返回 [(device, description, is_ch34x)]。"""
    usb_map = _usb_port_map()
    result = []
    for port in sorted(_enum_com_ports()):
        friendly, vidpid = usb_map.get(port, ("", ""))
        is_ch34x = _is_ch34x(vidpid, friendly)
        if friendly:
            desc = friendly
        elif vidpid:
            desc = "USB 串口"
        else:
            desc = "串口"
        result.append((port, desc, is_ch34x))
    return result
