#include <stdio.h>
#include "app/banner.h"
#include "core/log.h"
#include "gen/version.h"
#include "util/hash.h"
#include "util/strx.h"

int main(void) {
    buf_t b;
    buf_init(&b);
    log_line(&b, "starting");
    banner_write(&b);
    fputs(buf_cstr(&b), stdout);
    printf("lines=%d major=%d hash=%u\n", strx_count(buf_cstr(&b), '\n'), VERSION_MAJOR, hash_buf(&b));
    return 0;
}
