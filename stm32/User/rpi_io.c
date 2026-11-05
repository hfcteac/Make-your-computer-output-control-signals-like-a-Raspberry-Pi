#include "rpi_io.h"

/* ---------------- 运行时状态 ---------------- */
static uint8_t  s_mode[RPI_PIN_COUNT];
static uint8_t  s_owner[RPI_PIN_COUNT];

/* 每个定时器：已占用的通道位掩码(bit0=CH1)、当前频率、当前 ARR */
static uint8_t  s_pwm_mask[5];
static uint32_t s_pwm_freq[5];
static uint16_t s_pwm_arr[5];

/* EXTI 线占用表：索引=线号，值=BCM 编号 */
static uint8_t  s_exti_bcm[16];

static uint8_t  s_adc_ready = 0;

/* 事件队列（中断里 push，主循环 pop） */
#define EVT_Q_SIZE 48U
static volatile uint8_t  s_evt_pin[EVT_Q_SIZE];
static volatile uint8_t  s_evt_lv[EVT_Q_SIZE];
static volatile uint8_t  s_evt_head = 0;
static volatile uint8_t  s_evt_tail = 0;
static volatile uint16_t s_evt_drop = 0;

/* APB 预分频查表：CFGR 中 PPRE 位域的 8 种取值 */
static const uint8_t s_ppre[8] = { 1, 1, 1, 1, 2, 4, 8, 16 };

/* ---------------- 基础工具 ---------------- */
static TIM_TypeDef *tim_of(uint8_t t)
{
    switch (t)
    {
    case 1: return TIM1;
    case 2: return TIM2;
    case 3: return TIM3;
    case 4: return TIM4;
    default: return 0;
    }
}

static void tim_clock(uint8_t t, FunctionalState st)
{
    switch (t)
    {
    case 1: RCC_APB2PeriphClockCmd(RCC_APB2Periph_TIM1, st); break;
    case 2: RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2, st); break;
    case 3: RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, st); break;
    case 4: RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM4, st); break;
    default: break;
    }
}

/* 定时器实际输入时钟。APB 分频不为 1 时，定时器时钟 = APB 时钟 x2 */
static uint32_t tim_clk_hz(uint8_t t)
{
    uint8_t  d;
    uint32_t clk;

    if (t == 1)
    {
        d = s_ppre[(RCC->CFGR >> 11) & 0x07U];      /* PPRE2 */
    }
    else
    {
        d = s_ppre[(RCC->CFGR >> 8) & 0x07U];       /* PPRE1 */
    }

    clk = SystemCoreClock / d;
    if (d != 1)
    {
        clk *= 2;
    }
    return clk;
}

static void gpio_apply(const rpi_pin_t *p, GPIOMode_TypeDef mode)
{
    GPIO_InitTypeDef g;

    RCC_APB2PeriphClockCmd(rpi_port_clk(p->port), ENABLE);
    g.GPIO_Pin   = (uint16_t)(1U << p->pin);
    g.GPIO_Speed = GPIO_Speed_50MHz;
    g.GPIO_Mode  = mode;
    GPIO_Init(rpi_port(p->port), &g);
}

/* ---------------- 事件队列 ---------------- */
static void evt_push(uint8_t bcm, uint8_t lv)
{
    uint8_t next = (uint8_t)((s_evt_head + 1U) % EVT_Q_SIZE);

    if (next == s_evt_tail)
    {
        if (s_evt_drop < 0xFFFFU)
        {
            s_evt_drop++;
        }
        return;
    }
    s_evt_pin[s_evt_head] = bcm;
    s_evt_lv[s_evt_head]  = lv;
    s_evt_head = next;
}

uint8_t rpi_event_pop(uint8_t *bcm, uint8_t *level)
{
    if (s_evt_tail == s_evt_head)
    {
        return 0;
    }
    *bcm   = s_evt_pin[s_evt_tail];
    *level = s_evt_lv[s_evt_tail];
    s_evt_tail = (uint8_t)((s_evt_tail + 1U) % EVT_Q_SIZE);
    return 1;
}

uint16_t rpi_event_dropped(void)
{
    return s_evt_drop;
}

