#ifndef CORE_BUF_H
#define CORE_BUF_H
#include <stddef.h>
#define BUF_CAP 128
typedef struct { char data[BUF_CAP]; size_t len; } buf_t;
void buf_init(buf_t *b);
int buf_puts(buf_t *b, const char *s);
const char *buf_cstr(const buf_t *b);
#endif
