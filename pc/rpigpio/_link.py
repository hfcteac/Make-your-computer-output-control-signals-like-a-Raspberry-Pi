"""行协议客户端：命令-响应事务 + 异步 EVT 事件分发。

协议约定（与固件一致）：

    OK              -> 成功，无返回内容
    OK <payload>    -> 成功，带单行结果
    OK+ ... END     -> 成功，多行结果（HELP / INFO / PINS）
    ERR <CODE>      -> 失败
    EVT <bcm> <lv>  -> 异步边沿事件（不属于任何命令的响应）
"""

from __future__ import annotations

import queue
import threading
import time

from .exceptions import (
    LinkTimeoutError,
    ProtocolError,
    make_error,
)

MULTILINE_MARK = "OK+"
MULTILINE_END = "END"


class Link(object):
    """一条到固件的双向命令通道。线程安全。"""

    def __init__(self, transport, timeout: float = 1.0) -> None:
        self._transport = transport
        self._timeout = timeout

        self._cmd_lock = threading.RLock()
        self._cond = threading.Condition()
        self._responses = []

        self._event_queue = queue.Queue()
        self._handlers = {}
        self._hlock = threading.Lock()

        self._waiters = {}
        self._wlock = threading.Lock()

        # event_detected() 用的"自上次查询以来是否发生过边沿"标志
        self._detected = {}
        self._elock = threading.Lock()

        self._stop = threading.Event()
        self._reader = threading.Thread(
            target=self._reader_loop, name="rpigpio-reader", daemon=True
        )
        self._dispatcher = threading.Thread(
            target=self._dispatch_loop, name="rpigpio-events", daemon=True
        )
        self._reader.start()
        self._dispatcher.start()

        # 丢掉上电 banner 之类的杂散输出
        time.sleep(0.15)
        self.flush()

    # ------------------------------------------------------------------ 内部
    def _reader_loop(self) -> None:
        while not self._stop.is_set():
            try:
                raw = self._transport.readline(0.05)
            except Exception:
                break
            if not raw:
                continue

            text = raw.decode("utf-8", "replace").strip()
            if not text:
                continue

            if text.startswith("EVT "):
                parts = text.split()
                if len(parts) >= 3:
                    try:
                        bcm = int(parts[1])
                        level = int(parts[2])
                    except ValueError:
                        continue
                    self._event_queue.put((bcm, level, time.monotonic()))
                continue

            with self._cond:
                self._responses.append(text)
                self._cond.notify_all()

    def _dispatch_loop(self) -> None:
        while not self._stop.is_set():
            try:
                bcm, _level, ts = self._event_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            with self._hlock:
                handler = self._handlers.get(bcm)

            if handler is not None:
                bouncetime = handler.get("bouncetime")
                if bouncetime:
                    last = handler.get("last", 0.0)
                    if last and (ts - last) * 1000.0 < bouncetime:
                        handler["last"] = ts
                        continue
                    handler["last"] = ts

            with self._elock:
                self._detected[bcm] = True

            with self._wlock:
                waiter = self._waiters.get(bcm)
            if waiter is not None:
                waiter.set()

            if handler is not None:
                callback = handler.get("callback")
                if callback is not None:
                    try:
                        callback(bcm)
                    except Exception:
                        # 用户回调抛异常不能把分发线程打死
                        pass

    def _next_line(self, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        with self._cond:
            while not self._responses:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise LinkTimeoutError(
                        "等待固件回复超时（%.2fs）" % timeout
                    )
                self._cond.wait(remaining)
            return self._responses.pop(0)

    # ------------------------------------------------------------------ 公开
    def flush(self) -> None:
        """清空尚未取走的响应行。"""
        with self._cond:
            self._responses.clear()

    def command(self, text: str, timeout=None):
        """发送一条命令。

        返回：
            单行 OK        -> ""
            单行 OK <p>    -> "<p>"
            OK+ ... END    -> list[str]（不含 OK+ 与 END 本身）
        """
        if timeout is None:
            timeout = self._timeout

        payload = (text.strip() + "\r\n").encode("ascii", "replace")

        with self._cmd_lock:
            self.flush()
            try:
                self._transport.write(payload)
            except Exception as exc:
                raise ProtocolError("串口写入失败: %s" % exc)

            first = self._next_line(timeout)

            if first == "OK":
                return ""
            if first.startswith("OK "):
                return first[3:].strip()
            if first == MULTILINE_MARK:
                lines = []
                while True:
                    line = self._next_line(timeout)
                    if line == MULTILINE_END:
                        return lines
                    lines.append(line)
            if first.startswith("ERR"):
                parts = first.split(None, 1)
                code = parts[1].strip() if len(parts) > 1 else "FAIL"
                raise make_error(code, text)

            raise ProtocolError("无法解析的回复: %r" % first)

    def batch(self, commands, timeout=None):
        """一次写入多条命令，按顺序收集回复。

        串口单次往返有固定延迟（USB 串口通常 1~20ms），
        把"一次设置多个引脚"合并成一次事务能省掉绝大部分延迟。
        返回与 commands 等长的 payload 列表。
        """
        if timeout is None:
            timeout = self._timeout
        commands = [c.strip() for c in commands if c.strip()]
        if not commands:
            return []

        payload = "".join(c + "\r\n" for c in commands).encode(
            "ascii", "replace")

        with self._cmd_lock:
            self.flush()
            try:
                self._transport.write(payload)
            except Exception as exc:
                raise ProtocolError("串口写入失败: %s" % exc)

            results = []
            for cmd in commands:
                first = self._next_line(timeout)
                if first == "OK":
                    results.append("")
                elif first.startswith("OK "):
                    results.append(first[3:].strip())
                elif first.startswith("ERR"):
                    parts = first.split(None, 1)
                    code = parts[1].strip() if len(parts) > 1 else "FAIL"
                    raise make_error(code, cmd)
                else:
                    raise ProtocolError("批量回复异常: %r" % first)
            return results

    def wait_event(self, bcm: int, timeout=None) -> bool:
        """阻塞等待某引脚的下一次边沿事件。返回是否等到。"""
        waiter = threading.Event()
        with self._wlock:
            self._waiters[bcm] = waiter
        try:
            return waiter.wait(timeout)
        finally:
            with self._wlock:
                if self._waiters.get(bcm) is waiter:
                    del self._waiters[bcm]

    def event_detected(self, bcm: int) -> bool:
        """自上次调用以来是否检测到过边沿（读后清零）。"""
        with self._elock:
            return bool(self._detected.pop(bcm, False))

    def add_handler(self, bcm: int, callback=None, bouncetime=None) -> None:
        with self._hlock:
            self._handlers[bcm] = {
                "callback": callback,
                "bouncetime": bouncetime,
                "last": 0.0,
            }

    def remove_handler(self, bcm: int) -> None:
        with self._hlock:
            self._handlers.pop(bcm, None)

    def has_handler(self, bcm: int) -> bool:
        with self._hlock:
            return bcm in self._handlers

    def ping(self, timeout: float = 1.5) -> bool:
        # 第一次可能撞上板子刚上电的 banner，重试一次更稳
        for _ in range(2):
            try:
                self.command("INFO", timeout=timeout)
                return True
            except Exception:
                continue
        return False

    def close(self) -> None:
        self._stop.set()
        try:
            self._transport.close()
        except Exception:
            pass
        for thread in (self._reader, self._dispatcher):
            if thread.is_alive():
                thread.join(timeout=0.5)

    @property
    def is_open(self) -> bool:
        return not self._stop.is_set()
