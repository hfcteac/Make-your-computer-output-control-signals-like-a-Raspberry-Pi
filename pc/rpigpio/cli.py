"""命令行工具：python -m rpigpio [-p COM3] <action> [args...]

    python -m rpigpio --list
    python -m rpigpio -p COM3 info
    python -m rpigpio -p COM3 pins
    python -m rpigpio -p COM3 cap 17
    python -m rpigpio -p COM3 get 2
    python -m rpigpio -p COM3 set 17 1
    python -m rpigpio -p COM3 adc 2
    python -m rpigpio -p COM3 pwm 18 1000 50
    python -m rpigpio -p COM3 scan 1
    python -m rpigpio -p COM3 raw "PIN 17 CAP"
    python -m rpigpio -p COM3 monitor 2 3
    python -m rpigpio -p COM3 shell
"""

from __future__ import annotations

import argparse
import sys
import time

import rpigpio as GPIO
from ._transport import list_serial_ports


def _print_port_list() -> int:
    try:
        ports = list_serial_ports()
    except ImportError:
        print("缺少 pyserial，请先执行： pip install pyserial")
        return 1

    if not ports:
        print("没有找到串口。请检查 CH340 驱动与 USB 连接。")
        return 1
    print("可用串口：")
    for device, desc, is_ch34x in ports:
        tag = "  <- CH340" if is_ch34x else ""
        print("  %-8s %s%s" % (device, desc, tag))
    return 0


def _open(args):
    GPIO.setmode(GPIO.BCM)
    GPIO.initialize(port=args.port, baudrate=args.baud)
    if args.port:
        print("# connected: %s @ %d" % (args.port, args.baud))
    else:
        print("# connected (auto)")


def _do_info(args) -> int:
    _open(args)
    info = GPIO.board_info()
    print("固件信息：")
    for key in sorted(info):
        print("  %-8s %s" % (key, info[key]))
    return 0


def _do_pins(args) -> int:
    _open(args)
    print(" %-4s %-5s %-6s %s" % ("BCM", "引脚", "模式", "占用"))
    for item in GPIO.pins():
        owner = {0: "", 1: "I2C1", 2: "I2C2", 3: "SPI1", 4: "SPI2"}.get(
            item["owner"], str(item["owner"]))
        print(" %-4d %-5s %-6s %s" % (item["bcm"], item["name"],
                                      item["mode"], owner))
    return 0


def _do_cap(args) -> int:
    _open(args)
    pin = int(args.args[0])
    cap = GPIO.pin_cap(pin)
    print("BCM%-3d %s" % (cap["bcm"], cap["name"]))
    print("  ADC  : %s" % (("ADC_IN%d" % cap["adc"]) if cap["adc"] is not None
                           else "不支持"))
    print("  PWM  : %s" % (cap["pwm"] or "不支持"))
    print("  EXTI : 线 %d" % cap["exti"] if cap["exti"] is not None else "  EXTI : 无")
    if cap["jtag"]:
        print("  注意 : 该脚复位后归 JTAG，固件已自动禁用 JTAG")
    return 0


def _do_get(args) -> int:
    _open(args)
    for text in args.args:
        pin = int(text)
        print("BCM%-3d = %d" % (pin, GPIO.input(pin)))
    return 0


def _do_set(args) -> int:
    _open(args)
    pin = int(args.args[0])
    value = int(args.args[1])
    GPIO.setup(pin, GPIO.OUT)
    GPIO.output(pin, value)
    print("BCM%-3d <- %d" % (pin, value))
    return 0


def _do_adc(args) -> int:
    _open(args)
    pin = int(args.args[0])
    raw = GPIO.analog_read(pin)
    print("BCM%-3d raw=%d  voltage=%.3fV"
          % (pin, raw, raw * 3.3 / 4095.0))
    return 0


