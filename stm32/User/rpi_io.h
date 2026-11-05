#ifndef __RPI_IO_H
#define __RPI_IO_H

#include "stm32f10x.h"
#include "rpi_pinmap.h"

/* 引脚当前工作模式 */
typedef enum
{
    RPI_MODE_FREE = 0,   /* 浮空输入（复位态） */
    RPI_MODE_OUT,        /* 推挽输出 */
    RPI_MODE_OD,         /* 开漏输出 */
    RPI_MODE_IN,         /* 浮空输入 */
    RPI_MODE_PU,         /* 上拉输入 */
    RPI_MODE_PD,         /* 下拉输入 */
    RPI_MODE_AIN,        /* 模拟输入 */
    RPI_MODE_PWM,        /* 硬件 PWM 输出 */
    RPI_MODE_EXTI,       /* 边沿中断输入 */
    RPI_MODE_BUS         /* 被 I2C / SPI 占用 */
} rpi_mode_t;

/* 外设占用者 */
#define RPI_OWNER_NONE  0U
#define RPI_OWNER_I2C1  1U
#define RPI_OWNER_I2C2  2U
#define RPI_OWNER_SPI1  3U
#define RPI_OWNER_SPI2  4U

/* EXTI 触发边沿 */
#define RPI_EDGE_NONE   0U
#define RPI_EDGE_RISE   1U
#define RPI_EDGE_FALL   2U
#define RPI_EDGE_BOTH   3U

void       rpi_io_init(void);

int        rpi_set_mode(uint8_t bcm, rpi_mode_t mode);
int        rpi_write(uint8_t bcm, uint8_t level);
int        rpi_read(uint8_t bcm, uint8_t *level);
int        rpi_toggle(uint8_t bcm);

int        rpi_adc_read(uint8_t bcm, uint16_t *val);

int        rpi_pwm_set(uint8_t bcm, uint32_t freq, uint16_t duty_permille);
int        rpi_pwm_stop(uint8_t bcm);

int        rpi_exti_set(uint8_t bcm, uint8_t edge);
uint8_t    rpi_exti_owner(uint8_t line);

rpi_mode_t rpi_get_mode(uint8_t bcm);
uint8_t    rpi_get_owner(uint8_t bcm);
const char *rpi_mode_name(rpi_mode_t mode);

int        rpi_bus_claim(uint8_t bcm, uint8_t owner);
void       rpi_bus_release(uint8_t owner);
int        rpi_bus_claim_all(const uint8_t *bcm, uint8_t n, uint8_t owner);

uint8_t    rpi_event_pop(uint8_t *bcm, uint8_t *level);
uint16_t   rpi_event_dropped(void);

/* 板载 LED：PC13，高电平点亮 */
void       rpi_led_init(void);
void       rpi_led_set(uint8_t on);
uint8_t    rpi_led_get(void);
uint8_t    rpi_led_toggle(void);

#endif /* __RPI_IO_H */
