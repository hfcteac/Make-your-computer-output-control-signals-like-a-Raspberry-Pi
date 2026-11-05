"""I2C 主机封装（固件侧硬件 I2C1 / I2C2）。

    i2c = rpigpio.I2C(bus=1, frequency=400000)
    print([hex(a) for a in i2c.scan()])
    i2c.write_byte_data(0x3C, 0x00, 0xAE)
    print(hex(i2c.read_byte_data(0x3C, 0x00)))
    i2c.close()

引脚由硬件固定，不能改：
    I2C1: SCL=BCM16(PB6)  SDA=BCM26(PB7)
    I2C2: SCL=BCM10(PB10) SDA=BCM25(PB11)
"""

from __future__ import annotations

from .gpio import _cmd

MAX_BLOCK = 32


class I2C(object):
    def __init__(self, bus: int = 1, frequency: int = 100000) -> None:
        if bus not in (1, 2):
            raise ValueError("bus 只能是 1 或 2")
        self.bus = bus
        self.frequency = int(frequency)
        self._ready = False

    # ------------------------------------------------------------ 生命周期
    def open(self):
        if self._ready:
            return self
        khz = int(max(10, min(400, self.frequency // 1000)))
        _cmd("I2C %d INIT %d" % (self.bus, khz))
        self._ready = True
        return self

    def close(self) -> None:
        if not self._ready:
            return
        try:
            _cmd("I2C %d DEINIT" % self.bus)
        finally:
            self._ready = False

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()
        return False

    # ------------------------------------------------------------ 基础操作
    def scan(self, timeout: float = 8.0):
        """扫描 0x08~0x77，返回有应答的地址列表。

        总线没有上拉电阻时，每个地址都要等固件侧超时，
        112 个地址可能要好几百毫秒到十几秒，所以这里给足超时。
        """
        self.open()
        payload = _cmd("I2C %d SCAN" % self.bus, timeout=timeout)
        parts = payload.split()
        if not parts:
            return []
        count = int(parts[0])
        return [int(x, 16) for x in parts[1:1 + count]]

    def read_byte(self, addr: int) -> int:
        self.open()
        payload = _cmd("I2C %d R %d 1" % (self.bus, addr))
        return int(payload, 16)

    def write_byte(self, addr: int, value: int) -> None:
        self.write_bytes(addr, [value])

    def write_bytes(self, addr: int, data) -> None:
        data = list(data)
        if not data:
            raise ValueError("data 不能为空")
        if len(data) > MAX_BLOCK:
            raise ValueError("单次最多 %d 字节，请分批写" % MAX_BLOCK)
        self.open()
        body = " ".join(str(int(b) & 0xFF) for b in data)
        _cmd("I2C %d W %d %s" % (self.bus, addr, body))

    # ------------------------------------------------------------ 寄存器式
    def read_byte_data(self, addr: int, reg: int) -> int:
        return self.read_i2c_block_data(addr, reg, 1)[0]

    def write_byte_data(self, addr: int, reg: int, value: int) -> None:
        self.open()
        _cmd("I2C %d W %d %d %d" % (self.bus, addr, int(reg) & 0xFF,
                                    int(value) & 0xFF))

    def read_i2c_block_data(self, addr: int, reg: int, length: int):
        if not 1 <= length <= MAX_BLOCK:
            raise ValueError("length 必须在 1~%d" % MAX_BLOCK)
        self.open()
        payload = _cmd("I2C %d WR %d %d %d"
                       % (self.bus, addr, int(reg) & 0xFF, length))
        return [int(x, 16) for x in payload.split()]

    def write_i2c_block_data(self, addr: int, reg: int, data) -> None:
        data = list(data)
        if not data:
            raise ValueError("data 不能为空")
        if len(data) > MAX_BLOCK:
            raise ValueError("单次最多 %d 字节" % MAX_BLOCK)
        self.open()
        body = " ".join(str(int(b) & 0xFF) for b in data)
        _cmd("I2C %d W %d %d %s" % (self.bus, addr, int(reg) & 0xFF, body))

    # ------------------------------------------------------------ 便捷
    def ping(self, addr: int) -> bool:
        """探测单个地址是否有应答。"""
        from .exceptions import CommandError

        self.open()
        try:
            _cmd("I2C %d R %d 1" % (self.bus, addr))
            return True
        except CommandError:
            return False


# pyserial-less 的别名，方便从 smbus 迁移
SMBus = I2C