def _do_pwm(args) -> int:
    _open(args)
    pin = int(args.args[0])
    freq = int(args.args[1])
    duty = float(args.args[2])
    pwm = GPIO.PWM(pin, freq)
    pwm.start(duty)
    print("BCM%-3d PWM %dHz %.1f%%，Ctrl+C 停止" % (pin, freq, duty))
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        pwm.stop()
        GPIO.close()
    return 0


def _do_scan(args) -> int:
    _open(args)
    bus = int(args.args[0]) if args.args else 1
    i2c = GPIO.I2C(bus=bus)
    found = i2c.scan()
    i2c.close()
    if not found:
        print("I2C%d 上没有检测到器件" % bus)
    else:
        print("I2C%d 发现 %d 个器件：" % (bus, len(found)))
        for addr in found:
            print("  0x%02X" % addr)
    return 0


def _do_raw(args) -> int:
    _open(args)
    command = " ".join(args.args)
    if not command:
        print("用法: raw \"PIN 17 CAP\"")
        return 2
    from .gpio import _cmd
    result = _cmd(command)
    if isinstance(result, list):
        for line in result:
            print(line)
    elif result:
        print(result)
    else:
        print("OK")
    return 0


def _do_monitor(args) -> int:
    _open(args)
    targets = [int(x) for x in args.args] or [2]

    def on_edge(pin):
        print("  [%s] BCM%-3d level=%d"
              % (time.strftime("%H:%M:%S"), pin, GPIO.input(pin)))

    for pin in targets:
        GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        GPIO.add_event_detect(pin, GPIO.BOTH, callback=on_edge, bouncetime=20)

    print("监听 BCM %s 的双边沿，Ctrl+C 退出"
          % ", ".join(str(p) for p in targets))
    try:
        while True:
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        for pin in targets:
            GPIO.remove_event_detect(pin)
        GPIO.close()
    return 0


def _do_shell(args) -> int:
    _open(args)
    print("输入固件命令，空行或 quit 退出。例：PIN 17 CAP")
    from .gpio import _cmd
    try:
        while True:
            try:
                line = input("rpi> ")
            except EOFError:
                break
            line = line.strip()
            if not line or line.lower() in ("quit", "exit"):
                break
            try:
                result = _cmd(line)
            except Exception as exc:
                print("  ERR %s" % exc)
                continue
            if isinstance(result, list):
                for item in result:
                    print("  " + item)
            elif result:
                print("  " + result)
            else:
                print("  OK")
    except KeyboardInterrupt:
        pass
    finally:
        GPIO.close()
    return 0


ACTIONS = {
    "info": _do_info,
    "pins": _do_pins,
    "cap": _do_cap,
    "get": _do_get,
    "set": _do_set,
    "adc": _do_adc,
    "pwm": _do_pwm,
    "scan": _do_scan,
    "raw": _do_raw,
    "monitor": _do_monitor,
    "shell": _do_shell,
}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m rpigpio",
        description="STM32F103 树莓派 GPIO 模拟器 命令行工具",
    )
    parser.add_argument("--list", action="store_true", help="列出所有串口")
    parser.add_argument("--version", action="store_true", help="显示库版本")
    parser.add_argument("-p", "--port", help="串口号，如 COM3；省略则自动查找 CH340")
    parser.add_argument("-b", "--baud", type=int, default=115200, help="波特率")
    parser.add_argument("action", nargs="?", default="info",
                        choices=sorted(ACTIONS.keys()), help="要执行的操作")
    parser.add_argument("args", nargs="*", help="操作参数")

    args = parser.parse_args(argv)

    if args.list:
        return _print_port_list()
    if args.version:
        print("rpigpio %s" % GPIO.__version__)
        return 0

    handler = ACTIONS[args.action]
    try:
        return handler(args)
    except ImportError:
        print("缺少 pyserial，请先执行： pip install pyserial")
        return 1
    except GPIO.NotConnectedError as exc:
        print("连接失败：%s" % exc)
        return 1
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print("错误：%s" % exc)
        return 1
    finally:
        try:
            GPIO.close()
        except Exception:
            pass
