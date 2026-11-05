"""树莓派风格的 GPIO 高层 API。

    import rpigpio as GPIO
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(17, GPIO.OUT)
    GPIO.output(17, GPIO.HIGH)
    print(GPIO.input(17))
    GPIO.cleanup()
"""

from __future__ import annotations

import threading
import time

from . import constants as C
from ._link import Link
from ._transport import SerialTransport, find_port
from .exceptions import NotConnectedError, RPiGPIOError

__all__ = [
    "initialize", "close", "setmode", "getmode", "setwarnings",
    "setup", "output", "input", "cleanup",
    "analog_read", "analog_read_voltage",
    "add_event_detect", "remove_event_detect", "wait_for_edge",
    "event_detected", "gpio_function", "is_connected",
    "pin_cap", "board_info", "pins", "help_text", "reset", "PWM",
]

_link = None
_mode = None
_warnings = True

_states = {}        # bcm -> {"mode": IN/OUT, "pull": ...}
_event_pins = set()
_pwm_pins = set()
_lock = threading.RLock()

# 引脚状态缓存：gpio_function() 常连着调用，没必要每次都拉 28 行
_pins_cache = {"ts": 0.0, "data": []}


def _invalidate_pins_cache() -> None:
    _pins_cache["ts"] = 0.0
    _pins_cache["data"] = []


# --------------------------------------------------------------------- 连接
def initialize(port: str = None, baudrate: int = 115200,
               timeout: float = 1.0, transport=None, ping: bool = True) -> Link:
    """打开串口并连上固件。

    port 为 None 时自动找 CH340；transport 参数供单元测试注入假设备。
    """
    global _link

    with _lock:
        if _link is not None:
            return _link

        if transport is None:
            if port is None:
                port = find_port()
            transport = SerialTransport(port, baudrate=baudrate)

        link = Link(transport, timeout=timeout)

        if ping and not link.ping():
            link.close()
            raise NotConnectedError(
                "串口已打开但固件无响应，请检查：BOOT0=0、波特率 115200、"
                "板子是否已烧录固件"
            )

        _link = link
        return _link


def close() -> None:
    """关闭连接（不会复位板子）。"""
    global _link, _mode
    with _lock:
        if _link is None:
            return
        try:
            cleanup()
        except RPiGPIOError:
            pass
        _link.close()
        _link = None
        _mode = None
        _states.clear()
        _event_pins.clear()
        _pwm_pins.clear()


def _require_link() -> Link:
    if _link is None:
        raise NotConnectedError("请先调用 rpigpio.initialize(port='COMx')")
    return _link


def _cmd(text: str, timeout=None) -> str:
    return _require_link().command(text, timeout=timeout)


# --------------------------------------------------------------------- 编号
def setmode(mode: str) -> None:
    """mode = BCM（默认按 BCM 编号）或 BOARD（按 40P 物理针脚号）。"""
    global _mode
    if mode not in (C.BCM, C.BOARD):
        raise ValueError("mode 只能是 rpigpio.BCM 或 rpigpio.BOARD")
    _mode = mode


def getmode() -> str:
    return _mode


def setwarnings(flag: bool) -> None:
    global _warnings
    _warnings = bool(flag)


def _to_bcm(pin: int) -> int:
    if _mode is None:
        raise RuntimeError("请先调用 setmode(rpigpio.BCM) 或 setmode(rpigpio.BOARD)")
    if isinstance(pin, bool) or not isinstance(pin, int):
        raise TypeError("引脚号必须是整数，收到 %r" % (pin,))

    if _mode == C.BOARD:
        if pin in C.BOARD_POWER_PINS:
            raise ValueError("BOARD 针脚 %d 是电源或地，不能当 GPIO 用" % pin)
        bcm = C.BOARD_TO_BCM.get(pin)
        if bcm is None:
            raise ValueError("BOARD 针脚 %d 不在 1~40 的 GPIO 范围内" % pin)
        return bcm

    if not 0 <= pin < C.PIN_COUNT:
        raise ValueError("BCM 编号必须在 0~27，收到 %d" % pin)
    return pin


def _as_list(pin):
    if isinstance(pin, (list, tuple)):
        return list(pin)
    return [pin]


# --------------------------------------------------------------------- 数字 IO
def _setup_cmds(pin, mode, pull_up_down, initial):
    """生成配置命令与新的引脚状态，不发送。"""
    bcm = _to_bcm(pin)

    if mode == C.OUT:
        commands = ["PIN %d MODE %s" % (bcm, C._MODE_OUT)]
        if initial is not None:
            commands.append("PIN %d SET %d" % (bcm, 1 if initial else 0))
        return bcm, commands, {"mode": C.OUT, "pull": C.PUD_OFF}

    if mode == C.IN:
        fw = C._MODE_IN.get(pull_up_down)
        if fw is None:
            raise ValueError("pull_up_down 只能是 PUD_OFF / PUD_UP / PUD_DOWN")
        return bcm, ["PIN %d MODE %s" % (bcm, fw)], {"mode": C.IN,
                                                     "pull": pull_up_down}

    raise ValueError("mode 只能是 rpigpio.IN 或 rpigpio.OUT")


