#ifndef TLV_H
#define TLV_H

#include <stddef.h>
#include <stdint.h>

#define TLV_OK 0
#define TLV_E_TRUNCATED (-1)
#define TLV_E_MALFORMED (-2)
#define TLV_E_TOO_BIG (-3)

#define TLV_MAX_ENTRIES 4096u
#define TLV_MAX_VALUE 1048576u

typedef struct {
    uint8_t type;
    uint32_t len;
    const uint8_t *val; /* points into the buffer given to tlv_parse */
} tlv_entry;

typedef struct {
    uint16_t version;
    uint32_t count;
    tlv_entry *entries; /* count elements; NULL when count is 0 */
} tlv_msg;

int tlv_parse(const uint8_t *buf, size_t len, tlv_msg *out);
void tlv_free(tlv_msg *m);
int tlv_copy_string(const tlv_entry *e, char *dst, size_t dstlen);

#endif
