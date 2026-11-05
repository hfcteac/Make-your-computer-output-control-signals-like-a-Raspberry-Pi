# Make your computer output control signals like a Raspberry Pi

让你的电脑像树莓派一样输出控制信号：一块 STM32F103C8T6 扩展板插在 USB 上，
上位机用 `import RPi.GPIO as GPIO` 的写法控制它，引脚编号就是树莓派的 BCM 编号（0~27）。

```
Windows PC (Python / GUI) ──USB── CH340 ──UART── STM32F103C8T6 ── 28 个 GPIO
```

**定性：这是"PC 远程控制 28 个引脚"，不是"树莓派替代品"。**
API 名字对得上、常规用法能跑，但精密时序类需求绕不过串口延迟。

---

## 能做什么

| 功能 | 说明 |
|---|---|
| 28 路数字 IO | 全部可用，支持内部上拉/下拉、批量读写 |
| 12 位 ADC | 10 路（PA0~PA7、PB0/PB1），返回 0~4095 或直接电压 |
| 硬件 PWM | 14 路，占空比分辨率 0.1% |
| 边沿中断 | 12 条 EXTI 线，回调/阻塞等待两种用法 |
| I2C 主机 | 2 路（BCM16/26、BCM10/25），含 `scan()` |
| SPI 主机 | 2 路（15/17/18/27、7/8/9/11），自动片选 |
| 板载 LED | PC13 |

附带一个单文件图形化调试台（exe），可点按钮切电平、看 ADC、调 PWM、扫 I2C。

## 做不到什么

| 做不到 | 原因 |
|---|---|
| GPIO12/13/18/19 输出 PWM | 这四个脚在 F103 上没有硬件 PWM，板子已量产，改不了 |
| WS2812 / SK6812 灯带 | 需要 800kHz 精确时序 |
| DHT11 / DHT22 温湿度 | 需要微秒级位操作 |
| 软件串口 / 软件 I2C / 1-Wire | 靠 PC 端 bit-bang 不可能 |
| I2S / PCM / 音频 | 芯片没有该外设 |
| 高速方波 / 精确测转速 | 串口一次往返约 1.7ms，PC 侧上限约 50Hz |

其他硬约束：

- 同一路定时器的 4 个通道共用频率，不能设不同频率
- EXTI 按引脚号分两两互斥（如 `2/23`、`17/16`），独占的只有 BCM8/10/11/21
- 整板只能当 3.3V 用，PA0~PA7、PB0/PB1 不是 5V 容忍
- 单脚最大 20mA，推荐 8mA 以内

---

## 快速开始

**1. 烧固件**：Keil 打开 `stm32/Project.uvprojx` 编译，用 ST-Link 下载；
或 `BOOT0=1` 上电后用 FlyMcu 通过串口烧 `Objects/Project.hex`，烧完 `BOOT0=0` 复位。

**2. 装库（Windows 可选）**：Windows 不装 pyserial 也能用，库会自动切到内置 Win32 后端；Linux/macOS 需 `pip install pyserial`。

**3. 写代码**：

```python
import RPi.GPIO as GPIO

GPIO.setmode(GPIO.BCM)      # 自动连串口
GPIO.setup(17, GPIO.OUT)
GPIO.output(17, GPIO.HIGH)
print(GPIO.input(17))
GPIO.cleanup()
```

详细 API、完整引脚表、CLI 工具、常见问题见 **[pc/使用说明.md](pc/使用说明.md)**；
从零到跑通的开发过程和踩过的坑见 **[开发记录.md](开发记录.md)**。

## 目录

```
├── stm32/          固件工程（Keil MDK + 标准外设库）
├── pc/             上位机：rpigpio 库、RPi.GPIO 兼容垫片、GUI、示例、测试
├── 引脚定义.xlsx    STM32 48 脚 → 树莓派 BCM 完整映射表
└── 开发记录.md      开发过程与调试记录
```

## 许可

见 [LICENSE](LICENSE)。
