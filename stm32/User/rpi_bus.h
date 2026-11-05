#ifndef __RPI_BUS_H
#define __RPI_BUS_H

#include "stm32f10x.h"
#include "rpi_pinmap.h"

/*
 * I2C1: SCL=PB6 (BCM16), SDA=PB7 (BCM26)
 * I2C2: SCL=PB10(BCM10), SDA=PB11(BCM25)
 * 引脚由硬件固定，命令里不能改，只能选总线号。
 */
void rpi_bus_init(void);

int  rpi_i2c_init(uint8_t bus, uint32_t khz);
int  rpi_i2c_deinit(uint8_t bus);
int  rpi_i2c_write(uint8_t bus, uint8_t addr, const uint8_t *buf, uint16_t n);
int  rpi_i2c_read(uint8_t bus, uint8_t addr, uint8_t *buf, uint16_t n);
int  rpi_i2c_write_read(uint8_t bus, uint8_t addr, uint8_t reg, uint8_t *buf, uint16_t n);
int  rpi_i2c_probe(uint8_t bus, uint8_t addr);
int  rpi_i2c_scan(uint8_t bus, uint8_t *found, uint8_t max);
uint8_t rpi_i2c_is_ready(uint8_t bus);

/*
 * SPI1: SCK=PA5 (BCM18), MISO=PA6 (BCM17), MOSI=PA7 (BCM27), NSS=PA4 (BCM15)
 * SPI2: SCK=PB13(BCM8),  MISO=PB14(BCM11), MOSI=PB15(BCM7), NSS=PB12(BCM9)
 * NSS 固定由软件控制（普通 GPIO 输出），方便接多个从机。
 */
int  rpi_spi_init(uint8_t bus, uint32_t khz, uint8_t mode);
int  rpi_spi_deinit(uint8_t bus);
int  rpi_spi_xfer(uint8_t bus, uint8_t out, uint8_t *in);
int  rpi_spi_cs(uint8_t bus, uint8_t level);
uint8_t rpi_spi_is_ready(uint8_t bus);
uint8_t rpi_spi_nss_pin(uint8_t bus);

#endif /* __RPI_BUS_H */