def setup(pin, mode, pull_up_down=C.PUD_OFF, initial=None) -> None:
    """配置引脚方向。

    mode=OUT 时可给 initial 指定上电电平；
    mode=IN  时 pull_up_down 可选 PUD_OFF / PUD_UP / PUD_DOWN。
    传列表时所有命令合并成一次串口事务，避免多次往返。
    """
    commands = []
    states = {}

    for one in _as_list(pin):
        bcm, cmds, state = _setup_cmds(one, mode, pull_up_down, initial)
        commands.extend(cmds)
        states[bcm] = state

    link = _require_link()
    if len(commands) == 1:
        link.command(commands[0])
    else:
        link.batch(commands)

    _states.update(states)
    _invalidate_pins_cache()


def output(pin, value) -> None:
    """设置电平。支持 output([17, 27], [1, 0]) 批量写法（一次事务）。"""
    pins = _as_list(pin)
    if isinstance(value, (list, tuple)):
        if len(value) != len(pins):
            raise ValueError("引脚数与电平数不一致")
        values = list(value)
    else:
        values = [value] * len(pins)

    # 先把所有引脚编号校验完，避免"改了一半才报错"
    commands = []
    for one, val in zip(pins, values):
        bcm = _to_bcm(one)
        commands.append("PIN %d SET %d" % (bcm, 1 if val else 0))

    link = _require_link()
    if len(commands) == 1:
        link.command(commands[0])
    else:
        link.batch(commands)


def input(pin) -> int:
    """读电平，返回 0 或 1。"""
    bcm = _to_bcm(pin)
    payload = _cmd("PIN %d GET" % bcm)
    return int(payload)


read = input  # RPi.GPIO 别名


def event_detected(pin) -> bool:
    """轮询式边沿检测：自上次调用以来是否发生过边沿（读后清零）。"""
    bcm = _to_bcm(pin)
    return _require_link().event_detected(bcm)


def is_connected() -> bool:
    return _link is not None


def cleanup(pin=None) -> None:
    """释放引脚：停 PWM、关 EXTI、模式复位成浮空输入。"""
    link = _link
    if link is None:
        return

    if pin is None:
        targets = sorted(_states.keys() | _event_pins | _pwm_pins)
    else:
        targets = [_to_bcm(pin)]

    for bcm in targets:
        try:
            if bcm in _event_pins:
                link.command("EXTI %d OFF" % bcm)
                link.remove_handler(bcm)
                _event_pins.discard(bcm)
            if bcm in _pwm_pins:
                link.command("PWM %d STOP" % bcm)
                _pwm_pins.discard(bcm)
            link.command("PIN %d MODE FREE" % bcm)
        except RPiGPIOError:
            pass
        _states.pop(bcm, None)

    _invalidate_pins_cache()


# --------------------------------------------------------------------- 模拟量
def analog_read(pin) -> int:
    """读一次 ADC，返回 0~4095。"""
    bcm = _to_bcm(pin)
    return int(_cmd("ADC %d" % bcm))


def analog_read_voltage(pin, vref: float = 3.3) -> float:
    """读 ADC 并换算成电压。"""
    return analog_read(pin) * vref / 4095.0


# --------------------------------------------------------------------- 板载 LED
def led(value=None) -> int:
    """板载 LED（PC13，高电平点亮）。

    value=None 读取当前状态；value=0/1 设置；返回操作后的状态。
    """
    link = _require_link()
    if value is None:
        return int(link.command("LED GET"))

    on = 1 if value else 0
    link.command("LED %d" % on)
    return on


def led_toggle() -> int:
    """翻转板载 LED，返回翻转后的状态。"""
    return int(_cmd("LED TOGGLE"))


# --------------------------------------------------------------------- PWM
class PWM(object):
    """硬件 PWM，占空比分辨率 0.1%。"""

    def __init__(self, channel, frequency: int) -> None:
        self.channel = channel
        self.frequency = int(frequency)
        self._bcm = _to_bcm(channel)
        self._duty = 0.0
        self._running = False

        if self.frequency < 1:
            raise ValueError("频率必须 >= 1Hz")

    def start(self, dutycycle: float) -> None:
        self._duty = float(dutycycle)
        self._apply()

    def ChangeDutyCycle(self, dutycycle: float) -> None:
        if not self._running:
            raise RuntimeError("PWM 还没 start()")
        self._duty = float(dutycycle)
        self._apply()

    def ChangeFrequency(self, frequency: int) -> None:
        self.frequency = int(frequency)
        if self._running:
            self._apply()

    def stop(self) -> None:
        if not self._running:
            return
        _cmd("PWM %d STOP" % self._bcm)
        _pwm_pins.discard(self._bcm)
        self._running = False
        _invalidate_pins_cache()

    def _apply(self) -> None:
        duty = max(0.0, min(100.0, self._duty))
        permille = int(round(duty * 10.0))
        _cmd("PWM %d %d %d" % (self._bcm, self.frequency, permille))
        _pwm_pins.add(self._bcm)
        self._running = True
        _invalidate_pins_cache()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()
        return False