/* ---------------- 初始化 ---------------- */
void rpi_io_init(void)
{
    uint8_t i;

    for (i = 0; i < RPI_PIN_COUNT; i++)
    {
        s_mode[i]  = RPI_MODE_FREE;
        s_owner[i] = RPI_OWNER_NONE;
    }
    for (i = 0; i < 16U; i++)
    {
        s_exti_bcm[i] = RPI_PIN_NONE;
    }
    for (i = 0; i < 5U; i++)
    {
        s_pwm_mask[i] = 0;
        s_pwm_freq[i] = 0;
        s_pwm_arr[i]  = 0;
    }

    rpi_afio_init();
    rpi_led_init();
}

/* ---------------- 板载 LED (PC13, 高电平点亮) ---------------- */
void rpi_led_init(void)
{
    GPIO_InitTypeDef g;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOC, ENABLE);

    g.GPIO_Pin   = GPIO_Pin_13;
    g.GPIO_Speed = GPIO_Speed_2MHz;     /* PC13 速度上限就是 2MHz */
    g.GPIO_Mode  = GPIO_Mode_Out_PP;
    GPIO_Init(GPIOC, &g);

    GPIO_ResetBits(GPIOC, GPIO_Pin_13); /* 上电默认熄灭 */
}

void rpi_led_set(uint8_t on)
{
    if (on != 0U)
    {
        GPIO_SetBits(GPIOC, GPIO_Pin_13);
    }
    else
    {
        GPIO_ResetBits(GPIOC, GPIO_Pin_13);
    }
}

uint8_t rpi_led_get(void)
{
    return (GPIOC->ODR & GPIO_Pin_13) ? 1U : 0U;
}

uint8_t rpi_led_toggle(void)
{
    uint8_t v = (uint8_t)(rpi_led_get() ^ 1U);
    rpi_led_set(v);
    return v;
}

/* ---------------- PWM ---------------- */
static void hw_pwm_off(const rpi_pin_t *p)
{
    TIM_TypeDef *T;
    uint16_t     bit;

    if (p->tim == 0 || p->tim_ch == 0)
    {
        return;
    }
    T = tim_of(p->tim);
    if (T == 0)
    {
        return;
    }

    bit = (uint16_t)(1U << (p->tim_ch - 1U));
    if (s_pwm_mask[p->tim] & bit)
    {
        /* CCxE = 0，关掉该通道输出 */
        T->CCER &= (uint16_t)~(1U << (4U * (p->tim_ch - 1U)));
        s_pwm_mask[p->tim] &= (uint8_t)(~bit);
    }

    if (s_pwm_mask[p->tim] == 0)
    {
        TIM_Cmd(T, DISABLE);
        if (p->tim == 1)
        {
            TIM_CtrlPWMOutputs(TIM1, DISABLE);
        }
        tim_clock(p->tim, DISABLE);
        s_pwm_freq[p->tim] = 0;
        s_pwm_arr[p->tim]  = 0;
    }
}

/*
 * duty_permille: 0 ~ 1000，对应 0.0% ~ 100.0%，分辨率 0.1%
 */
