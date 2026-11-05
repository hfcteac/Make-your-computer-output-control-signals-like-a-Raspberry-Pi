#include "rpi_bus.h"
#include "rpi_io.h"

/*
 * 总线等待循环上限。I2C 空闲时若没有上拉电阻，总线永远等不到 START 完成，
 * 每次探测会卡满这个计数；SCAN 要扫 112 个地址，所以不能设太大。
 * 50000 次约 10ms，最坏 112 个地址约 1.2 秒。
 */
#define BUS_TIMEOUT   50000UL

/* APB 预分频查表 */
static const uint8_t s_ppre[8] = { 1, 1, 1, 1, 2, 4, 8, 16 };

static uint32_t apb_clk(uint8_t apb)
{
    uint8_t shift = (apb == 2U) ? 11U : 8U;
    uint8_t d = s_ppre[(RCC->CFGR >> shift) & 0x07U];
    return SystemCoreClock / d;
}

void rpi_bus_init(void)
{
}

/* ============================ I2C ============================ */
typedef struct
{
    I2C_TypeDef *reg;
    uint32_t     rcc;
    uint8_t      scl;      /* BCM 编号 */
    uint8_t      sda;
    uint8_t      owner;
    uint8_t      ready;
} i2c_desc_t;

static i2c_desc_t s_i2c[2] =
{
    { I2C1, RCC_APB1Periph_I2C1, 16, 26, RPI_OWNER_I2C1, 0 },   /* PB6 / PB7  */
    { I2C2, RCC_APB1Periph_I2C2, 10, 25, RPI_OWNER_I2C2, 0 },   /* PB10/ PB11 */
};

int rpi_i2c_init(uint8_t bus, uint32_t khz)
{
    i2c_desc_t      *d;
    GPIO_InitTypeDef g;
    I2C_InitTypeDef  ii;
    uint8_t          pins[2];
    int              rc;

    if (bus < 1U || bus > 2U)
    {
        return RPI_E_ARG;
    }
    d = &s_i2c[bus - 1U];

    if (khz < 10U)
    {
        khz = 10U;
    }
    if (khz > 400U)
    {
        khz = 400U;
    }

    pins[0] = d->scl;
    pins[1] = d->sda;
    rc = rpi_bus_claim_all(pins, 2, d->owner);
    if (rc != RPI_OK)
    {
        return rc;
    }

    RCC_APB1PeriphClockCmd(d->rcc, ENABLE);
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB | RCC_APB2Periph_AFIO, ENABLE);

    if (d->ready)                              /* 重复 INIT 时先关掉旧配置 */
    {
        I2C_Cmd(d->reg, DISABLE);
    }

    g.GPIO_Speed = GPIO_Speed_50MHz;
    g.GPIO_Mode  = GPIO_Mode_AF_OD;            /* I2C 必须开漏 */
    g.GPIO_Pin   = (uint16_t)(1U << g_rpi_pin[d->scl].pin);
    GPIO_Init(rpi_port(g_rpi_pin[d->scl].port), &g);
    g.GPIO_Pin   = (uint16_t)(1U << g_rpi_pin[d->sda].pin);
    GPIO_Init(rpi_port(g_rpi_pin[d->sda].port), &g);

    I2C_StructInit(&ii);
    ii.I2C_Mode                = I2C_Mode_I2C;
    ii.I2C_DutyCycle           = I2C_DutyCycle_2;
    ii.I2C_OwnAddress1         = 0x00;
    ii.I2C_Ack                 = I2C_Ack_Enable;
    ii.I2C_AcknowledgedAddress = I2C_AcknowledgedAddress_7bit;
    ii.I2C_ClockSpeed          = khz * 1000UL;
    I2C_Init(d->reg, &ii);
    I2C_Cmd(d->reg, ENABLE);

    d->ready = 1;
    return RPI_OK;
}

int rpi_i2c_deinit(uint8_t bus)
{
    i2c_desc_t *d;

    if (bus < 1U || bus > 2U)
    {
        return RPI_E_ARG;
    }
    d = &s_i2c[bus - 1U];
    if (d->ready == 0)
    {
        return RPI_OK;
    }

    I2C_Cmd(d->reg, DISABLE);
    I2C_DeInit(d->reg);
    RCC_APB1PeriphClockCmd(d->rcc, DISABLE);
    rpi_bus_release(d->owner);
    d->ready = 0;
    return RPI_OK;
}

uint8_t rpi_i2c_is_ready(uint8_t bus)
{
    if (bus < 1U || bus > 2U)
    {
        return 0;
    }
    return s_i2c[bus - 1U].ready;
}

