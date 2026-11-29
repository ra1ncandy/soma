#include <string.h>
#include "core/buf.h"

void buf_init(buf_t *b) { b->len = 0; b->data[0] = 0; }

int buf_puts(buf_t *b, const char *s) {
    size_t n = strlen(s);
    if (b->len + n >= BUF_CAP) return -1;
    memcpy(b->data + b->len, s, n + 1);
    b->len += n;
    return 0;
}

const char *buf_cstr(const buf_t *b) { return b->data; }
