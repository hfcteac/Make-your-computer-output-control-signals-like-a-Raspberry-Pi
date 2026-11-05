# -*- coding: utf-8 -*-
"""STM32 GPIO 调试台 —— 图形化控制 28 个引脚 / ADC / PWM / I2C / 板载 LED。

源码运行：  python gui/app.py
打包 exe ：  pyinstaller --onefile --windowed --name STM32_GPIO_调试台 gui/app.py
"""

import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

import rpigpio as GPIO                     # noqa: E402
from rpigpio._transport import list_serial_ports  # noqa: E402

APP_TITLE = "STM32 GPIO 调试台"
APP_VERSION = "1.0"

# BCM 0~27 对应的 STM32 引脚名（与固件 rpi_pinmap.c 完全一致）
PIN_NAMES = [
    "PA8", "PA11", "PA0", "PA1", "PA3", "PA12", "PA15",
    "PB15", "PB13", "PB12", "PB10", "PB14", "PB3", "PB4",
    "PA2", "PA4", "PB6", "PA6", "PA5", "PB5",
    "PB8", "PB9", "PB1", "PB0", "PB2", "PB11", "PB7", "PA7",
]

ADC_PINS = [2, 3, 4, 14, 15, 17, 18, 22, 23, 27]
PWM_PINS = [0, 1, 2, 3, 4, 14, 16, 17, 20, 21, 22, 23, 26, 27]

COLOR_HIGH = "#4caf50"
COLOR_LOW = "#bdbdbd"
COLOR_IN = "#64b5f6"
COLOR_ANALOG = "#ffb74d"
COLOR_PWM = "#ba68c8"
COLOR_BUS = "#90a4ae"
COLOR_IDLE = "#e0e0e0"
COLOR_TEXT_DARK = "#212121"


