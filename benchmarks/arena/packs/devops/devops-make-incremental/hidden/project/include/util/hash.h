#ifndef UTIL_HASH_H
#define UTIL_HASH_H
#include "core/buf.h"
#define HASH_SEED 5381u
unsigned hash_buf(const buf_t *b);
#endif
