#ifndef CORE_LOG_H
#define CORE_LOG_H
#include "core/buf.h"
#define LOG_PREFIX "[soma]"
void log_line(buf_t *out, const char *msg);
#endif
