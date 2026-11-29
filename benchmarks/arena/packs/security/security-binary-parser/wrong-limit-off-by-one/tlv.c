#include "tlv.h"

#include <stdlib.h>
#include <string.h>

static uint16_t rd16(const uint8_t *p) {
    return (uint16_t)((p[0] << 8) | p[1]);
}

static uint32_t rd32(const uint8_t *p) {
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

int tlv_parse(const uint8_t *buf, size_t len, tlv_msg *out) {
    memset(out, 0, sizeof *out);
    if (buf == NULL || len < 10) {
        return TLV_E_TRUNCATED;
    }
    if (memcmp(buf, "TLV1", 4) != 0) {
        return TLV_E_MALFORMED;
    }
    uint16_t version = rd16(buf + 4);
    if (version != 1) {
        return TLV_E_MALFORMED;
    }
    uint32_t count = rd32(buf + 6);
    if (count > TLV_MAX_ENTRIES) {
        return TLV_E_TOO_BIG;
    }
    tlv_entry *entries = NULL;
    if (count > 0) {
        entries = calloc(count, sizeof *entries);
        if (entries == NULL) {
            return TLV_E_TOO_BIG;
        }
    }
    size_t off = 10;
    for (uint32_t i = 0; i < count; i++) {
        if (len - off < 5) {
            free(entries);
            return TLV_E_TRUNCATED;
        }
        uint8_t type = buf[off];
        uint32_t vlen = rd32(buf + off + 1);
        off += 5;
        if (vlen >= TLV_MAX_VALUE) {
            free(entries);
            return TLV_E_TOO_BIG;
        }
        if (len - off < (size_t)vlen) {
            free(entries);
            return TLV_E_TRUNCATED;
        }
        entries[i].type = type;
        entries[i].len = vlen;
        entries[i].val = buf + off;
        off += vlen;
    }
    if (off != len) {
        free(entries);
        return TLV_E_MALFORMED;
    }
    out->version = version;
    out->count = count;
    out->entries = entries;
    return TLV_OK;
}

void tlv_free(tlv_msg *m) {
    free(m->entries);
    memset(m, 0, sizeof *m);
}

int tlv_copy_string(const tlv_entry *e, char *dst, size_t dstlen) {
    if (dstlen == 0 || (size_t)e->len >= dstlen) {
        return TLV_E_TOO_BIG;
    }
    if (e->len > 0 && memchr(e->val, '\0', e->len) != NULL) {
        return TLV_E_MALFORMED;
    }
    if (e->len > 0) {
        memcpy(dst, e->val, e->len);
    }
    dst[e->len] = '\0';
    return (int)e->len;
}
