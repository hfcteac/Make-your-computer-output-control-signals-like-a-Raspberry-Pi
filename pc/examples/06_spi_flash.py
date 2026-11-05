"""SPI 读 W25Qxx Flash 的 JEDEC ID（0x9F 指令）。

接线（SPI1，硬件固定）：
    SCK  = BCM18 = PA5
    MISO = BCM17 = PA6
    MOSI = BCM27 = PA7
    NSS  = BCM15 = PA4（软件片选，由库自动控制）
"""

import rpigpio as GPIO

GPIO.initialize()
GPIO.setmode(GPIO.BCM)

spi = GPIO.SPI(bus=1, speed=1000000, mode=0)
try:
    rx = spi.xfer2([0x9F, 0x00, 0x00, 0x00])
    print("原始回读：%s" % ["0x%02X" % b for b in rx])
    print("JEDEC ID：%02X %02X %02X" % (rx[1], rx[2], rx[3]))
    print("（正常应为 EF 40 xx 之类，EF = Winbond）")
finally:
    spi.close()
    GPIO.cleanup()
    GPIO.close()
