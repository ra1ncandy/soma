#include "util/strx.h"

void strx_upper(char *s) {
    for (; *s; s++)
        if (*s >= 'a' && *s <= 'z') *s -= 32;
}

int strx_count(const char *s, char c) {
    int n = 0;
    for (; *s; s++) n += (*s == c);
    return n;
}
