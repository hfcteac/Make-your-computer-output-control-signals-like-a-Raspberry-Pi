#ifndef __RPI_PINMAP_H
#define __RPI_PINMAP_H

#include "stm32f10x.h"

/* 树莓派 40P 排针上引出的 BCM GPIO 数量：GPIO0 ~ GPIO27 */
#define RPI_PIN_COUNT   28U
#define RPI_PIN_NONE    0xFFU

#define RPI_PORT_A      0U
#define RPI_PORT_B      1U
#define RPI_PORT_C      2U

/* 通用返回码 */
#define RPI_OK           0
#define RPI_E_PIN       -1     /* 引脚编号不存在 */
#define RPI_E_ARG       -2     /* 参数错误 */
#define RPI_E_MODE      -3     /* 当前模式不允许该操作 */
#define RPI_E_BUSY      -4     /* 引脚已被其它外设占用 */
#define RPI_E_CONFLICT  -5     /* 硬件资源冲突（EXTI 线 / 定时器频率） */
#define RPI_E_NOSUPPORT -6     /* 该引脚不具备此功能 */
#define RPI_E_TIMEOUT   -7     /* 总线超时 */
#define RPI_E_NACK      -8     /* 从机无应答 */
#define RPI_E_NOMEM     -9     /* 缓冲区不足 */

/*
 * 每个 BCM 编号的静态能力描述。
 * adc 为 0xFF、tim 为 0 表示该引脚没有该功能。
 */
typedef struct
{
    uint8_t     bcm;      /* 树莓派 BCM 编号 == 数组下标 */
    uint8_t     port;     /* RPI_PORT_x */
    uint8_t     pin;      /* 0 ~ 15 */
    uint8_t     adc;      /* ADC 通道 0~9, 0xFF = 无 */
    uint8_t     tim;      /* 定时器 1~4, 0 = 无 */
    uint8_t     tim_ch;   /* 通道 1~4 */
    uint8_t     exti;     /* EXTI 线 0~15 */
    uint8_t     jtag;     /* 1 = 复位后归 JTAG，需先禁用 JTAG */
    const char *name;     /* STM32 侧引脚名，便于调试 */
} rpi_pin_t;

extern const rpi_pin_t g_rpi_pin[RPI_PIN_COUNT];

const rpi_pin_t *rpi_pin_get(uint8_t bcm);
GPIO_TypeDef    *rpi_port(uint8_t port);
uint32_t         rpi_port_clk(uint8_t port);
uint8_t          rpi_port_source(uint8_t port);
void             rpi_afio_init(void);

#endif /* __RPI_PINMAP_H */
