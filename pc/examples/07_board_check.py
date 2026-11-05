"""板子自检：连上之后打印固件信息、28 个引脚能力和当前占用情况。"""

import rpigpio as GPIO

GPIO.initialize()
GPIO.setmode(GPIO.BCM)

print("=== 固件 ===")
info = GPIO.board_info()
for key in sorted(info):
    print("  %-10s %s" % (key, info[key]))

print()
print("=== 引脚能力 ===")
print(" BCM  引脚    ADC    PWM            EXTI")
for pin in range(GPIO.PIN_COUNT):
    cap = GPIO.pin_cap(pin)
    adc = ("IN%d" % cap["adc"]) if cap["adc"] is not None else "-"
    print(" %-4d %-5s  %-5s  %-13s  %d"
          % (pin, cap["name"], adc, cap["pwm"] or "-", cap["exti"]))

print()
print("=== 当前已配置的引脚 ===")
active = [item for item in GPIO.pins()
          if item["mode"] != "FREE" or item["owner"]]
if not active:
    print("  （全部处于 FREE 浮空输入）")
else:
    owner_name = {0: "", 1: "I2C1", 2: "I2C2", 3: "SPI1", 4: "SPI2"}
    for item in active:
        print("  BCM%-3d %-5s %-6s %s"
              % (item["bcm"], item["name"], item["mode"],
                 owner_name.get(item["owner"], "")))

GPIO.close()
