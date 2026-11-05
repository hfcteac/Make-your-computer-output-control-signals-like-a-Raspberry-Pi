#include "rpi_shell.h"
#include "rpi_pinmap.h"
#include "rpi_io.h"
#include "rpi_bus.h"
#include "bsp_uart.h"
#include <stdio.h>
#include <string.h>

#define FW_NAME     "RPi-GPIO-Emu"
#define FW_VERSION  "1.0.0"

/* ---------------- 小工具 ---------------- */
static uint8_t streq_ci(const char *a, const char *b)
{
    char ca;
    char cb;

    while (*a != 0 && *b != 0)
    {
        ca = *a;
        cb = *b;
        if (ca >= 'a' && ca <= 'z')
        {
            ca = (char)(ca - 32);
        }
        if (cb >= 'a' && cb <= 'z')
        {
            cb = (char)(cb - 32);
        }
        if (ca != cb)
        {
            return 0;
        }
        a++;
        b++;
    }
    return (uint8_t)((*a == 0 && *b == 0) ? 1U : 0U);
}

/* 支持十进制与 0x 前缀十六进制 */
static uint8_t parse_u32(const char *s, uint32_t *out)
{
    uint32_t v    = 0;
    uint8_t  base = 10U;
    uint8_t  any  = 0;
    uint8_t  d;

    if (s == 0 || *s == 0)
    {
        return 0;
    }
    if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X'))
    {
        base = 16U;
        s += 2;
        if (*s == 0)
        {
            return 0;
        }
    }

    while (*s != 0)
    {
        if (*s >= '0' && *s <= '9')
        {
            d = (uint8_t)(*s - '0');
        }
        else if (base == 16U && *s >= 'a' && *s <= 'f')
        {
            d = (uint8_t)(*s - 'a' + 10);
        }
        else if (base == 16U && *s >= 'A' && *s <= 'F')
        {
            d = (uint8_t)(*s - 'A' + 10);
        }
        else
        {
            return 0;
        }
        v = v * base + d;
        any = 1;
        s++;
    }

    *out = v;
    return any;
}

static const char *err_str(int rc)
{
    switch (rc)
    {
    case RPI_E_PIN:       return "PIN";
    case RPI_E_ARG:       return "ARG";
    case RPI_E_MODE:      return "MODE";
    case RPI_E_BUSY:      return "BUSY";
    case RPI_E_CONFLICT:  return "CONFLICT";
    case RPI_E_NOSUPPORT: return "NOSUPPORT";
    case RPI_E_TIMEOUT:   return "TIMEOUT";
    case RPI_E_NACK:      return "NACK";
    case RPI_E_NOMEM:     return "NOMEM";
    default:              return "FAIL";
    }
}

static void reply_rc(int rc)
{
    if (rc == RPI_OK)
    {
        printf("OK\r\n");
    }
    else
    {
        printf("ERR %s\r\n", err_str(rc));
    }
}

static void reply_ok_num(uint32_t v)
{
    printf("OK %u\r\n", (unsigned int)v);
}

/* ---------------- HELP / INFO / PINS ---------------- */
static void cmd_help(void)
{
    printf("OK+\r\n");
    printf("  PIN <n> MODE IN|OUT|OD|PU|PD|AIN|FREE\r\n");
    printf("  PIN <n> SET <0|1> | GET | TOGGLE | CAP\r\n");
    printf("  ADC <n>\r\n");
    printf("  PWM <n> <freq_hz> <duty_0_1000>  |  PWM <n> STOP\r\n");
    printf("  EXTI <n> RISE|FALL|BOTH|OFF\r\n");
    printf("  LED ON|OFF|TOGGLE|GET      (PC13 onboard LED)\r\n");
    printf("  I2C <1|2> INIT <khz> | DEINIT | SCAN\r\n");
    printf("  I2C <1|2> W <addr> <b0> [b1..]  |  R <addr> <cnt>\r\n");
    printf("  I2C <1|2> WR <addr> <reg> <cnt>\r\n");
    printf("  SPI <1|2> INIT <khz> <mode0-3> | DEINIT | CS <0|1>\r\n");
    printf("  SPI <1|2> XFER <b0> [b1..]\r\n");
    printf("  PINS | INFO | RESET | HELP\r\n");
    printf("  n = BCM GPIO 0..27, numbers accept 0x prefix\r\n");
    printf("END\r\n");
}

