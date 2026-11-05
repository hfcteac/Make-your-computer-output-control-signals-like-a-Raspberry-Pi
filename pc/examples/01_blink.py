"""闪灯：BCM17（PB6）每秒翻转一次。

接线：LED 正极 -> 220Ω -> BCM17，LED 负极 -> GND
"""

import time

import rpigpio as GPIO

GPIO.initialize()                 # 自动找 CH340；也可以 initialize(port="COM3")
GPIO.setmode(GPIO.BCM)
GPIO.setup(17, GPIO.OUT)

print("BCM17 闪烁中，Ctrl+C 退出")
try:
    while True:
        GPIO.output(17, GPIO.HIGH)
        time.sleep(0.5)
        GPIO.output(17, GPIO.LOW)
        time.sleep(0.5)
except KeyboardInterrupt:
    pass
finally:
    GPIO.cleanup()
    GPIO.close()