int rpi_pwm_set(uint8_t bcm, uint32_t freq, uint16_t duty)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);
    TIM_TypeDef *T;
    TIM_TimeBaseInitTypeDef tb;
    TIM_OCInitTypeDef oc;
    uint32_t clk;
    uint32_t div;
    uint32_t psc;
    uint32_t arr;
    uint32_t ccr;
    uint8_t  ch;
    uint8_t  others;
    uint16_t bit;

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (p->tim == 0 || p->tim_ch == 0)
    {
        return RPI_E_NOSUPPORT;
    }
    if (freq < 1U || freq > 1000000UL || duty > 1000U)
    {
        return RPI_E_ARG;
    }
    if (s_owner[bcm] != RPI_OWNER_NONE)
    {
        return RPI_E_BUSY;
    }
    /*
     * 同一个定时器的 4 个通道共用 PSC/ARR。
     * 只有"其它通道"正在用、且频率不同时才拒绝；
     * 本通道自己改频率是允许的（下面会重配时基）。
     */
    bit    = (uint16_t)(1U << (p->tim_ch - 1U));
    others = (uint8_t)(s_pwm_mask[p->tim] & (uint8_t)(~bit));
    if (others != 0 && s_pwm_freq[p->tim] != freq)
    {
        return RPI_E_CONFLICT;
    }

    T = tim_of(p->tim);
    if (T == 0)
    {
        return RPI_E_NOSUPPORT;
    }

    clk = tim_clk_hz(p->tim);
    if (clk == 0)
    {
        return RPI_E_NOSUPPORT;
    }

    div = clk / freq;
    if (div == 0)
    {
        return RPI_E_ARG;
    }
    if (div <= 65536UL)
    {
        psc = 0;
        arr = div - 1UL;
    }
    else
    {
        psc = div / 65536UL;
        arr = div / (psc + 1UL);
        if (arr != 0)
        {
            arr--;
        }
    }
    if (arr > 65535UL)
    {
        arr = 65535UL;
    }

    if (others == 0)
    {
        tim_clock(p->tim, ENABLE);
        TIM_TimeBaseStructInit(&tb);
        tb.TIM_Period           = (uint16_t)arr;
        tb.TIM_Prescaler        = (uint16_t)psc;
        tb.TIM_ClockDivision    = TIM_CKD_DIV1;
        tb.TIM_CounterMode      = TIM_CounterMode_Up;
        tb.TIM_RepetitionCounter = 0;
        TIM_TimeBaseInit(T, &tb);
        TIM_ARRPreloadConfig(T, ENABLE);
        s_pwm_arr[p->tim] = (uint16_t)arr;
    }
    else
    {
        arr = s_pwm_arr[p->tim];      /* 复用已有周期，只改占空比 */
    }
    s_pwm_freq[p->tim] = freq;

    ccr = ((uint32_t)(arr + 1UL) * (uint32_t)duty) / 1000UL;
    if (duty >= 1000U)
    {
        ccr = arr;
    }

    /* 引脚切到复用推挽 */
    RCC_APB2PeriphClockCmd(rpi_port_clk(p->port), ENABLE);
    {
        GPIO_InitTypeDef g;
        g.GPIO_Pin   = (uint16_t)(1U << p->pin);
        g.GPIO_Speed = GPIO_Speed_50MHz;
        g.GPIO_Mode  = GPIO_Mode_AF_PP;
        GPIO_Init(rpi_port(p->port), &g);
    }

    ch = p->tim_ch;
    TIM_OCStructInit(&oc);
    oc.TIM_OCMode      = TIM_OCMode_PWM1;
    oc.TIM_OutputState = TIM_OutputState_Enable;
    oc.TIM_OCPolarity  = TIM_OCPolarity_High;
    oc.TIM_Pulse       = (uint16_t)ccr;

    switch (ch)
    {
    case 1:
        TIM_OC1Init(T, &oc);
        TIM_OC1PreloadConfig(T, TIM_OCPreload_Enable);
        break;
    case 2:
        TIM_OC2Init(T, &oc);
        TIM_OC2PreloadConfig(T, TIM_OCPreload_Enable);
        break;
    case 3:
        TIM_OC3Init(T, &oc);
        TIM_OC3PreloadConfig(T, TIM_OCPreload_Enable);
        break;
    case 4:
        TIM_OC4Init(T, &oc);
        TIM_OC4PreloadConfig(T, TIM_OCPreload_Enable);
        break;
    default:
        return RPI_E_ARG;
    }

    if (p->tim == 1)
    {
        TIM_CtrlPWMOutputs(TIM1, ENABLE);   /* 高级定时器必须开 MOE */
    }
    TIM_Cmd(T, ENABLE);

    bit = (uint16_t)(1U << (ch - 1U));
    s_pwm_mask[p->tim] |= (uint8_t)bit;
    s_mode[bcm] = RPI_MODE_PWM;
    return RPI_OK;
}

int rpi_pwm_stop(uint8_t bcm)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (s_mode[bcm] != RPI_MODE_PWM)
    {
        return RPI_E_MODE;
    }
    hw_pwm_off(p);
    gpio_apply(p, GPIO_Mode_IN_FLOATING);
    s_mode[bcm] = RPI_MODE_FREE;
    return RPI_OK;
}

/* ---------------- EXTI ---------------- */
static void exti_irq(uint8_t line, FunctionalState st)
{
    uint8_t    irq;
    NVIC_InitTypeDef nv;

    if (line <= 4U)
    {
        irq = (uint8_t)(EXTI0_IRQn + line);
    }
    else if (line <= 9U)
    {
        irq = (uint8_t)EXTI9_5_IRQn;
    }
    else
    {
        irq = (uint8_t)EXTI15_10_IRQn;
    }

    nv.NVIC_IRQChannel                   = irq;
    nv.NVIC_IRQChannelPreemptionPriority = 2;   /* 低于串口 */
    nv.NVIC_IRQChannelSubPriority        = 0;
    nv.NVIC_IRQChannelCmd                = st;
    NVIC_Init(&nv);
}

