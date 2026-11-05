"""按键中断：BCM2 接按键到 GND，下降沿触发回调。

接线：BCM2 --- 按键 --- GND（内部上拉已打开，不用外接电阻）
"""

import time

import rpigpio as GPIO

count = 0


def on_press(pin):
    global count
    count += 1
    print("第 %d 次按下（BCM%d，当前电平 %d）"
          % (count, pin, GPIO.input(pin)))


GPIO.initialize()
GPIO.setmode(GPIO.BCM)
GPIO.setup(2, GPIO.IN, pull_up_down=GPIO.PUD_UP)
GPIO.add_event_detect(2, GPIO.FALLING, callback=on_press, bouncetime=200)

print("按 BCM2 上的按键，Ctrl+C 退出")
try:
    while True:
        time.sleep(0.5)
except KeyboardInterrupt:
    pass
finally:
    GPIO.remove_event_detect(2)
    GPIO.cleanup()
    GPIO.close()
