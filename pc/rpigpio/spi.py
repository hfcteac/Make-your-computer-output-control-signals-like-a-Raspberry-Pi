"""SPI 主机封装（固件侧硬件 SPI1 / SPI2，NSS 由软件控制）。

    spi = rpigpio.SPI(bus=1, speed=1000000, mode=0)
    print([hex(b) for b in spi.xfer2([0x9F, 0, 0, 0])])
    spi.close()

引脚由硬件固定：
    SPI1: SCK=BCM18(PA5) MISO=BCM17(PA6) MOSI=BCM27(PA7) NSS=BCM15(PA4)
    SPI2: SCK=BCM8(PB13) MISO=BCM11(PB14) MOSI=BCM7(PB15)  NSS=BCM9(PB12)
"""

from __future__ import annotations

from .gpio import _cmd

MAX_CHUNK = 32


class SPI(object):
    def __init__(self, bus: int = 1, speed: int = 1000000,
                 mode: int = 0, device: int = 0) -> None:
        if bus not in (1, 2):
            raise ValueError("bus 只能是 1 或 2")
        if mode not in (0, 1, 2, 3):
            raise ValueError("mode 只能是 0/1/2/3")
        if device != 0:
            raise ValueError(
                "本板每条 SPI 总线只有一片硬件 NSS，device 固定为 0；"
                "要接多个从机请用 spi.select(True/False) 手动控制片选"
            )
        self.bus = bus
        self.speed = int(speed)
        self.mode = int(mode)
        self.device = 0
        self._ready = False

    # ------------------------------------------------------------ 生命周期
    def open(self):
        if self._ready:
            return self
        _cmd("SPI %d INIT %d %d" % (self.bus, self.speed, self.mode))
        _cmd("SPI %d CS 1" % self.bus)
        self._ready = True
        return self

    def close(self) -> None:
        if not self._ready:
            return
        try:
            _cmd("SPI %d DEINIT" % self.bus)
        finally:
            self._ready = False

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()
        return False

    # ------------------------------------------------------------ 片选
    def select(self, active: bool) -> None:
        """手动控制 NSS：active=True 拉低（选中）。"""
        self.open()
        _cmd("SPI %d CS %d" % (self.bus, 0 if active else 1))

    # ------------------------------------------------------------ 传输
    def _raw_xfer(self, data) -> list:
        data = [int(b) & 0xFF for b in data]
        result = []
        for start in range(0, len(data), MAX_CHUNK):
            chunk = data[start:start + MAX_CHUNK]
            body = " ".join(str(b) for b in chunk)
            payload = _cmd("SPI %d XFER %s" % (self.bus, body))
            result.extend(int(x, 16) for x in payload.split())
        if len(result) != len(data):
            raise RuntimeError(
                "SPI 回读长度不匹配：发出 %d 字节，收到 %d 字节"
                % (len(data), len(result))
            )
        return result

    def xfer2(self, data) -> list:
        """片选自动拉低 -> 传输 -> 拉高，返回同时收到的字节。"""
        self.open()
        _cmd("SPI %d CS 0" % self.bus)
        try:
            return self._raw_xfer(data)
        finally:
            _cmd("SPI %d CS 1" % self.bus)

    def transfer(self, data) -> list:
        """同 xfer2（spidev 命名）。"""
        return self.xfer2(data)

    def writebytes(self, data) -> None:
        self.xfer2(data)

    def readbytes(self, length: int) -> list:
        if length <= 0:
            raise ValueError("length 必须 > 0")
        return self.xfer2([0] * length)

    def write_then_read(self, tx, rx_len: int) -> list:
        """先发 tx，再继续发 0x00 收 rx_len 字节，中间不抬片选。"""
        self.open()
        _cmd("SPI %d CS 0" % self.bus)
        try:
            self._raw_xfer(list(tx))
            return self._raw_xfer([0] * rx_len)
        finally:
            _cmd("SPI %d CS 1" % self.bus)
