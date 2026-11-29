#include <string.h>
#include "app/banner.h"
#include "gen/version.h"
#include "util/strx.h"

void banner_write(buf_t *out) {
    char name[32] = "soma-demo";
    strx_upper(name);
    buf_puts(out, name);
    buf_puts(out, " ");
    buf_puts(out, VERSION_STRING);
    buf_puts(out, "\n");
}
