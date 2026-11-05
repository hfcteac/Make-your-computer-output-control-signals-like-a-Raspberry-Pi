"""呼吸灯：BCM17 硬件 PWM，1kHz，占空比按正弦变化。

接线：LED 正极 -> 220Ω -> BCM17，LED 负极 -> GND
"""

import math
import time

import rpigpio as GPIO

GPIO.initialize()
GPIO.setmode(GPIO.BCM)
GPIO.setup(17, GPIO.OUT)

pwm = GPIO.PWM(17, 1000)
pwm.start(0)

print("BCM17 呼吸灯，Ctrl+C 退出")
try:
    phase = 0.0
    while True:
        duty = (math.sin(phase) + 1.0) * 50.0
        pwm.ChangeDutyCycle(duty)
        phase += 0.05
        time.sleep(0.02)
except KeyboardInterrupt:
    pass
finally:
    pwm.stop()
    GPIO.cleanup()
    GPIO.close()
