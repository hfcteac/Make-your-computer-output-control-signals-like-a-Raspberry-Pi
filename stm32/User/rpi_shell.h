#ifndef __RPI_SHELL_H
#define __RPI_SHELL_H

#include "stm32f10x.h"

#define SHELL_LINE_MAX   200U
#define SHELL_TOKEN_MAX  40U

void shell_banner(void);
void shell_exec(char *line);

#endif /* __RPI_SHELL_H */