/* 发起起始 + 地址，rd=1 表示读方向 */
static int i2c_start(I2C_TypeDef *I, uint8_t addr, uint8_t rd)
{
    uint32_t t;
    uint16_t sr1;

    t = 0;
    while (I->SR2 & I2C_SR2_BUSY)
    {
        if (++t > BUS_TIMEOUT)
        {
            return RPI_E_TIMEOUT;
        }
    }

    I->CR1 |= I2C_CR1_START;

    t = 0;
    while ((I->SR1 & I2C_SR1_SB) == 0)
    {
        if (++t > BUS_TIMEOUT)
        {
            return RPI_E_TIMEOUT;
        }
    }

    I->DR = (uint16_t)(((uint16_t)addr << 1) | (uint16_t)(rd ? 1U : 0U));

    t = 0;
    for (;;)
    {
        sr1 = I->SR1;
        if (sr1 & (I2C_SR1_ADDR | I2C_SR1_AF))
        {
            break;
        }
        if (++t > BUS_TIMEOUT)
        {
            I->CR1 |= I2C_CR1_STOP;
            return RPI_E_TIMEOUT;
        }
    }

    if (sr1 & I2C_SR1_AF)
    {
        I->SR1 &= (uint16_t)(~I2C_SR1_AF);     /* 写 0 清 AF */
        I->CR1 |= I2C_CR1_STOP;
        return RPI_E_NACK;
    }

    (void)I->SR1;                              /* 读 SR1 再读 SR2 清 ADDR */
    (void)I->SR2;
    return RPI_OK;
}

static int i2c_putc(I2C_TypeDef *I, uint8_t b)
{
    uint32_t t = 0;

    while ((I->SR1 & I2C_SR1_TXE) == 0)
    {
        if (++t > BUS_TIMEOUT)
        {
            return RPI_E_TIMEOUT;
        }
    }
    I->DR = b;
    return RPI_OK;
}

int rpi_i2c_write(uint8_t bus, uint8_t addr, const uint8_t *buf, uint16_t n)
{
    i2c_desc_t  *d;
    I2C_TypeDef *I;
    uint32_t     t;
    uint16_t     i;
    int          rc;

    if (bus < 1U || bus > 2U)
    {
        return RPI_E_ARG;
    }
    d = &s_i2c[bus - 1U];
    if (d->ready == 0)
    {
        return RPI_E_MODE;
    }
    if (buf == 0 || n == 0U)
    {
        return RPI_E_ARG;
    }
    I = d->reg;

    rc = i2c_start(I, addr, 0);
    if (rc != RPI_OK)
    {
        return rc;
    }

    for (i = 0; i < n; i++)
    {
        rc = i2c_putc(I, buf[i]);
        if (rc != RPI_OK)
        {
            I->CR1 |= I2C_CR1_STOP;
            return rc;
        }
    }

    /* 等最后一个字节真正移位出去再发 STOP */
    t = 0;
    while ((I->SR1 & I2C_SR1_BTF) == 0)
    {
        if (++t > BUS_TIMEOUT)
        {
            break;
        }
    }
    I->CR1 |= I2C_CR1_STOP;
    return RPI_OK;
}

int rpi_i2c_read(uint8_t bus, uint8_t addr, uint8_t *buf, uint16_t n)
{
    i2c_desc_t  *d;
    I2C_TypeDef *I;
    uint32_t     t;
    uint16_t     i;
    int          rc;

    if (bus < 1U || bus > 2U)
    {
        return RPI_E_ARG;
    }
    d = &s_i2c[bus - 1U];
    if (d->ready == 0)
    {
        return RPI_E_MODE;
    }
    if (buf == 0 || n == 0U)
    {
        return RPI_E_ARG;
    }
    I = d->reg;

    rc = i2c_start(I, addr, 1);
    if (rc != RPI_OK)
    {
        return rc;
    }

    for (i = 0; i < n; i++)
    {
        if (i == (uint16_t)(n - 1U))
        {
            I->CR1 &= (uint16_t)(~I2C_CR1_ACK);   /* 最后一个字节回 NACK */
            I->CR1 |= I2C_CR1_STOP;
        }

        t = 0;
        while ((I->SR1 & I2C_SR1_RXNE) == 0)
        {
            if (++t > BUS_TIMEOUT)
            {
                I->CR1 |= I2C_CR1_ACK;
                return RPI_E_TIMEOUT;
            }
        }
        buf[i] = (uint8_t)I->DR;
    }

    I->CR1 |= I2C_CR1_ACK;                        /* 恢复 ACK */
    return RPI_OK;
}

