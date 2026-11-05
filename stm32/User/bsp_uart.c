#include "bsp_uart.h"

/* ---------------- 环形接收缓冲 ---------------- */
static volatile uint8_t  s_rx[UART_RX_BUF_SIZE];
static volatile uint16_t s_head = 0;
static volatile uint16_t s_tail = 0;
static volatile uint16_t s_ovf  = 0;

/* ---------------- 初始化 ---------------- */
void uart_init(uint32_t baud)
{
    GPIO_InitTypeDef  gpio;
    USART_InitTypeDef usart;
    NVIC_InitTypeDef  nvic;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_USART1, ENABLE);

    /* PA9 = USART1_TX 复用推挽 */
    gpio.GPIO_Pin   = GPIO_Pin_9;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Mode  = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &gpio);

    /* PA10 = USART1_RX 浮空输入 */
    gpio.GPIO_Pin   = GPIO_Pin_10;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Mode  = GPIO_Mode_IN_FLOATING;
    GPIO_Init(GPIOA, &gpio);

    USART_StructInit(&usart);
    usart.USART_BaudRate            = baud;
    usart.USART_WordLength          = USART_WordLength_8b;
    usart.USART_StopBits            = USART_StopBits_1;
    usart.USART_Parity              = USART_Parity_No;
    usart.USART_HardwareFlowControl = USART_HardwareFlowControl_None;
    usart.USART_Mode                = USART_Mode_Rx | USART_Mode_Tx;
    USART_Init(USART1, &usart);

    USART_ITConfig(USART1, USART_IT_RXNE, ENABLE);

    nvic.NVIC_IRQChannel                   = USART1_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 0;   /* 串口优先级最高 */
    nvic.NVIC_IRQChannelSubPriority        = 0;
    nvic.NVIC_IRQChannelCmd                = ENABLE;
    NVIC_Init(&nvic);

    USART_Cmd(USART1, ENABLE);
}

/* ---------------- 中断：只做搬运，不做解析 ---------------- */
void USART1_IRQHandler(void)
{
    uint16_t sr = USART1->SR;
    uint16_t next;

    if (sr & USART_FLAG_RXNE)
    {
        uint8_t d = (uint8_t)USART1->DR;          /* 读 DR 清 RXNE */
        next = (uint16_t)((s_head + 1U) % UART_RX_BUF_SIZE);
        if (next != s_tail)
        {
            s_rx[s_head] = d;
            s_head = next;
        }
        else
        {
            s_ovf++;                              /* 缓冲满，丢弃 */
        }
    }
    else if (sr & USART_FLAG_ORE)
    {
        (void)USART1->DR;                         /* 读 SR + DR 清 ORE */
    }
}

/* ---------------- 收发接口 ---------------- */
uint8_t uart_poll(uint8_t *c)
{
    if (s_tail == s_head)
    {
        return 0;
    }
    *c = s_rx[s_tail];
    s_tail = (uint16_t)((s_tail + 1U) % UART_RX_BUF_SIZE);
    return 1;
}

void uart_flush_rx(void)
{
    s_tail = s_head;
}

void uart_putc(uint8_t c)
{
    uint32_t guard = 0;

    /* 万一 USART 状态异常，不能让整机卡死在这个循环里 */
    while (USART_GetFlagStatus(USART1, USART_FLAG_TXE) == RESET)
    {
        if (++guard > 500000UL)
        {
            return;
        }
    }
    USART_SendData(USART1, c);
}

void uart_puts(const char *s)
{
    if (s == 0)
    {
        return;
    }
    while (*s)
    {
        uart_putc((uint8_t)*s);
        s++;
    }
}

void uart_write(const uint8_t *buf, uint16_t n)
{
    uint16_t i;
    for (i = 0; i < n; i++)
    {
        uart_putc(buf[i]);
    }
}

uint16_t uart_rx_overflow(void)
{
    return s_ovf;
}

/* ---------------- printf 重定向 (ARMCC V5, 无 microlib) ---------------- */
#if defined(__CC_ARM)
#pragma import(__use_no_semihosting)

struct __FILE
{
    int handle;
};

FILE __stdout;

void _sys_exit(int x)
{
    x = x;
}

void _ttywrch(int ch)
{
    uart_putc((uint8_t)ch);
}

int fputc(int ch, FILE *f)
{
    (void)f;
    uart_putc((uint8_t)ch);
    return ch;
}
#endif
