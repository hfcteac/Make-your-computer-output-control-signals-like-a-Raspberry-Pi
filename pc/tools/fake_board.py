"""虚拟板子：在**真实串口**上模拟 STM32 固件，用于端到端测试。

配合一对虚拟串口（例如 ELTIMA 的 COM2 <-> COM21）：

    终端 A:  python tools/fake_board.py COM2 --event-pin 2
    终端 B:  python tools/e2e_serial_test.py COM21

命令处理逻辑复用了 tests/fake_device.py，所以协议行为与单元测试完全一致。
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from tests.fake_device import FakeDevice  # noqa: E402


def _open_serial(port: str, baud: int):
    """优先 pyserial，没有则用内置 Win32 后端，保证测试环境零依赖。"""
    try:
        import serial
    except ImportError:
        from rpigpio._winserial import Win32Serial
        return Win32Serial(port, baud)

    ser = serial.Serial(port, baud, timeout=0.02)
    ser.reset_input_buffer()
    ser.reset_output_buffer()
    return ser


class SerialBoard(object):
    def __init__(self, port: str, baud: int = 115200) -> None:
        self.ser = _open_serial(port, baud)

        self.dev = FakeDevice()
        self.dev._emit = self._send          # 把输出重定向到串口
        self._stop = threading.Event()
        self._threads = []

    def _send(self, text: str) -> None:
        try:
            self.ser.write((text + "\r\n").encode("ascii"))
            self.ser.flush()
        except Exception:
            pass

    def start_event_pump(self, pin: int, period: float) -> None:
        """周期性产生边沿事件，但只有上位机使能了 EXTI 才发。"""

        def pump():
            level = 0
            while not self._stop.is_set():
                time.sleep(period)
                if pin in self.dev.exti:
                    level ^= 1
                    self.dev.inject_event(pin, level)

        thread = threading.Thread(target=pump, name="evt-pump", daemon=True)
        thread.start()
        self._threads.append(thread)

    def run(self) -> None:
        buffer = b""
        print("fake board listening on %s" % self.ser.port, flush=True)
        try:
            while not self._stop.is_set():
                try:
                    chunk = self.ser.read(256)
                except Exception:
                    break
                if not chunk:
                    continue

                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    text = line.decode("ascii", "replace").strip()
                    if text:
                        self.dev._handle(text)
        except KeyboardInterrupt:
            pass
        finally:
            self._stop.set()
            try:
                self.ser.close()
            except Exception:
                pass
            print("fake board stopped", flush=True)

    def stop(self) -> None:
        self._stop.set()


def main() -> int:
    parser = argparse.ArgumentParser(description="虚拟 STM32 固件（串口版）")
    parser.add_argument("port", nargs="?", default="COM2")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--event-pin", type=int, default=None,
                        help="周期性产生该 BCM 引脚的边沿事件")
    parser.add_argument("--event-period", type=float, default=0.3)
    args = parser.parse_args()

    board = SerialBoard(args.port, args.baud)
    if args.event_pin is not None:
        board.start_event_pump(args.event_pin, args.event_period)

    try:
        board.run()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
