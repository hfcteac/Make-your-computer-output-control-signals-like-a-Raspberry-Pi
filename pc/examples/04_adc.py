"""模拟量采集：轮询 4 路 ADC 并换算电压。

接线：电位器两端接 3V3 / GND，中间抽头接 BCM2（PA0）
"""

import time

import rpigpio as GPIO

PINS = [2, 3, 4, 14]      # PA0 / PA1 / PA3 / PA2
VREF = 3.3

GPIO.initialize()
GPIO.setmode(GPIO.BCM)
for pin in PINS:
    GPIO.setup(pin, GPIO.IN)

print("Ctrl+C 退出")
try:
    while True:
        cells = []
        for pin in PINS:
            raw = GPIO.analog_read(pin)
            cells.append("BCM%-2d=%4d(%.2fV)" % (pin, raw, raw * VREF / 4095.0))
        print("  ".join(cells), end="\r")
        time.sleep(0.2)
except KeyboardInterrupt:
    print()
finally:
    GPIO.cleanup()
    GPIO.close()