static void cmd_info(void)
{
    printf("OK+\r\n");
    printf("  fw       %s %s\r\n", FW_NAME, FW_VERSION);
    printf("  sysclk   %u\r\n", (unsigned int)(SystemCoreClock / 1000000UL));
    printf("  pins     %u\r\n", (unsigned int)RPI_PIN_COUNT);
    printf("  uart     USART1 115200 8N1 PA9/PA10\r\n");
    printf("  i2c1     BCM16=SCL BCM26=SDA\r\n");
    printf("  i2c2     BCM10=SCL BCM25=SDA\r\n");
    printf("  spi1     BCM18=SCK BCM17=MISO BCM27=MOSI BCM15=NSS\r\n");
    printf("  spi2     BCM8=SCK BCM11=MISO BCM7=MOSI BCM9=NSS\r\n");
    printf("  evt_drop %u\r\n", (unsigned int)rpi_event_dropped());
    printf("END\r\n");
}

static void cmd_pins(void)
{
    uint8_t i;
    uint8_t owner;

    printf("OK+\r\n");
    for (i = 0; i < RPI_PIN_COUNT; i++)
    {
        owner = rpi_get_owner(i);
        if (owner != RPI_OWNER_NONE)
        {
            printf("  %2u %-5s %-4s owner=%u\r\n",
                   (unsigned int)i,
                   g_rpi_pin[i].name,
                   rpi_mode_name(rpi_get_mode(i)),
                   (unsigned int)owner);
        }
        else
        {
            printf("  %2u %-5s %s\r\n",
                   (unsigned int)i,
                   g_rpi_pin[i].name,
                   rpi_mode_name(rpi_get_mode(i)));
        }
    }
    printf("END\r\n");
}

/* ---------------- PIN ---------------- */
static int mode_from_str(const char *s)
{
    if (streq_ci(s, "IN"))     { return (int)RPI_MODE_IN;   }
    if (streq_ci(s, "OUT"))    { return (int)RPI_MODE_OUT;  }
    if (streq_ci(s, "OD"))     { return (int)RPI_MODE_OD;   }
    if (streq_ci(s, "PU"))     { return (int)RPI_MODE_PU;   }
    if (streq_ci(s, "PD"))     { return (int)RPI_MODE_PD;   }
    if (streq_ci(s, "AIN"))    { return (int)RPI_MODE_AIN;  }
    if (streq_ci(s, "ANALOG")) { return (int)RPI_MODE_AIN;  }
    if (streq_ci(s, "FREE"))   { return (int)RPI_MODE_FREE; }
    return -1;
}

