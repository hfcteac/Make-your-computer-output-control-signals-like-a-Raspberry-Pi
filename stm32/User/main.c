/**
  ******************************************************************************
  * @file    main.c
  * @brief   树莓派 GPIO 模拟器 —— STM32F103C8T6 + CH340 串口命令行
  *
  *   上位机 --USB--> CH340 --> USART1(PA9/PA10) --> 本固件 --> 28 个 GPIO
  *
  *   引脚编号完全采用树莓派 BCM 编号 (GPIO0 ~ GPIO27)，
  *   映射关系见 rpi_pinmap.c 与《引脚定义.xlsx》。
  ******************************************************************************
  */

#include "stm32f10x.h"
#include "bsp_uart.h"
#include "rpi_pinmap.h"
#include "rpi_io.h"
#include "rpi_bus.h"
#include "rpi_shell.h"

int main(void)
{
    static char line[SHELL_LINE_MAX];
    uint8_t     len = 0;
    uint8_t     c;
    uint8_t     bcm;
    uint8_t     lv;

    NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2);

    uart_init(UART_DEFAULT_BAUD);
    rpi_io_init();
    rpi_bus_init();

    shell_banner();

    while (1)
    {
        /* 串口命令行：按行收，回车或换行触发解析 */
        while (uart_poll(&c))
        {
            if (c == '\r' || c == '\n')
            {
                if (len > 0U)
                {
                    line[len] = 0;
                    shell_exec(line);
                    len = 0;
                }
            }
            else if (c == 0x08U || c == 0x7FU)
            {
                if (len > 0U)
                {
                    len--;
                }
            }
            else if (len < (SHELL_LINE_MAX - 1U))
            {
                line[len] = (char)c;
                len++;
            }
        }

        /* 把 EXTI 中断里捕获的边沿事件上报给上位机 */
        while (rpi_event_pop(&bcm, &lv))
        {
            printf("EVT %u %u\r\n", (unsigned int)bcm, (unsigned int)lv);
        }
    }
}
