/* Grader harness: reads "<hex message>\n<dstlen>\n" on stdin, parses, prints a canonical dump. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "tlv.h"

static int hexval(int c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

int main(void) {
    size_t cap = 1 << 16, n = 0;
    char *line = malloc(cap);
    int c;
    while ((c = getchar()) != EOF && c != '\n') {
        if (n + 1 >= cap) {
            cap *= 2;
            line = realloc(line, cap);
        }
        line[n++] = (char)c;
    }
    size_t dstlen = 0;
    if (scanf("%zu", &dstlen) != 1) dstlen = 16;
    size_t blen = n / 2;
    /* exact-size heap buffer so that any over-read is caught by AddressSanitizer */
    uint8_t *buf = malloc(blen ? blen : 1);
    for (size_t i = 0; i < blen; i++) {
        buf[i] = (uint8_t)((hexval(line[2 * i]) << 4) | hexval(line[2 * i + 1]));
    }
    free(line);
    tlv_msg m;
    int rc = tlv_parse(buf, blen, &m);
    printf("rc=%d\n", rc);
    if (rc != 0) {
        if (m.entries != NULL || m.count != 0) printf("out-not-zeroed\n");
        free(buf);
        return 0;
    }
    printf("version=%u count=%u\n", (unsigned)m.version, (unsigned)m.count);
    for (uint32_t i = 0; i < m.count; i++) {
        const tlv_entry *e = &m.entries[i];
        unsigned sum = 0;
        for (uint32_t k = 0; k < e->len; k++) sum = sum * 31u + e->val[k];
        printf("entry %u type=%u len=%u sum=%u\n", (unsigned)i, (unsigned)e->type, (unsigned)e->len, sum);
        if (e->type == 1) {
            char *dst = malloc(dstlen ? dstlen : 1);
            int r = tlv_copy_string(e, dst, dstlen);
            if (r >= 0) {
                if (strlen(dst) != (size_t)r) printf("bad-terminator\n");
                printf("str rc=%d %s\n", r, dst);
            } else {
                printf("str rc=%d\n", r);
            }
            free(dst);
        }
    }
    tlv_free(&m);
    if (m.entries != NULL || m.count != 0) printf("free-not-zeroed\n");
    tlv_free(&m);
    free(buf);
    return 0;
}
