#ifndef __BSP_UART_H
#define __BSP_UART_H

#include "stm32f10x.h"
#include <stdio.h>

/* USART1: PA9 = TX, PA10 = RX, 接板载 CH340 */
#define UART_DEFAULT_BAUD   115200U
#define UART_RX_BUF_SIZE    512U

void    uart_init(uint32_t baud);
uint8_t uart_poll(uint8_t *c);
void    uart_putc(uint8_t c);
void    uart_puts(const char *s);
void    uart_write(const uint8_t *buf, uint16_t n);
void    uart_flush_rx(void);
uint16_t uart_rx_overflow(void);

#endif /* __BSP_UART_H */