static void exti_dispatch(uint32_t pending)
{
    uint8_t  i;
    uint32_t bit;
    uint8_t  bcm;
    const rpi_pin_t *p;
    uint8_t  lv;

    for (i = 0; i < 16U; i++)
    {
        bit = (uint32_t)1U << i;
        if ((pending & bit) == 0)
        {
            continue;
        }
        EXTI_ClearITPendingBit(bit);

        if (s_exti_bcm[i] != RPI_PIN_NONE)
        {
            bcm = s_exti_bcm[i];
            p   = &g_rpi_pin[bcm];
            lv  = (rpi_port(p->port)->IDR & (uint16_t)(1U << p->pin)) ? 1U : 0U;
            evt_push(bcm, lv);
        }
    }
}

void EXTI0_IRQHandler(void)
{
    exti_dispatch(EXTI->PR & 0x0001UL);
}

void EXTI1_IRQHandler(void)
{
    exti_dispatch(EXTI->PR & 0x0002UL);
}

void EXTI2_IRQHandler(void)
{
    exti_dispatch(EXTI->PR & 0x0004UL);
}

void EXTI3_IRQHandler(void)
{
    exti_dispatch(EXTI->PR & 0x0008UL);
}

void EXTI4_IRQHandler(void)
{
    exti_dispatch(EXTI->PR & 0x0010UL);
}

void EXTI9_5_IRQHandler(void)
{
    exti_dispatch(EXTI->PR & 0x03E0UL);
}

void EXTI15_10_IRQHandler(void)
{
    exti_dispatch(EXTI->PR & 0xFC00UL);
}

int rpi_exti_set(uint8_t bcm, uint8_t edge)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);
    EXTI_InitTypeDef ei;
    uint8_t line;

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (edge > RPI_EDGE_BOTH)
    {
        return RPI_E_ARG;
    }

    line = p->exti;

    /* 关闭 */
    if (edge == RPI_EDGE_NONE)
    {
        if (s_exti_bcm[line] == bcm)
        {
            EXTI_StructInit(&ei);
            ei.EXTI_Line    = (uint32_t)1U << line;
            ei.EXTI_Mode    = EXTI_Mode_Interrupt;
            ei.EXTI_Trigger = EXTI_Trigger_Rising;
            ei.EXTI_LineCmd = DISABLE;
            EXTI_Init(&ei);
            EXTI_ClearITPendingBit((uint32_t)1U << line);
            s_exti_bcm[line] = RPI_PIN_NONE;
            if (s_mode[bcm] == RPI_MODE_EXTI)
            {
                s_mode[bcm] = RPI_MODE_IN;
            }
        }
        return RPI_OK;
    }

    if (s_owner[bcm] != RPI_OWNER_NONE || s_mode[bcm] == RPI_MODE_PWM)
    {
        return RPI_E_BUSY;
    }
    /* 同一条 EXTI 线只能分配给一个端口的同号引脚 */
    if (s_exti_bcm[line] != RPI_PIN_NONE && s_exti_bcm[line] != bcm)
    {
        return RPI_E_CONFLICT;
    }

    gpio_apply(p, GPIO_Mode_IN_FLOATING);

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_AFIO, ENABLE);
    GPIO_EXTILineConfig(rpi_port_source(p->port), p->pin);

    EXTI_StructInit(&ei);
    ei.EXTI_Line = (uint32_t)1U << line;
    ei.EXTI_Mode = EXTI_Mode_Interrupt;
    if (edge == RPI_EDGE_RISE)
    {
        ei.EXTI_Trigger = EXTI_Trigger_Rising;
    }
    else if (edge == RPI_EDGE_FALL)
    {
        ei.EXTI_Trigger = EXTI_Trigger_Falling;
    }
    else
    {
        ei.EXTI_Trigger = EXTI_Trigger_Rising_Falling;
    }
    ei.EXTI_LineCmd = ENABLE;
    EXTI_Init(&ei);
    EXTI_ClearITPendingBit((uint32_t)1U << line);
    exti_irq(line, ENABLE);

    s_exti_bcm[line] = bcm;
    s_mode[bcm]      = RPI_MODE_EXTI;
    return RPI_OK;
}

uint8_t rpi_exti_owner(uint8_t line)
{
    if (line > 15U)
    {
        return RPI_PIN_NONE;
    }
    return s_exti_bcm[line];
}

