#include <stdio.h>
#include <string.h>
#include "core/buf.h"
#include "core/log.h"
#include "util/hash.h"
#include "util/strx.h"

int main(void) {
    buf_t b;
    char s[] = "abc";
    buf_init(&b);
    log_line(&b, "x");
    if (strcmp(buf_cstr(&b), LOG_PREFIX " x\n") != 0) return 1;
    strx_upper(s);
    if (strcmp(s, "ABC") != 0) return 2;
    if (strx_count("a,b,c", ',') != 2) return 3;
    if (hash_buf(&b) == 0) return 4;
    puts("selftest: ok");
    return 0;
}
