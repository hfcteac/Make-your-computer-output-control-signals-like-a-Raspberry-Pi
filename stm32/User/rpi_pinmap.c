#include "rpi_pinmap.h"

/*
 * 树莓派 40P 排针 BCM 编号 与 STM32F103C8T6 引脚 的固定映射表。
 * 由《引脚定义.xlsx》整理而来，一个 GPIO 都不缺（0~27 共 28 个）。
 *
 *   adc : ADC1 通道号，0xFF 表示该脚无模拟输入能力
 *   tim : 硬件 PWM 用的定时器编号，0 表示无
 *   jtag: 1 表示复位后归 JTAG 所有，必须先关 JTAG 才能当 IO
 */
const rpi_pin_t g_rpi_pin[RPI_PIN_COUNT] =
{
/*  bcm  port        pin  adc    tim  ch  exti  jtag  name    */
    {  0,  RPI_PORT_A,  8, 0xFF,   1,  1,    8,   0,  "PA8"  },
    {  1,  RPI_PORT_A, 11, 0xFF,   1,  4,   11,   0,  "PA11" },
    {  2,  RPI_PORT_A,  0,    0,   2,  1,    0,   0,  "PA0"  },
    {  3,  RPI_PORT_A,  1,    1,   2,  2,    1,   0,  "PA1"  },
    {  4,  RPI_PORT_A,  3,    3,   2,  4,    3,   0,  "PA3"  },
    {  5,  RPI_PORT_A, 12, 0xFF,   0,  0,   12,   0,  "PA12" },
    {  6,  RPI_PORT_A, 15, 0xFF,   0,  0,   15,   1,  "PA15" },
    {  7,  RPI_PORT_B, 15, 0xFF,   0,  0,   15,   0,  "PB15" },
    {  8,  RPI_PORT_B, 13, 0xFF,   0,  0,   13,   0,  "PB13" },
    {  9,  RPI_PORT_B, 12, 0xFF,   0,  0,   12,   0,  "PB12" },
    { 10,  RPI_PORT_B, 10, 0xFF,   0,  0,   10,   0,  "PB10" },
    { 11,  RPI_PORT_B, 14, 0xFF,   0,  0,   14,   0,  "PB14" },
    { 12,  RPI_PORT_B,  3, 0xFF,   0,  0,    3,   1,  "PB3"  },
    { 13,  RPI_PORT_B,  4, 0xFF,   0,  0,    4,   1,  "PB4"  },
    { 14,  RPI_PORT_A,  2,    2,   2,  3,    2,   0,  "PA2"  },
    { 15,  RPI_PORT_A,  4,    4,   0,  0,    4,   0,  "PA4"  },
    { 16,  RPI_PORT_B,  6, 0xFF,   4,  1,    6,   0,  "PB6"  },
    { 17,  RPI_PORT_A,  6,    6,   3,  1,    6,   0,  "PA6"  },
    { 18,  RPI_PORT_A,  5,    5,   0,  0,    5,   0,  "PA5"  },
    { 19,  RPI_PORT_B,  5, 0xFF,   0,  0,    5,   0,  "PB5"  },
    { 20,  RPI_PORT_B,  8, 0xFF,   4,  3,    8,   0,  "PB8"  },
    { 21,  RPI_PORT_B,  9, 0xFF,   4,  4,    9,   0,  "PB9"  },
    { 22,  RPI_PORT_B,  1,    9,   3,  4,    1,   0,  "PB1"  },
    { 23,  RPI_PORT_B,  0,    8,   3,  3,    0,   0,  "PB0"  },
    { 24,  RPI_PORT_B,  2, 0xFF,   0,  0,    2,   0,  "PB2"  },
    { 25,  RPI_PORT_B, 11, 0xFF,   0,  0,   11,   0,  "PB11" },
    { 26,  RPI_PORT_B,  7, 0xFF,   4,  2,    7,   0,  "PB7"  },
    { 27,  RPI_PORT_A,  7,    7,   3,  2,    7,   0,  "PA7"  },
};

const rpi_pin_t *rpi_pin_get(uint8_t bcm)
{
    if (bcm >= RPI_PIN_COUNT)
    {
        return 0;
    }
    return &g_rpi_pin[bcm];
}

GPIO_TypeDef *rpi_port(uint8_t port)
{
    switch (port)
    {
    case RPI_PORT_A: return GPIOA;
    case RPI_PORT_B: return GPIOB;
    case RPI_PORT_C: return GPIOC;
    default:         return 0;
    }
}

uint32_t rpi_port_clk(uint8_t port)
{
    switch (port)
    {
    case RPI_PORT_A: return RCC_APB2Periph_GPIOA;
    case RPI_PORT_B: return RCC_APB2Periph_GPIOB;
    case RPI_PORT_C: return RCC_APB2Periph_GPIOC;
    default:         return 0;
    }
}

uint8_t rpi_port_source(uint8_t port)
{
    switch (port)
    {
    case RPI_PORT_A: return GPIO_PortSourceGPIOA;
    case RPI_PORT_B: return GPIO_PortSourceGPIOB;
    case RPI_PORT_C: return GPIO_PortSourceGPIOC;
    default:         return GPIO_PortSourceGPIOA;
    }
}

/*
 * 全局 AFIO 配置：
 *  1) 打开 GPIOA / GPIOB / GPIOC 与 AFIO 时钟
 *  2) 关闭 JTAG、保留 SWD —— 这是 PA15/PB3/PB4 (BCM6/12/13) 能当 IO 的前提
 *  3) 把 28 个引脚全部复位成浮空输入
 */
void rpi_afio_init(void)
{
    uint8_t       i;
    GPIO_InitTypeDef gpio;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_AFIO |
                           RCC_APB2Periph_GPIOA |
                           RCC_APB2Periph_GPIOB |
                           RCC_APB2Periph_GPIOC, ENABLE);

    GPIO_PinRemapConfig(GPIO_Remap_SWJ_JTAGDisable, ENABLE);

    gpio.GPIO_Speed = GPIO_Speed_2MHz;
    gpio.GPIO_Mode  = GPIO_Mode_IN_FLOATING;

    for (i = 0; i < RPI_PIN_COUNT; i++)
    {
        gpio.GPIO_Pin = (uint16_t)(1U << g_rpi_pin[i].pin);
        GPIO_Init(rpi_port(g_rpi_pin[i].port), &gpio);
    }
}
