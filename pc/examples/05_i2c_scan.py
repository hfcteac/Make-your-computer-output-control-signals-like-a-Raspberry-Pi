"""I2C 扫描 + 寄存器读写演示。

接线（I2C1，硬件固定）：
    SCL = BCM16 = PB6
    SDA = BCM26 = PB7
    两根线都要 4.7k 上拉到 3V3
"""

import rpigpio as GPIO

GPIO.initialize()
GPIO.setmode(GPIO.BCM)

i2c = GPIO.I2C(bus=1, frequency=400000)
try:
    found = i2c.scan()
    print("I2C1 发现 %d 个器件：%s"
          % (len(found), ["0x%02X" % a for a in found]))

    for addr in found:
        try:
            who = i2c.read_byte_data(addr, 0x00)
            print("  0x%02X reg0x00 = 0x%02X" % (addr, who))
        except GPIO.RPiGPIOError as exc:
            print("  0x%02X 读取失败：%s" % (addr, exc))
finally:
    i2c.close()
    GPIO.cleanup()
    GPIO.close()