/* ---------------- ADC ---------------- */
static void adc_ensure(void)
{
    ADC_InitTypeDef ai;

    if (s_adc_ready)
    {
        return;
    }

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_ADC1, ENABLE);
    RCC_ADCCLKConfig(RCC_PCLK2_Div6);          /* 72MHz/6 = 12MHz，低于 14MHz 上限 */

    ADC_StructInit(&ai);
    ai.ADC_Mode               = ADC_Mode_Independent;
    ai.ADC_ScanConvMode       = DISABLE;
    ai.ADC_ContinuousConvMode = DISABLE;
    ai.ADC_ExternalTrigConv   = ADC_ExternalTrigConv_None;
    ai.ADC_DataAlign          = ADC_DataAlign_Right;
    ai.ADC_NbrOfChannel       = 1;
    ADC_Init(ADC1, &ai);

    ADC_Cmd(ADC1, ENABLE);

    ADC_ResetCalibration(ADC1);
    while (ADC_GetResetCalibrationStatus(ADC1) != RESET)
    {
    }
    ADC_StartCalibration(ADC1);
    while (ADC_GetCalibrationStatus(ADC1) != RESET)
    {
    }

    s_adc_ready = 1;
}

int rpi_adc_read(uint8_t bcm, uint16_t *val)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (p->adc == 0xFF)
    {
        return RPI_E_NOSUPPORT;
    }
    if (s_owner[bcm] != RPI_OWNER_NONE)
    {
        return RPI_E_BUSY;
    }
    if (s_mode[bcm] == RPI_MODE_PWM || s_mode[bcm] == RPI_MODE_EXTI)
    {
        return RPI_E_BUSY;
    }

    adc_ensure();
    gpio_apply(p, GPIO_Mode_AIN);
    ADC_RegularChannelConfig(ADC1, p->adc, 1, ADC_SampleTime_71Cycles5);

    /* 第一次转换用于给采样电容充电，丢弃 */
    ADC_SoftwareStartConvCmd(ADC1, ENABLE);
    while (ADC_GetFlagStatus(ADC1, ADC_FLAG_EOC) == RESET)
    {
    }
    (void)ADC_GetConversionValue(ADC1);

    ADC_SoftwareStartConvCmd(ADC1, ENABLE);
    while (ADC_GetFlagStatus(ADC1, ADC_FLAG_EOC) == RESET)
    {
    }
    *val = ADC_GetConversionValue(ADC1);

    return RPI_OK;
}

/* ---------------- 引脚释放 / 模式 ---------------- */
static void pin_release(uint8_t bcm)
{
    const rpi_pin_t *p = &g_rpi_pin[bcm];

    if (s_mode[bcm] == RPI_MODE_PWM)
    {
        hw_pwm_off(p);
    }
    else if (s_mode[bcm] == RPI_MODE_EXTI)
    {
        (void)rpi_exti_set(bcm, RPI_EDGE_NONE);
    }
    s_mode[bcm] = RPI_MODE_FREE;
}

int rpi_set_mode(uint8_t bcm, rpi_mode_t mode)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (s_owner[bcm] != RPI_OWNER_NONE)
    {
        return RPI_E_BUSY;
    }

    switch (mode)
    {
    case RPI_MODE_FREE:
    case RPI_MODE_IN:
        pin_release(bcm);
        gpio_apply(p, GPIO_Mode_IN_FLOATING);
        break;
    case RPI_MODE_PU:
        pin_release(bcm);
        gpio_apply(p, GPIO_Mode_IPU);
        break;
    case RPI_MODE_PD:
        pin_release(bcm);
        gpio_apply(p, GPIO_Mode_IPD);
        break;
    case RPI_MODE_AIN:
        pin_release(bcm);
        gpio_apply(p, GPIO_Mode_AIN);
        break;
    case RPI_MODE_OUT:
        pin_release(bcm);
        gpio_apply(p, GPIO_Mode_Out_PP);
        break;
    case RPI_MODE_OD:
        pin_release(bcm);
        gpio_apply(p, GPIO_Mode_Out_OD);
        break;
    default:
        /* PWM / EXTI / BUS 必须走各自的命令，不能直接设 */
        return RPI_E_ARG;
    }

    s_mode[bcm] = (uint8_t)mode;
    return RPI_OK;
}

int rpi_write(uint8_t bcm, uint8_t level)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);
    int rc;

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (s_owner[bcm] != RPI_OWNER_NONE)
    {
        return RPI_E_BUSY;
    }
    if (s_mode[bcm] != RPI_MODE_OUT && s_mode[bcm] != RPI_MODE_OD)
    {
        rc = rpi_set_mode(bcm, RPI_MODE_OUT);
        if (rc != RPI_OK)
        {
            return rc;
        }
    }

    if (level)
    {
        GPIO_SetBits(rpi_port(p->port), (uint16_t)(1U << p->pin));
    }
    else
    {
        GPIO_ResetBits(rpi_port(p->port), (uint16_t)(1U << p->pin));
    }
    return RPI_OK;
}

