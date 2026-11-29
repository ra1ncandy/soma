#include "core/log.h"

void log_line(buf_t *out, const char *msg) {
    buf_puts(out, LOG_PREFIX " ");
    buf_puts(out, msg);
    buf_puts(out, "\n");
}
