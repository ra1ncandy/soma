#include "util/hash.h"

unsigned hash_buf(const buf_t *b) {
    unsigned h = HASH_SEED;
    for (size_t i = 0; i < b->len; i++) h = h * 33u + (unsigned char)b->data[i];
    return h;
}