static void cmd_pin(char **t, uint8_t n)
{
    uint32_t bcm;
    uint32_t v;
    uint8_t  lv;
    const rpi_pin_t *p;
    int      rc;

    if (n < 3U || parse_u32(t[1], &bcm) == 0 || bcm >= RPI_PIN_COUNT)
    {
        reply_rc(RPI_E_ARG);
        return;
    }

    if (streq_ci(t[2], "MODE"))
    {
        if (n < 4U)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        rc = mode_from_str(t[3]);
        if (rc < 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        reply_rc(rpi_set_mode((uint8_t)bcm, (rpi_mode_t)rc));
        return;
    }

    if (streq_ci(t[2], "SET"))
    {
        if (n < 4U || parse_u32(t[3], &v) == 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        reply_rc(rpi_write((uint8_t)bcm, (uint8_t)(v ? 1U : 0U)));
        return;
    }

    if (streq_ci(t[2], "GET"))
    {
        rc = rpi_read((uint8_t)bcm, &lv);
        if (rc != RPI_OK)
        {
            reply_rc(rc);
            return;
        }
        reply_ok_num(lv);
        return;
    }

    if (streq_ci(t[2], "TOGGLE"))
    {
        reply_rc(rpi_toggle((uint8_t)bcm));
        return;
    }

    /* PIN <n> CAP：查询该脚具备哪些硬件能力 */
    if (streq_ci(t[2], "CAP"))
    {
        p = &g_rpi_pin[bcm];
        printf("OK %s", p->name);
        if (p->adc != 0xFF)
        {
            printf(" adc=ADC_IN%u", (unsigned int)p->adc);
        }
        if (p->tim != 0)
        {
            printf(" pwm=TIM%u_CH%u", (unsigned int)p->tim,
                   (unsigned int)p->tim_ch);
        }
        printf(" exti=%u", (unsigned int)p->exti);
        if (p->jtag)
        {
            printf(" jtag(need SWJ_JTAGDisable)");
        }
        printf("\r\n");
        return;
    }

    reply_rc(RPI_E_ARG);
}

/* ---------------- ADC ---------------- */
static void cmd_adc(char **t, uint8_t n)
{
    uint32_t bcm;
    uint16_t val = 0;
    int      rc;

    if (n < 2U || parse_u32(t[1], &bcm) == 0 || bcm >= RPI_PIN_COUNT)
    {
        reply_rc(RPI_E_ARG);
        return;
    }

    rc = rpi_adc_read((uint8_t)bcm, &val);
    if (rc != RPI_OK)
    {
        reply_rc(rc);
        return;
    }
    reply_ok_num(val);
}

/* ---------------- PWM ---------------- */
static void cmd_pwm(char **t, uint8_t n)
{
    uint32_t bcm;
    uint32_t freq;
    uint32_t duty;

    if (n < 3U || parse_u32(t[1], &bcm) == 0 || bcm >= RPI_PIN_COUNT)
    {
        reply_rc(RPI_E_ARG);
        return;
    }

    if (streq_ci(t[2], "STOP"))
    {
        reply_rc(rpi_pwm_stop((uint8_t)bcm));
        return;
    }

    /* PWM <n> <freq> <duty_0_1000> 一共 4 个 token */
    if (n < 4U || parse_u32(t[2], &freq) == 0 || parse_u32(t[3], &duty) == 0)
    {
        reply_rc(RPI_E_ARG);
        return;
    }
    if (duty > 1000U)
    {
        reply_rc(RPI_E_ARG);
        return;
    }

    reply_rc(rpi_pwm_set((uint8_t)bcm, freq, (uint16_t)duty));
}

/* ---------------- EXTI ---------------- */
static void cmd_exti(char **t, uint8_t n)
{
    uint32_t bcm;
    uint8_t  edge;

    if (n < 3U || parse_u32(t[1], &bcm) == 0 || bcm >= RPI_PIN_COUNT)
    {
        reply_rc(RPI_E_ARG);
        return;
    }

    if (streq_ci(t[2], "RISE"))
    {
        edge = RPI_EDGE_RISE;
    }
    else if (streq_ci(t[2], "FALL"))
    {
        edge = RPI_EDGE_FALL;
    }
    else if (streq_ci(t[2], "BOTH"))
    {
        edge = RPI_EDGE_BOTH;
    }
    else if (streq_ci(t[2], "OFF"))
    {
        edge = RPI_EDGE_NONE;
    }
    else
    {
        reply_rc(RPI_E_ARG);
        return;
    }

    reply_rc(rpi_exti_set((uint8_t)bcm, edge));
}

/* ---------------- 板载 LED (PC13) ---------------- */
static void cmd_led(char **t, uint8_t n)
{
    if (n < 2U)
    {
        reply_ok_num(rpi_led_get());
        return;
    }

    if (streq_ci(t[1], "ON") || streq_ci(t[1], "1"))
    {
        rpi_led_set(1U);
        reply_rc(RPI_OK);
    }
    else if (streq_ci(t[1], "OFF") || streq_ci(t[1], "0"))
    {
        rpi_led_set(0U);
        reply_rc(RPI_OK);
    }
    else if (streq_ci(t[1], "TOGGLE"))
    {
        reply_ok_num(rpi_led_toggle());
    }
    else if (streq_ci(t[1], "GET"))
    {
        reply_ok_num(rpi_led_get());
    }
    else
    {
        reply_rc(RPI_E_ARG);
    }
}

/* ---------------- I2C ---------------- */
static void cmd_i2c(char **t, uint8_t n)
{
    /* 缓冲区放静态区，省 48 字节栈 */
    static uint8_t buf[32];
    static uint8_t found[16];
    uint32_t bus;
    uint32_t addr;
    uint32_t val;
    uint32_t cnt;
    uint8_t  i;
    int      rc;
    int      num;

    if (n < 3U || parse_u32(t[1], &bus) == 0 || bus < 1U || bus > 2U)
    {
        reply_rc(RPI_E_ARG);
        return;
    }

    if (streq_ci(t[2], "INIT"))
    {
        val = 100U;
        if (n >= 4U && parse_u32(t[3], &val) == 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        reply_rc(rpi_i2c_init((uint8_t)bus, val));
        return;
    }

    if (streq_ci(t[2], "DEINIT"))
    {
        reply_rc(rpi_i2c_deinit((uint8_t)bus));
        return;
    }

    if (streq_ci(t[2], "SCAN"))
    {
        num = rpi_i2c_scan((uint8_t)bus, found, (uint8_t)sizeof(found));
        if (num < 0)
        {
            reply_rc(num);
            return;
        }
        printf("OK %d", num);
        for (i = 0; i < (uint8_t)num && i < (uint8_t)sizeof(found); i++)
        {
            printf(" 0x%02X", (unsigned int)found[i]);
        }
        printf("\r\n");
        return;
    }

    if (streq_ci(t[2], "W"))
    {
        if (n < 5U || parse_u32(t[3], &addr) == 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        if ((uint8_t)(n - 4U) > (uint8_t)sizeof(buf))
        {
            reply_rc(RPI_E_NOMEM);
            return;
        }
        for (i = 0; i < (uint8_t)(n - 4U); i++)
        {
            if (parse_u32(t[4U + i], &val) == 0)
            {
                reply_rc(RPI_E_ARG);
                return;
            }
            buf[i] = (uint8_t)val;
        }
        reply_rc(rpi_i2c_write((uint8_t)bus, (uint8_t)addr, buf,
                               (uint16_t)(n - 4U)));
        return;
    }

    if (streq_ci(t[2], "R"))
    {
        if (n < 5U || parse_u32(t[3], &addr) == 0 || parse_u32(t[4], &cnt) == 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        if (cnt == 0U || cnt > (uint32_t)sizeof(buf))
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        rc = rpi_i2c_read((uint8_t)bus, (uint8_t)addr, buf, (uint16_t)cnt);
        if (rc != RPI_OK)
        {
            reply_rc(rc);
            return;
        }
        printf("OK");
        for (i = 0; i < (uint8_t)cnt; i++)
        {
            printf(" 0x%02X", (unsigned int)buf[i]);
        }
        printf("\r\n");
        return;
    }

    if (streq_ci(t[2], "WR"))
    {
        if (n < 6U || parse_u32(t[3], &addr) == 0 ||
            parse_u32(t[4], &val) == 0 || parse_u32(t[5], &cnt) == 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        if (cnt == 0U || cnt > (uint32_t)sizeof(buf))
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        rc = rpi_i2c_write_read((uint8_t)bus, (uint8_t)addr, (uint8_t)val,
                                buf, (uint16_t)cnt);
        if (rc != RPI_OK)
        {
            reply_rc(rc);
            return;
        }
        printf("OK");
        for (i = 0; i < (uint8_t)cnt; i++)
        {
            printf(" 0x%02X", (unsigned int)buf[i]);
        }
        printf("\r\n");
        return;
    }

    reply_rc(RPI_E_ARG);
}

/* ---------------- SPI ---------------- */
static void cmd_spi(char **t, uint8_t n)
{
    uint32_t bus;
    uint32_t khz;
    uint32_t mode;
    uint32_t val;
    uint8_t  i;
    uint8_t  rx;
    int      rc;

    if (n < 3U || parse_u32(t[1], &bus) == 0 || bus < 1U || bus > 2U)
    {
        reply_rc(RPI_E_ARG);
        return;
    }

    if (streq_ci(t[2], "INIT"))
    {
        khz  = 1000U;
        mode = 0U;
        if (n >= 4U && parse_u32(t[3], &khz) == 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        if (n >= 5U && parse_u32(t[4], &mode) == 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        if (mode > 3U)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        reply_rc(rpi_spi_init((uint8_t)bus, khz, (uint8_t)mode));
        return;
    }

    if (streq_ci(t[2], "DEINIT"))
    {
        reply_rc(rpi_spi_deinit((uint8_t)bus));
        return;
    }

    if (streq_ci(t[2], "CS"))
    {
        if (n < 4U || parse_u32(t[3], &val) == 0)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        reply_rc(rpi_spi_cs((uint8_t)bus, (uint8_t)(val ? 1U : 0U)));
        return;
    }

    if (streq_ci(t[2], "XFER"))
    {
        if (n < 4U)
        {
            reply_rc(RPI_E_ARG);
            return;
        }
        printf("OK");
        for (i = 3U; i < n; i++)
        {
            if (parse_u32(t[i], &val) == 0)
            {
                printf("\r\n");
                reply_rc(RPI_E_ARG);
                return;
            }
            rc = rpi_spi_xfer((uint8_t)bus, (uint8_t)val, &rx);
            if (rc != RPI_OK)
            {
                printf("\r\n");
                reply_rc(rc);
                return;
            }
            printf(" 0x%02X", (unsigned int)rx);
        }
        printf("\r\n");
        return;
    }

    reply_rc(RPI_E_ARG);
}

/* ---------------- 命令分发 ---------------- */
void shell_banner(void)
{
    printf("\r\n%s %s ready\r\n", FW_NAME, FW_VERSION);
    printf("sysclk %u MHz, %u GPIO (BCM0..BCM27), type HELP\r\n",
           (unsigned int)(SystemCoreClock / 1000000UL),
           (unsigned int)RPI_PIN_COUNT);
}

void shell_exec(char *line)
{
    /* 放静态区：shell_exec 不会被递归调用，没必要吃 160 字节栈 */
    static char *t[SHELL_TOKEN_MAX];
    uint8_t n = 0;
    char   *p = line;

    while (*p != 0 && n < SHELL_TOKEN_MAX)
    {
        while (*p == ' ' || *p == '\t')
        {
            p++;
        }
        if (*p == 0)
        {
            break;
        }
        t[n] = p;
        n++;
        while (*p != 0 && *p != ' ' && *p != '\t')
        {
            p++;
        }
        if (*p != 0)
        {
            *p = 0;
            p++;
        }
    }

    if (n == 0)
    {
        return;
    }

    if (streq_ci(t[0], "PIN"))
    {
        cmd_pin(t, n);
    }
    else if (streq_ci(t[0], "ADC"))
    {
        cmd_adc(t, n);
    }
    else if (streq_ci(t[0], "PWM"))
    {
        cmd_pwm(t, n);
    }
    else if (streq_ci(t[0], "EXTI"))
    {
        cmd_exti(t, n);
    }
    else if (streq_ci(t[0], "LED"))
    {
        cmd_led(t, n);
    }
    else if (streq_ci(t[0], "I2C"))
    {
        cmd_i2c(t, n);
    }
    else if (streq_ci(t[0], "SPI"))
    {
        cmd_spi(t, n);
    }
    else if (streq_ci(t[0], "PINS"))
    {
        cmd_pins();
    }
    else if (streq_ci(t[0], "INFO"))
    {
        cmd_info();
    }
    else if (streq_ci(t[0], "HELP"))
    {
        cmd_help();
    }
    else if (streq_ci(t[0], "RESET"))
    {
        printf("OK\r\n");
        NVIC_SystemReset();
    }
    else
    {
        reply_rc(RPI_E_ARG);
    }
}
