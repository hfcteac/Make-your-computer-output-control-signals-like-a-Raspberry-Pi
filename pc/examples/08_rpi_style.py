"""用 RPi.GPIO 的写法直接跑。

树莓派代码照抄过来，setup / output / input / 中断 这些都能用。
但 PWM 只能用本板真有硬件 PWM 的脚：
    0 1 2 3 4 14 16 17 20 21 22 23 26 27
树莓派教程常用的 GPIO12 / 13 / 18 / 19 在本板上没有 PWM，跑不了。
"""

import time

import RPi.GPIO as GPIO

GPIO.setmode(GPIO.BCM)          # 这一句会自动连串口

LED = 17
GPIO.setup(LED, GPIO.OUT)

print("VERSION       =", GPIO.VERSION)
print("RPI_INFO TYPE =", GPIO.RPI_INFO["TYPE"])
print("gpio_function =", GPIO.gpio_function(LED))

for _ in range(5):
    GPIO.output(LED, GPIO.HIGH)
    time.sleep(0.2)
    GPIO.output(LED, GPIO.LOW)
    time.sleep(0.2)

# 顺便演示 PWM（换成有硬件 PWM 的脚）
GPIO.setup(2, GPIO.OUT)
pwm = GPIO.PWM(2, 1000)
pwm.start(30)
time.sleep(1.0)
pwm.stop()

GPIO.cleanup()
GPIO.close()