int rpi_i2c_write_read(uint8_t bus, uint8_t addr, uint8_t reg, uint8_t *buf, uint16_t n)
{
    int rc;

    rc = rpi_i2c_write(bus, addr, &reg, 1);
    if (rc != RPI_OK)
    {
        return rc;
    }
    return rpi_i2c_read(bus, addr, buf, n);
}

int rpi_i2c_probe(uint8_t bus, uint8_t addr)
{
    i2c_desc_t  *d;
    int          rc;

    if (bus < 1U || bus > 2U)
    {
        return RPI_E_ARG;
    }
    d = &s_i2c[bus - 1U];
    if (d->ready == 0)
    {
        return RPI_E_MODE;
    }

    rc = i2c_start(d->reg, addr, 0);
    if (rc == RPI_OK)
    {
        d->reg->CR1 |= I2C_CR1_STOP;
        return RPI_OK;
    }
    return rc;
}

/* 返回探测到的器件数量 */
int rpi_i2c_scan(uint8_t bus, uint8_t *found, uint8_t max)
{
    uint8_t a;
    uint8_t cnt = 0;

    if (rpi_i2c_is_ready(bus) == 0)
    {
        return RPI_E_MODE;
    }

    for (a = 0x08U; a < 0x78U; a++)
    {
        if (rpi_i2c_probe(bus, a) == RPI_OK)
        {
            if (cnt < max)
            {
                found[cnt] = a;
            }
            cnt++;
        }
    }
    return (int)cnt;
}

/* ============================ SPI ============================ */
typedef struct
{
    SPI_TypeDef *reg;
    uint32_t     rcc;
    uint8_t      apb;      /* 2 = APB2, 1 = APB1 */
    uint8_t      sck;
    uint8_t      miso;
    uint8_t      mosi;
    uint8_t      nss;
    uint8_t      owner;
    uint8_t      ready;
} spi_desc_t;

static spi_desc_t s_spi[2] =
{
    { SPI1, RCC_APB2Periph_SPI1, 2, 18, 17, 27, 15, RPI_OWNER_SPI1, 0 },
    { SPI2, RCC_APB1Periph_SPI2, 1,  8, 11,  7,  9, RPI_OWNER_SPI2, 0 },
};

static uint16_t spi_br(uint32_t pclk, uint32_t khz)
{
    uint32_t div;

    if (khz < 1U)
    {
        khz = 1U;
    }
    div = pclk / (khz * 1000UL);
    if (div < 2U)
    {
        div = 2U;
    }

    if (div <= 2U)   { return SPI_BaudRatePrescaler_2;   }
    if (div <= 4U)   { return SPI_BaudRatePrescaler_4;   }
    if (div <= 8U)   { return SPI_BaudRatePrescaler_8;   }
    if (div <= 16U)  { return SPI_BaudRatePrescaler_16;  }
    if (div <= 32U)  { return SPI_BaudRatePrescaler_32;  }
    if (div <= 64U)  { return SPI_BaudRatePrescaler_64;  }
    if (div <= 128U) { return SPI_BaudRatePrescaler_128; }
    return SPI_BaudRatePrescaler_256;
}