int rpi_read(uint8_t bcm, uint8_t *level)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);
    int rc;

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (s_mode[bcm] == RPI_MODE_PWM || s_mode[bcm] == RPI_MODE_BUS)
    {
        return RPI_E_MODE;
    }
    if (s_mode[bcm] == RPI_MODE_FREE)
    {
        rc = rpi_set_mode(bcm, RPI_MODE_IN);
        if (rc != RPI_OK)
        {
            return rc;
        }
    }

    *level = (rpi_port(p->port)->IDR & (uint16_t)(1U << p->pin)) ? 1U : 0U;
    return RPI_OK;
}

int rpi_toggle(uint8_t bcm)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);
    int rc;

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (s_owner[bcm] != RPI_OWNER_NONE)
    {
        return RPI_E_BUSY;
    }
    if (s_mode[bcm] != RPI_MODE_OUT && s_mode[bcm] != RPI_MODE_OD)
    {
        rc = rpi_set_mode(bcm, RPI_MODE_OUT);
        if (rc != RPI_OK)
        {
            return rc;
        }
    }

    if (rpi_port(p->port)->ODR & (uint16_t)(1U << p->pin))
    {
        GPIO_ResetBits(rpi_port(p->port), (uint16_t)(1U << p->pin));
    }
    else
    {
        GPIO_SetBits(rpi_port(p->port), (uint16_t)(1U << p->pin));
    }
    return RPI_OK;
}

/* ---------------- 总线占用管理 ---------------- */
int rpi_bus_claim(uint8_t bcm, uint8_t owner)
{
    const rpi_pin_t *p = rpi_pin_get(bcm);

    if (p == 0)
    {
        return RPI_E_PIN;
    }
    if (s_owner[bcm] != RPI_OWNER_NONE && s_owner[bcm] != owner)
    {
        return RPI_E_BUSY;
    }
    if (s_mode[bcm] == RPI_MODE_PWM || s_mode[bcm] == RPI_MODE_EXTI)
    {
        return RPI_E_BUSY;
    }

    s_owner[bcm] = owner;
    s_mode[bcm]  = RPI_MODE_BUS;
    return RPI_OK;
}

void rpi_bus_release(uint8_t owner)
{
    uint8_t i;

    for (i = 0; i < RPI_PIN_COUNT; i++)
    {
        if (s_owner[i] == owner)
        {
            s_owner[i] = RPI_OWNER_NONE;
            s_mode[i]  = RPI_MODE_FREE;
            gpio_apply(&g_rpi_pin[i], GPIO_Mode_IN_FLOATING);
        }
    }
}

int rpi_bus_claim_all(const uint8_t *bcm, uint8_t n, uint8_t owner)
{
    uint8_t i;
    int     rc;

    for (i = 0; i < n; i++)
    {
        rc = rpi_bus_claim(bcm[i], owner);
        if (rc != RPI_OK)
        {
            rpi_bus_release(owner);
            return rc;
        }
    }
    return RPI_OK;
}

/* ---------------- 查询 ---------------- */
rpi_mode_t rpi_get_mode(uint8_t bcm)
{
    if (bcm >= RPI_PIN_COUNT)
    {
        return RPI_MODE_FREE;
    }
    return (rpi_mode_t)s_mode[bcm];
}

uint8_t rpi_get_owner(uint8_t bcm)
{
    if (bcm >= RPI_PIN_COUNT)
    {
        return RPI_OWNER_NONE;
    }
    return s_owner[bcm];
}

const char *rpi_mode_name(rpi_mode_t mode)
{
    switch (mode)
    {
    case RPI_MODE_FREE: return "FREE";
    case RPI_MODE_OUT:  return "OUT";
    case RPI_MODE_OD:   return "OD";
    case RPI_MODE_IN:   return "IN";
    case RPI_MODE_PU:   return "PU";
    case RPI_MODE_PD:   return "PD";
    case RPI_MODE_AIN:  return "AIN";
    case RPI_MODE_PWM:  return "PWM";
    case RPI_MODE_EXTI: return "EXTI";
    case RPI_MODE_BUS:  return "BUS";
    default:            return "?";
    }
}
