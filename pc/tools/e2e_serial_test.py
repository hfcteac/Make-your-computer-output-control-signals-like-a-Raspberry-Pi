"""真实串口端到端测试。

用一个虚拟串口对（默认 COM2 <-> COM21）：
本脚本在 app 端（COM21）用 rpigpio 正常操作，
同时在 board 端（COM2）拉起 tools/fake_board.py 扮演 STM32 固件。

    python tools/e2e_serial_test.py
    python tools/e2e_serial_test.py --board-port COM2 --app-port COM21
    python tools/e2e_serial_test.py --keep-board     # 板子已手动启动

这一层能验证单元测试覆盖不到的东西：
真实串口的打开/关闭、分包与粘包、行缓冲、异步 EVT 混在响应流里、
多行回复的真实时序、以及 win32 / pyserial 两个后端。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import rpigpio as GPIO  # noqa: E402


def wait_connect(app_port: str, baud: int, timeout: float = 3.0):
    last = None
    for _ in range(12):
        try:
            return GPIO.initialize(port=app_port, baudrate=baud, timeout=timeout)
        except Exception as exc:      # noqa: BLE001
            last = exc
            time.sleep(0.3)
    raise RuntimeError("连不上 %s：%s" % (app_port, last))


def main() -> int:
    parser = argparse.ArgumentParser(description="真实串口端到端测试")
    parser.add_argument("--board-port", default="COM2")
    parser.add_argument("--app-port", default="COM21")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--keep-board", action="store_true",
                        help="不在本进程里启动 fake_board")
    args = parser.parse_args()

    board = None
    if not args.keep_board:
        board = subprocess.Popen(
            [sys.executable, os.path.join(HERE, "fake_board.py"),
             args.board_port, "--baud", str(args.baud),
             "--event-pin", "2", "--event-period", "0.25"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(1.5)

    passed = []
    failed = []

    def check(name, fn):
        try:
            fn()
            passed.append(name)
            print("  [PASS] %s" % name)
        except Exception as exc:      # noqa: BLE001
            failed.append((name, exc))
            print("  [FAIL] %s -> %r" % (name, exc))

    try:
        print("连接 %s ..." % args.app_port)
        wait_connect(args.app_port, args.baud)
        print("已连接，开始测试\n")

        GPIO.setmode(GPIO.BCM)

        def t_info():
            info = GPIO.board_info()
            assert info["fw"].startswith("RPi-GPIO-Emu"), info
            assert info["pins"] == "28", info
            assert "sysclk" in info, info

        def t_pins_multiline():
            table = GPIO.pins()
            assert len(table) == 28, len(table)
            assert table[17]["name"] == "PA6", table[17]

        def t_help():
            lines = GPIO.help_text()
            assert isinstance(lines, list) and lines, lines
            assert all(line != "END" for line in lines)

        def t_digital():
            GPIO.setup(17, GPIO.OUT)
            GPIO.output(17, 1)
            assert GPIO.input(17) == 1
            GPIO.output(17, 0)
            assert GPIO.input(17) == 0

        def t_pull():
            GPIO.setup(3, GPIO.IN, pull_up_down=GPIO.PUD_UP)
            assert GPIO.gpio_function(3) == GPIO.IN

        def t_pwm():
            pwm = GPIO.PWM(17, 1000)
            pwm.start(37.5)
            pwm.ChangeDutyCycle(80)
            pwm.ChangeFrequency(2000)
            pwm.stop()

        def t_adc():
            value = GPIO.analog_read(2)
            assert 0 <= value <= 4095, value
            voltage = GPIO.analog_read_voltage(2)
            assert 0.0 <= voltage <= 3.3, voltage

        def t_pin_cap():
            cap = GPIO.pin_cap(2)
            assert cap["adc"] == 0, cap
            assert cap["pwm"] == "TIM2_CH1", cap

        def t_i2c():
            i2c = GPIO.I2C(bus=1, frequency=400000)
            try:
                assert i2c.scan() == [0x3C]
                assert i2c.read_byte_data(0x3C, 0x00) == 0xAE
                i2c.write_byte_data(0x3C, 0x02, 0x5A)
                assert i2c.read_byte_data(0x3C, 0x02) == 0x5A
            finally:
                i2c.close()

        def t_spi_chunked():
            spi = GPIO.SPI(bus=1, speed=1000000, mode=0)
            try:
                rx = spi.xfer2([0] * 40)       # 跨两个 32 字节分块
                assert len(rx) == 40, len(rx)
                assert rx == [0xFF] * 40, rx[:8]
            finally:
                spi.close()

        def t_event_callback():
            hits = []
            GPIO.setup(2, GPIO.IN)
            GPIO.add_event_detect(2, GPIO.BOTH,
                                  callback=lambda pin: hits.append(pin))
            time.sleep(1.2)
            GPIO.remove_event_detect(2)
            assert len(hits) >= 2, "只收到 %d 个事件" % len(hits)

        def t_wait_for_edge():
            GPIO.setup(2, GPIO.IN)
            GPIO.add_event_detect(2, GPIO.BOTH)
            try:
                assert GPIO.wait_for_edge(2, GPIO.BOTH, timeout=2.0) == 2
            finally:
                GPIO.remove_event_detect(2)

        def t_event_detected():
            GPIO.setup(2, GPIO.IN)
            GPIO.add_event_detect(2, GPIO.BOTH)
            try:
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if GPIO.event_detected(2):
                        return
                    time.sleep(0.05)
                raise AssertionError("event_detected 一直为 False")
            finally:
                GPIO.remove_event_detect(2)

        def t_throughput():
            GPIO.setup(17, GPIO.OUT)
            start = time.monotonic()
            for i in range(100):
                GPIO.output(17, i & 1)
            elapsed = time.monotonic() - start
            print("         单脚 100 次 output: %.3fs（%.2fms/条）"
                  % (elapsed, elapsed * 10))
            assert GPIO.input(17) == 1        # 最后一次 i = 99

        def t_batch_compare():
            GPIO.setup([17, 27, 22], GPIO.OUT, initial=0)

            start = time.monotonic()
            for _ in range(50):
                GPIO.output([17, 27, 22], [1, 0, 1])
            batch_time = time.monotonic() - start

            start = time.monotonic()
            for _ in range(50):
                GPIO.output(17, 1)
                GPIO.output(27, 0)
                GPIO.output(22, 1)
            single_time = time.monotonic() - start

            print("         3 脚 x50 次: 批量 %.3fs vs 逐条 %.3fs (提速 %.1fx)"
                  % (batch_time, single_time,
                     single_time / max(batch_time, 1e-9)))
            assert batch_time < single_time * 0.6, "批量没有明显收益"

        def t_cleanup():
            GPIO.cleanup()
            table = GPIO.pins()
            dirty = [item["bcm"] for item in table if item["mode"] != "FREE"]
            assert not dirty, "未释放: %s" % dirty

        check("INFO 多行回复", t_info)
        check("PINS 28 行", t_pins_multiline)
        check("HELP 多行回复", t_help)
        check("数字 IO 往返", t_digital)
        check("上拉输入", t_pull)
        check("PWM 千分比/变频", t_pwm)
        check("ADC + 电压换算", t_adc)
        check("引脚能力查询", t_pin_cap)
        check("I2C 扫描/读写", t_i2c)
        check("SPI 40 字节跨块", t_spi_chunked)
        check("EXTI 回调", t_event_callback)
        check("wait_for_edge", t_wait_for_edge)
        check("event_detected 轮询", t_event_detected)
        check("单脚 100 次连写", t_throughput)
        check("批量 vs 逐条", t_batch_compare)
        check("cleanup 全部释放", t_cleanup)

    finally:
        try:
            GPIO.close()
        except Exception:             # noqa: BLE001
            pass
        if board is not None:
            board.terminate()
            try:
                board.wait(timeout=3)
            except subprocess.TimeoutExpired:
                board.kill()

    total = len(passed) + len(failed)
    print("\n%d/%d 通过" % (len(passed), total))
    if failed:
        print("失败项：")
        for name, exc in failed:
            print("  - %s: %r" % (name, exc))
        return 1
    print("ALL_E2E_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