int rpi_spi_init(uint8_t bus, uint32_t khz, uint8_t mode)
{
    spi_desc_t      *d;
    GPIO_InitTypeDef g;
    SPI_InitTypeDef  si;
    uint8_t          pins[4];
    int              rc;

    if (bus < 1U || bus > 2U || mode > 3U)
    {
        return RPI_E_ARG;
    }
    d = &s_spi[bus - 1U];

    pins[0] = d->sck;
    pins[1] = d->miso;
    pins[2] = d->mosi;
    pins[3] = d->nss;
    rc = rpi_bus_claim_all(pins, 4, d->owner);
    if (rc != RPI_OK)
    {
        return rc;
    }

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA |
                           RCC_APB2Periph_GPIOB |
                           RCC_APB2Periph_AFIO, ENABLE);
    if (d->apb == 2U)
    {
        RCC_APB2PeriphClockCmd(d->rcc, ENABLE);
    }
    else
    {
        RCC_APB1PeriphClockCmd(d->rcc, ENABLE);
    }

    if (d->ready)                              /* 重复 INIT 时先关掉旧配置 */
    {
        SPI_Cmd(d->reg, DISABLE);
    }

    /* SCK / MOSI：复用推挽 */
    g.GPIO_Speed = GPIO_Speed_50MHz;
    g.GPIO_Mode  = GPIO_Mode_AF_PP;
    g.GPIO_Pin   = (uint16_t)(1U << g_rpi_pin[d->sck].pin);
    GPIO_Init(rpi_port(g_rpi_pin[d->sck].port), &g);
    g.GPIO_Pin   = (uint16_t)(1U << g_rpi_pin[d->mosi].pin);
    GPIO_Init(rpi_port(g_rpi_pin[d->mosi].port), &g);

    /* MISO：浮空输入 */
    g.GPIO_Mode  = GPIO_Mode_IN_FLOATING;
    g.GPIO_Pin   = (uint16_t)(1U << g_rpi_pin[d->miso].pin);
    GPIO_Init(rpi_port(g_rpi_pin[d->miso].port), &g);

    /* NSS：软件片选，普通推挽输出，空闲为高 */
    g.GPIO_Mode  = GPIO_Mode_Out_PP;
    g.GPIO_Pin   = (uint16_t)(1U << g_rpi_pin[d->nss].pin);
    GPIO_Init(rpi_port(g_rpi_pin[d->nss].port), &g);
    GPIO_SetBits(rpi_port(g_rpi_pin[d->nss].port),
                 (uint16_t)(1U << g_rpi_pin[d->nss].pin));

    SPI_StructInit(&si);
    si.SPI_Direction         = SPI_Direction_2Lines_FullDuplex;
    si.SPI_Mode              = SPI_Mode_Master;
    si.SPI_DataSize          = SPI_DataSize_8b;
    si.SPI_CPOL              = (mode & 2U) ? SPI_CPOL_High : SPI_CPOL_Low;
    si.SPI_CPHA              = (mode & 1U) ? SPI_CPHA_2Edge : SPI_CPHA_1Edge;
    si.SPI_NSS               = SPI_NSS_Soft;
    si.SPI_BaudRatePrescaler = spi_br(apb_clk(d->apb), khz);
    si.SPI_FirstBit          = SPI_FirstBit_MSB;
    si.SPI_CRCPolynomial     = 7;
    SPI_Init(d->reg, &si);
    SPI_Cmd(d->reg, ENABLE);

    d->ready = 1;
    return RPI_OK;
}

int rpi_spi_deinit(uint8_t bus)
{
    spi_desc_t *d;

    if (bus < 1U || bus > 2U)
    {
        return RPI_E_ARG;
    }
    d = &s_spi[bus - 1U];
    if (d->ready == 0)
    {
        return RPI_OK;
    }

    SPI_Cmd(d->reg, DISABLE);
    SPI_I2S_DeInit(d->reg);
    if (d->apb == 2U)
    {
        RCC_APB2PeriphClockCmd(d->rcc, DISABLE);
    }
    else
    {
        RCC_APB1PeriphClockCmd(d->rcc, DISABLE);
    }
    rpi_bus_release(d->owner);
    d->ready = 0;
    return RPI_OK;
}

uint8_t rpi_spi_is_ready(uint8_t bus)
{
    if (bus < 1U || bus > 2U)
    {
        return 0;
    }
    return s_spi[bus - 1U].ready;
}

uint8_t rpi_spi_nss_pin(uint8_t bus)
{
    if (bus < 1U || bus > 2U)
    {
        return RPI_PIN_NONE;
    }
    return s_spi[bus - 1U].nss;
}

int rpi_spi_xfer(uint8_t bus, uint8_t out, uint8_t *in)
{
    spi_desc_t *d;
    uint32_t    t;

    if (bus < 1U || bus > 2U)
    {
        return RPI_E_ARG;
    }
    d = &s_spi[bus - 1U];
    if (d->ready == 0)
    {
        return RPI_E_MODE;
    }

    t = 0;
    while (SPI_I2S_GetFlagStatus(d->reg, SPI_I2S_FLAG_TXE) == RESET)
    {
        if (++t > BUS_TIMEOUT)
        {
            return RPI_E_TIMEOUT;
        }
    }
    SPI_I2S_SendData(d->reg, out);

    t = 0;
    while (SPI_I2S_GetFlagStatus(d->reg, SPI_I2S_FLAG_RXNE) == RESET)
    {
        if (++t > BUS_TIMEOUT)
        {
            return RPI_E_TIMEOUT;
        }
    }
    if (in != 0)
    {
        *in = (uint8_t)SPI_I2S_ReceiveData(d->reg);
    }
    else
    {
        (void)SPI_I2S_ReceiveData(d->reg);
    }
    return RPI_OK;
}

int rpi_spi_cs(uint8_t bus, uint8_t level)
{
    spi_desc_t *d;
    const rpi_pin_t *p;

    if (bus < 1U || bus > 2U)
    {
        return RPI_E_ARG;
    }
    d = &s_spi[bus - 1U];
    if (d->ready == 0)
    {
        return RPI_E_MODE;
    }

    p = &g_rpi_pin[d->nss];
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