class App(tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.title("%s v%s" % (APP_TITLE, APP_VERSION))
        self.geometry("1060x740")
        self.minsize(960, 680)
        try:
            self.option_add("*Font", ("Microsoft YaHei UI", 9))
        except Exception:
            pass

        self.connected = False
        self.pin_mode = dict((i, "FREE") for i in range(28))
        self.pin_level = dict((i, 0) for i in range(28))
        self.pin_buttons = {}
        self.adc_vars = {}
        self._poll_job = None
        self._busy = False

        self.grid_rowconfigure(1, weight=3)
        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.build_toolbar()
        self.build_body()
        self.build_log()

        self.build_right()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.refresh_ports()
        self.log("就绪，选择串口后点『连接』")

    # ------------------------------------------------------------ 顶部工具栏
    def build_toolbar(self):
        bar = ttk.Frame(self, padding=(8, 8, 8, 4))
        bar.grid(row=0, column=0, sticky="ew")

        ttk.Label(bar, text="串口").pack(side="left")
        self.port_var = tk.StringVar()
        self.port_cb = ttk.Combobox(bar, textvariable=self.port_var,
                                    width=34, state="readonly")
        self.port_cb.pack(side="left", padx=(4, 4))

        ttk.Button(bar, text="刷新", width=6,
                   command=self.refresh_ports).pack(side="left")

        self.btn_conn = ttk.Button(bar, text="连接", width=8,
                                   command=self.toggle_connect)
        self.btn_conn.pack(side="left", padx=(8, 4))

        self.status_var = tk.StringVar(value="未连接")
        self.status_lbl = ttk.Label(bar, textvariable=self.status_var,
                                    foreground="#c62828")
        self.status_lbl.pack(side="left", padx=10)

        ttk.Button(bar, text="全部释放", width=10,
                   command=self.all_release).pack(side="right")
        ttk.Button(bar, text="复位 MCU", width=10,
                   command=self.reset_mcu).pack(side="right", padx=4)

    # ------------------------------------------------------------ 左：GPIO
    def build_body(self):
        body = ttk.Frame(self)
        body.grid(row=1, column=0, sticky="nsew", padx=8)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        box = ttk.LabelFrame(body, text="GPIO 控制（点击切换电平，右键改模式）",
                             padding=6)
        box.grid(row=0, column=0, sticky="nsew")

        for bcm in range(28):
            row, col = divmod(bcm, 4)
            btn = tk.Button(
                box,
                text="%2d %-5s" % (bcm, PIN_NAMES[bcm]),
                width=14, height=1,
                font=("Consolas", 10),
                relief="raised", bd=2,
                bg=COLOR_IDLE, fg=COLOR_TEXT_DARK,
                activebackground=COLOR_HIGH,
                command=lambda p=bcm: self.toggle_pin(p),
            )
            btn.grid(row=row, column=col, padx=3, pady=3, sticky="ew")
            btn.bind("<Button-3>", lambda e, p=bcm: self.pin_menu(e, p))
            self.pin_buttons[bcm] = btn
            box.grid_columnconfigure(col, weight=1)

        self.right_frame = ttk.Frame(body)
        self.right_frame.grid(row=0, column=1, sticky="ns", padx=(8, 0))

    # ------------------------------------------------------------ 底部日志
    def build_log(self):
        box = ttk.LabelFrame(self, text="日志", padding=4)
        box.grid(row=2, column=0, sticky="nsew", padx=8, pady=(6, 8))

        self.log_text = scrolledtext.ScrolledText(
            box, height=8, font=("Consolas", 9), wrap="none")
        self.log_text.pack(fill="both", expand=True)

    def log(self, msg):
        self.log_text.insert("end", "%s  %s\n" % (time.strftime("%H:%M:%S"), msg))
        self.log_text.see("end")

    # ------------------------------------------------------------ 串口
    def refresh_ports(self):
        try:
            ports = list_serial_ports()
        except Exception as exc:
            self.log("枚举串口失败：%s" % exc)
            return

        items = []
        for device, desc, is_ch34x in ports:
            items.append("%s  %s%s" % (device, desc, "  [CH340]" if is_ch34x else ""))
        self.port_cb["values"] = items
        if items and not self.port_var.get():
            for idx, (device, _d, is_ch34x) in enumerate(ports):
                if is_ch34x:
                    self.port_cb.current(idx)
                    break
            else:
                self.port_cb.current(0)
        self.log("找到 %d 个串口" % len(items))

    def current_port(self):
        text = self.port_var.get()
        if not text:
            return None
        return text.split()[0]

    def toggle_connect(self):
        if self.connected:
            self.disconnect()
        else:
            self.connect()

    def connect(self):
        port = self.current_port()
        if not port:
            messagebox.showwarning("提示", "请先选择一个串口")
            return

        self.btn_conn.config(state="disabled")
        self.status_var.set("连接中…")
        self.log("正在连接 %s" % port)

        def worker():
            try:
                GPIO.initialize(port=port, timeout=2.0)
                GPIO.setmode(GPIO.BCM)
                info = GPIO.board_info()
                self.after(0, lambda: self.on_connected(port, info))
            except Exception as exc:
                self.after(0, lambda: self.on_connect_failed(exc))

        threading.Thread(target=worker, daemon=True).start()

    def on_connected(self, port, info):
        self.connected = True
        self.btn_conn.config(state="normal", text="断开")
        self.status_var.set("已连接 %s | %s" % (port, info.get("fw", "")))
        self.status_lbl.config(foreground="#2e7d32")
        self.log("已连接：%s" % info.get("fw", "?"))
        self.refresh_status()
        self.sync_led()

    def on_connect_failed(self, exc):
        self.btn_conn.config(state="normal")
        self.status_var.set("连接失败")
        self.status_lbl.config(foreground="#c62828")
        self.log("连接失败：%s" % exc)
        messagebox.showerror("连接失败", str(exc))

    def disconnect(self):
        self.stop_poll()
        try:
            GPIO.close()
        except Exception:
            pass
        self.connected = False
        self.btn_conn.config(state="normal", text="连接")
        self.status_var.set("未连接")
        self.status_lbl.config(foreground="#c62828")
        self.log("已断开")

    # ------------------------------------------------------------ 右：功能页
    def build_right(self):
        nb = ttk.Notebook(self.right_frame, width=370)
        nb.pack(fill="both", expand=True)

        self.tab_adc = ttk.Frame(nb, padding=8)
        self.tab_pwm = ttk.Frame(nb, padding=8)
        self.tab_i2c = ttk.Frame(nb, padding=8)
        self.tab_led = ttk.Frame(nb, padding=8)
        nb.add(self.tab_adc, text=" ADC ")
        nb.add(self.tab_pwm, text=" PWM ")
        nb.add(self.tab_i2c, text=" I2C ")
        nb.add(self.tab_led, text=" 板载LED ")

        self.build_adc_tab()
        self.build_pwm_tab()
        self.build_i2c_tab()
        self.build_led_tab()

    # ---------------- ADC ----------------
    def build_adc_tab(self):
        f = self.tab_adc
        ttk.Label(f, text="12 位 ADC（0~4095，参考 3.3V）").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        for idx, bcm in enumerate(ADC_PINS):
            ttk.Label(f, text="BCM%-2d %s" % (bcm, PIN_NAMES[bcm])).grid(
                row=idx + 1, column=0, sticky="w", pady=1)
            var = tk.StringVar(value="--")
            self.adc_vars[bcm] = var
            ttk.Label(f, textvariable=var, width=16,
                      font=("Consolas", 9)).grid(row=idx + 1, column=1, sticky="w")

        ttk.Button(f, text="读取全部", command=self.read_all_adc).grid(
            row=len(ADC_PINS) + 1, column=0, columnspan=2,
            sticky="ew", pady=(10, 0))
        f.grid_columnconfigure(1, weight=1)

    def read_all_adc(self):
        if not self.require_conn():
            return
        for bcm in ADC_PINS:
            try:
                raw = GPIO.analog_read(bcm)
                self.adc_vars[bcm].set("%4d   %.2fV" % (raw, raw * 3.3 / 4095.0))
            except Exception as exc:
                self.adc_vars[bcm].set("ERR")
                self.log("ADC BCM%d 失败：%s" % (bcm, exc))
        self.log("ADC 全部读取完成")

    # ---------------- PWM ----------------
    def build_pwm_tab(self):
        f = self.tab_pwm
        self._pwm_obj = None
        self._duty_job = None

        ttk.Label(f, text="引脚（仅这些脚有硬件 PWM）").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))

        self.pwm_pin = tk.StringVar()
        cb = ttk.Combobox(
            f, textvariable=self.pwm_pin, width=14, state="readonly",
            values=["%d  %s" % (p, PIN_NAMES[p]) for p in PWM_PINS])
        cb.grid(row=1, column=0, columnspan=2, sticky="w")
        cb.current(PWM_PINS.index(17))

        ttk.Label(f, text="频率 Hz").grid(row=2, column=0, sticky="w", pady=(8, 2))
        self.pwm_freq = tk.StringVar(value="1000")
        ttk.Entry(f, textvariable=self.pwm_freq, width=12).grid(
            row=2, column=1, sticky="w", pady=(8, 2))

        ttk.Label(f, text="占空比").grid(row=3, column=0, sticky="w", pady=2)
        self.pwm_duty = tk.DoubleVar(value=50.0)
        self.pwm_scale = ttk.Scale(f, from_=0, to=100, variable=self.pwm_duty,
                                   command=self.on_duty_move)
        self.pwm_scale.grid(row=3, column=1, sticky="ew", pady=2)
        self.pwm_duty_lbl = ttk.Label(f, text="50.0%", width=7)
        self.pwm_duty_lbl.grid(row=3, column=2, padx=(4, 0))

        btns = ttk.Frame(f)
        btns.grid(row=4, column=0, columnspan=3, sticky="ew", pady=10)
        ttk.Button(btns, text="启动",
                   command=self.pwm_start).pack(side="left", expand=True, fill="x")
        ttk.Button(btns, text="停止",
                   command=self.pwm_stop).pack(side="left", expand=True,
                                               fill="x", padx=(6, 0))

        ttk.Label(f, text="同一路定时器的 4 个通道频率绑定；\n"
                          "改频率请先「停止」再重新「启动」。",
                  foreground="#757575", justify="left").grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(10, 0))
        f.grid_columnconfigure(1, weight=1)

    def on_duty_move(self, _=None):
        duty = self.pwm_duty.get()
        self.pwm_duty_lbl.config(text="%.1f%%" % duty)
        if self._pwm_obj is None or not self.connected:
            return
        if self._duty_job:
            self.after_cancel(self._duty_job)
        self._duty_job = self.after(120, lambda: self.apply_duty(duty))

    def apply_duty(self, duty):
        self._duty_job = None
        if self._pwm_obj is None:
            return
        try:
            self._pwm_obj.ChangeDutyCycle(duty)
        except Exception as exc:
            self.log("PWM 调占空比失败：%s" % exc)

    def pwm_start(self):
        if not self.require_conn():
            return
        try:
            bcm = int(self.pwm_pin.get().split()[0])
            freq = int(self.pwm_freq.get())
            duty = float(self.pwm_duty.get())
        except Exception:
            messagebox.showwarning("参数错误", "频率必须是正整数，引脚必须选一个")
            return
        try:
            if self._pwm_obj is not None:
                self._pwm_obj.stop()
                self._pwm_obj = None
            obj = GPIO.PWM(bcm, freq)
            obj.start(duty)
            self._pwm_obj = obj
            self.pin_mode[bcm] = "PWM"
            self.paint_pin(bcm)
            self.log("PWM BCM%d %dHz %.1f%% 已启动" % (bcm, freq, duty))
        except Exception as exc:
            self._pwm_obj = None
            self.log("PWM 启动失败：%s" % exc)
            messagebox.showerror("PWM 启动失败", str(exc))

    def pwm_stop(self):
        if self._pwm_obj is None:
            return
        try:
            self._pwm_obj.stop()
            self.log("PWM 已停止")
        except Exception as exc:
            self.log("PWM 停止失败：%s" % exc)
        finally:
            self._pwm_obj = None
            if self.connected:
                self.refresh_status()

    # ---------------- I2C ----------------
    def build_i2c_tab(self):
        f = self.tab_i2c

        ttk.Label(f, text="总线").grid(row=0, column=0, sticky="w", pady=2)
        self.i2c_bus = tk.StringVar(value="1")
        ttk.Combobox(f, textvariable=self.i2c_bus, values=["1", "2"],
                     width=6, state="readonly").grid(row=0, column=1, sticky="w")

        ttk.Label(f, text="速率 kHz").grid(row=1, column=0, sticky="w", pady=2)
        self.i2c_khz = tk.StringVar(value="400")
        ttk.Entry(f, textvariable=self.i2c_khz, width=8).grid(row=1, column=1, sticky="w")

        ttk.Button(f, text="扫描总线", command=self.i2c_scan).grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=8)

        self.i2c_result = tk.StringVar(value="未扫描")
        ttk.Label(f, textvariable=self.i2c_result, wraplength=330,
                  foreground="#2e7d32").grid(row=3, column=0, columnspan=2, sticky="w")

        ttk.Separator(f, orient="horizontal").grid(
            row=4, column=0, columnspan=2, sticky="ew", pady=10)

        ttk.Label(f, text="从机地址").grid(row=5, column=0, sticky="w", pady=2)
        self.i2c_addr = tk.StringVar(value="0x3C")
        ttk.Entry(f, textvariable=self.i2c_addr, width=8).grid(row=5, column=1, sticky="w")

        ttk.Label(f, text="寄存器").grid(row=6, column=0, sticky="w", pady=2)
        self.i2c_reg = tk.StringVar(value="0x00")
        ttk.Entry(f, textvariable=self.i2c_reg, width=8).grid(row=6, column=1, sticky="w")

        ttk.Label(f, text="读长度").grid(row=7, column=0, sticky="w", pady=2)
        self.i2c_len = tk.StringVar(value="1")
        ttk.Entry(f, textvariable=self.i2c_len, width=8).grid(row=7, column=1, sticky="w")

        ttk.Button(f, text="读寄存器", command=self.i2c_read).grid(
            row=8, column=0, columnspan=2, sticky="ew", pady=(8, 4))

        ttk.Label(f, text="写入值").grid(row=9, column=0, sticky="w", pady=2)
        self.i2c_val = tk.StringVar(value="0x00")
        ttk.Entry(f, textvariable=self.i2c_val, width=8).grid(row=9, column=1, sticky="w")

        ttk.Button(f, text="写寄存器", command=self.i2c_write).grid(
            row=10, column=0, columnspan=2, sticky="ew", pady=4)

        ttk.Label(f, text="需要 4.7k 上拉到 3V3，否则扫不到器件。",
                  foreground="#757575").grid(row=11, column=0, columnspan=2,
                                             sticky="w", pady=(12, 0))
        f.grid_columnconfigure(1, weight=1)

    def i2c_scan(self):
        if not self.require_conn():
            return
        try:
            bus = int(self.i2c_bus.get())
            khz = int(self.i2c_khz.get() or 100)
        except Exception:
            messagebox.showwarning("参数错误", "速率必须是整数")
            return

        self.i2c_result.set("扫描中…")
        self.log("I2C%d 扫描中…" % bus)

        def worker():
            try:
                i2c = GPIO.I2C(bus=bus, frequency=khz * 1000)
                found = i2c.scan()
                i2c.close()
                text = "无器件" if not found else "  ".join("0x%02X" % a for a in found)
                self.after(0, lambda: self.i2c_result.set(text))
                self.after(0, lambda: self.log("I2C%d 扫描结果：%s" % (bus, text)))
            except Exception as exc:
                self.after(0, lambda: self.i2c_result.set("扫描失败"))
                self.after(0, lambda: self.log("I2C 扫描失败：%s" % exc))

        threading.Thread(target=worker, daemon=True).start()

    def i2c_read(self):
        if not self.require_conn():
            return
        try:
            bus = int(self.i2c_bus.get())
            addr = int(self.i2c_addr.get(), 0)
            reg = int(self.i2c_reg.get(), 0)
            length = int(self.i2c_len.get())
            i2c = GPIO.I2C(bus=bus, frequency=400000)
            data = i2c.read_i2c_block_data(addr, reg, length)
            i2c.close()
            text = " ".join("0x%02X" % b for b in data)
            self.log("I2C 读 0x%02X[0x%02X+%d] = %s" % (addr, reg, length, text))
            messagebox.showinfo("I2C 读取结果", text)
        except Exception as exc:
            self.log("I2C 读失败：%s" % exc)
            messagebox.showerror("I2C 读失败", str(exc))

    def i2c_write(self):
        if not self.require_conn():
            return
        try:
            bus = int(self.i2c_bus.get())
            addr = int(self.i2c_addr.get(), 0)
            reg = int(self.i2c_reg.get(), 0)
            value = int(self.i2c_val.get(), 0)
            i2c = GPIO.I2C(bus=bus, frequency=400000)
            i2c.write_byte_data(addr, reg, value)
            i2c.close()
            self.log("I2C 写 0x%02X[0x%02X] = 0x%02X" % (addr, reg, value))
        except Exception as exc:
            self.log("I2C 写失败：%s" % exc)
            messagebox.showerror("I2C 写失败", str(exc))

    # ---------------- 板载 LED ----------------
    def build_led_tab(self):
        f = self.tab_led
        ttk.Label(f, text="板载 LED = PC13（高电平点亮）",
                  font=("Microsoft YaHei UI", 11, "bold")).pack(pady=(16, 20))

        self.led_var = tk.BooleanVar(value=False)
        self.led_check = tk.Checkbutton(
            f, text="点亮 LED", variable=self.led_var,
            command=self.on_led_toggle,
            font=("Microsoft YaHei UI", 11), padx=16, pady=8)
        self.led_check.pack()

        ttk.Button(f, text="翻转一次", command=self.led_toggle).pack(
            pady=10, fill="x")

        ttk.Label(f, text="PC13 的驱动能力很弱（数据手册限 3mA、2MHz），\n"
                          "灯偏暗属于正常现象；要更亮需外加三极管。",
                  foreground="#757575", justify="left").pack(anchor="w", pady=(24, 0))

    def sync_led(self):
        try:
            self.led_var.set(bool(GPIO.led()))
        except Exception:
            pass

    def on_led_toggle(self):
        if not self.require_conn():
            self.led_var.set(not self.led_var.get())
            return
        try:
            GPIO.led(1 if self.led_var.get() else 0)
            self.log("板载 LED %s" % ("点亮" if self.led_var.get() else "熄灭"))
        except Exception as exc:
            self.log("LED 操作失败：%s" % exc)

    def led_toggle(self):
        if not self.require_conn():
            return
        try:
            state = GPIO.led_toggle()
            self.led_var.set(bool(state))
            self.log("板载 LED 翻转 -> %d" % state)
        except Exception as exc:
            self.log("LED 翻转失败：%s" % exc)

    # ---------------- 引脚操作 ----------------
    def toggle_pin(self, bcm):
        if not self.require_conn():
            return
        level = 0 if self.pin_level.get(bcm) else 1
        try:
            GPIO.setup(bcm, GPIO.OUT)
            GPIO.output(bcm, level)
            self.pin_mode[bcm] = "OUT"
            self.pin_level[bcm] = level
            self.paint_pin(bcm)
            self.log("BCM%d %s -> %d" % (bcm, PIN_NAMES[bcm], level))
        except Exception as exc:
            self.log("BCM%d 操作失败：%s" % (bcm, exc))

    def set_pin(self, bcm, mode, level=0):
        if not self.require_conn():
            return
        try:
            if mode == "OUT":
                GPIO.setup(bcm, GPIO.OUT)
                GPIO.output(bcm, level)
                self.pin_level[bcm] = level
            elif mode == "PU":
                GPIO.setup(bcm, GPIO.IN, pull_up_down=GPIO.PUD_UP)
            elif mode == "PD":
                GPIO.setup(bcm, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)
            elif mode == "AIN":
                from rpigpio.gpio import _cmd
                _cmd("PIN %d MODE AIN" % bcm)
            elif mode == "FREE":
                GPIO.cleanup(bcm)
            else:
                GPIO.setup(bcm, GPIO.IN)
            self.pin_mode[bcm] = mode
            if mode not in ("OUT",):
                self.pin_level[bcm] = 0
            self.paint_pin(bcm)
            self.log("BCM%d %s -> %s" % (bcm, PIN_NAMES[bcm], mode))
        except Exception as exc:
            self.log("BCM%d 设置 %s 失败：%s" % (bcm, mode, exc))

    def read_pin(self, bcm):
        if not self.require_conn():
            return
        try:
            level = GPIO.input(bcm)
            self.pin_level[bcm] = level
            self.paint_pin(bcm)
            self.log("BCM%d %s 读回 %d" % (bcm, PIN_NAMES[bcm], level))
        except Exception as exc:
            self.log("BCM%d 读失败：%s" % (bcm, exc))

    def release_pin(self, bcm):
        if not self.require_conn():
            return
        try:
            GPIO.cleanup(bcm)
            self.pin_mode[bcm] = "FREE"
            self.pin_level[bcm] = 0
            self.paint_pin(bcm)
            self.log("BCM%d 已释放" % bcm)
        except Exception as exc:
            self.log("BCM%d 释放失败：%s" % (bcm, exc))

    def pin_menu(self, event, bcm):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="输出 HIGH",
                         command=lambda: self.set_pin(bcm, "OUT", 1))
        menu.add_command(label="输出 LOW",
                         command=lambda: self.set_pin(bcm, "OUT", 0))
        menu.add_separator()
        menu.add_command(label="输入（浮空）", command=lambda: self.set_pin(bcm, "IN"))
        menu.add_command(label="输入 + 上拉", command=lambda: self.set_pin(bcm, "PU"))
        menu.add_command(label="输入 + 下拉", command=lambda: self.set_pin(bcm, "PD"))
        menu.add_command(label="模拟输入 AIN", command=lambda: self.set_pin(bcm, "AIN"))
        menu.add_separator()
        menu.add_command(label="读一次电平", command=lambda: self.read_pin(bcm))
        menu.add_command(label="释放引脚", command=lambda: self.release_pin(bcm))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def paint_pin(self, bcm):
        mode = self.pin_mode.get(bcm, "FREE")
        level = self.pin_level.get(bcm, 0)
        btn = self.pin_buttons[bcm]

        if mode in ("OUT", "OD"):
            color = COLOR_HIGH if level else COLOR_LOW
            mark = "H" if level else "L"
        elif mode == "PWM":
            color, mark = COLOR_PWM, "P"
        elif mode in ("BUS",):
            color, mark = COLOR_BUS, "B"
        elif mode == "AIN":
            color, mark = COLOR_ANALOG, "A"
        elif mode in ("IN", "PU", "PD", "EXTI"):
            color, mark = COLOR_IN, "I"
        else:
            color, mark = COLOR_IDLE, "-"

        btn.config(bg=color, text="%2d %-5s %s" % (bcm, PIN_NAMES[bcm], mark))

    # ---------------- 状态刷新 ----------------
    def refresh_status(self):
        self._poll_job = None
        if not self.connected:
            return
        try:
            for item in GPIO.pins():
                bcm = item["bcm"]
                mode = "BUS" if item["owner"] else item["mode"]
                if self.pin_mode.get(bcm) != mode:
                    self.pin_mode[bcm] = mode
                self.paint_pin(bcm)
        except Exception as exc:
            self.log("刷新状态失败：%s" % exc)
            return
        self._poll_job = self.after(1500, self.refresh_status)

    def stop_poll(self):
        if self._poll_job:
            try:
                self.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None

    def require_conn(self):
        if not self.connected:
            messagebox.showwarning("提示", "请先连接板子")
            return False
        return True

    # ---------------- 全局操作 ----------------
    def all_release(self):
        if not self.connected:
            return
        try:
            GPIO.cleanup()
            for bcm in range(28):
                self.pin_mode[bcm] = "FREE"
                self.pin_level[bcm] = 0
                self.paint_pin(bcm)
            self._pwm_obj = None
            self.log("已释放全部引脚")
        except Exception as exc:
            self.log("释放失败：%s" % exc)

    def reset_mcu(self):
        if not self.connected:
            return
        if not messagebox.askyesno("确认", "复位 MCU 会断开连接，确定继续？"):
            return
        self.stop_poll()
        try:
            GPIO.reset()
        except Exception:
            pass
        self.connected = False
        self.btn_conn.config(state="normal", text="连接")
        self.status_var.set("MCU 已复位，请重新连接")
        self.status_lbl.config(foreground="#c62828")
        self._pwm_obj = None
        self.log("MCU 已复位")

    def on_close(self):
        self.stop_poll()
        try:
            GPIO.close()
        except Exception:
            pass
        self.destroy()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
