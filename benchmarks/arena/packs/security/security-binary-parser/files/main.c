/* Demo tool: print the entries of a TLV message read from a file. */
#include <stdio.h>
#include <stdlib.h>

#include "tlv.h"

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s FILE\n", argv[0]);
        return 2;
    }
    FILE *f = fopen(argv[1], "rb");
    if (f == NULL) {
        perror(argv[1]);
        return 2;
    }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *buf = malloc(n > 0 ? (size_t)n : 1);
    if (buf == NULL || fread(buf, 1, (size_t)n, f) != (size_t)n) {
        fprintf(stderr, "read failed\n");
        return 2;
    }
    fclose(f);
    tlv_msg m;
    int rc = tlv_parse(buf, (size_t)n, &m);
    if (rc != TLV_OK) {
        fprintf(stderr, "parse error %d\n", rc);
        free(buf);
        return 1;
    }
    for (uint32_t i = 0; i < m.count; i++) {
        printf("%u: type=%u len=%u\n", i, m.entries[i].type, m.entries[i].len);
    }
    tlv_free(&m);
    free(buf);
    return 0;
}