# --------------------------------------------------------------------- 事件
def add_event_detect(pin, edge, callback=None, bouncetime=None) -> None:
    """开启边沿中断。callback 会以引脚号被调用：callback(channel)。"""
    bcm = _to_bcm(pin)
    fw = C._EDGE.get(edge)
    if fw is None:
        raise ValueError("edge 只能是 RISING / FALLING / BOTH")

    link = _require_link()
    link.command("EXTI %d %s" % (bcm, fw))
    link.add_handler(bcm, callback, bouncetime)
    _event_pins.add(bcm)
    _invalidate_pins_cache()


def remove_event_detect(pin) -> None:
    bcm = _to_bcm(pin)
    if bcm not in _event_pins:
        return
    link = _require_link()
    link.command("EXTI %d OFF" % bcm)
    link.remove_handler(bcm)
    _event_pins.discard(bcm)
    _invalidate_pins_cache()


def wait_for_edge(pin, edge, timeout=None):
    """阻塞等待一次边沿，返回引脚号；超时返回 None。"""
    bcm = _to_bcm(pin)
    fw = C._EDGE.get(edge)
    if fw is None:
        raise ValueError("edge 只能是 RISING / FALLING / BOTH")

    link = _require_link()
    temporary = bcm not in _event_pins
    if temporary:
        link.command("EXTI %d %s" % (bcm, fw))
    try:
        return bcm if link.wait_event(bcm, timeout) else None
    finally:
        if temporary:
            try:
                # 关掉中断并把引脚还原成未配置状态，否则会停在 IN
                link.batch(["EXTI %d OFF" % bcm,
                            "PIN %d MODE FREE" % bcm])
            except RPiGPIOError:
                pass


# --------------------------------------------------------------------- 查询
def pin_cap(pin) -> dict:
    """查询引脚具备的硬件能力。"""
    bcm = _to_bcm(pin)
    payload = _cmd("PIN %d CAP" % bcm)

    tokens = payload.split()
    info = {
        "bcm": bcm,
        "name": tokens[0] if tokens else "?",
        "adc": None,
        "pwm": None,
        "exti": None,
        "jtag": "jtag" in payload,
    }
    for token in tokens[1:]:
        if token.startswith("adc=ADC_IN"):
            info["adc"] = int(token[len("adc=ADC_IN"):])
        elif token.startswith("pwm="):
            info["pwm"] = token[len("pwm="):]
        elif token.startswith("exti="):
            info["exti"] = int(token[len("exti="):])
    return info


def board_info() -> dict:
    """读取固件版本、系统时钟等信息。"""
    lines = _cmd("INFO")
    info = {}
    for line in lines:
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            info[parts[0]] = parts[1]
    return info


def pins() -> list:
    """读取全部 28 个引脚当前状态。"""
    lines = _cmd("PINS")
    result = []
    for line in lines:
        parts = line.split()
        if len(parts) < 3:
            continue
        item = {
            "bcm": int(parts[0]),
            "name": parts[1],
            "mode": parts[2],
            "owner": 0,
        }
        if len(parts) > 3 and parts[3].startswith("owner="):
            item["owner"] = int(parts[3].split("=", 1)[1])
        result.append(item)
    return result


def _pin_state(bcm):
    now = time.monotonic()
    if not _pins_cache["data"] or (now - _pins_cache["ts"]) > 0.2:
        _pins_cache["data"] = pins()
        _pins_cache["ts"] = now
    for item in _pins_cache["data"]:
        if item["bcm"] == bcm:
            return item
    return None


def gpio_function(pin):
    """返回引脚当前功能：IN / OUT / HARD_PWM / I2C / SPI / unknown。"""
    bcm = _to_bcm(pin)
    item = _pin_state(bcm)
    if item is None:
        return C.MODE_UNKNOWN

    owner = item["owner"]
    if owner in (C.OWNER_I2C1, C.OWNER_I2C2):
        return C.MODE_I2C
    if owner in (C.OWNER_SPI1, C.OWNER_SPI2):
        return C.MODE_SPI

    mode = item["mode"]
    if mode in ("OUT", "OD"):
        return C.OUT
    if mode == "PWM":
        return C.MODE_HARD_PWM
    return C.IN


def help_text() -> list:
    """返回固件完整命令表。"""
    return _cmd("HELP")


def reset() -> None:
    """软复位 MCU（GPIO 全部恢复浮空输入，连接会断开）。"""
    global _link
    if _link is None:
        return
    try:
        _link.command("RESET", timeout=0.3)
    except RPiGPIOError:
        pass
    _link.close()
    _link = None
