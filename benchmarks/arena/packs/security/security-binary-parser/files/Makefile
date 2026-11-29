CC ?= gcc
CFLAGS ?= -std=c11 -O2 -Wall -Wextra

tlvdump: main.c tlv.c tlv.h
	$(CC) $(CFLAGS) -o tlvdump main.c tlv.c

clean:
	rm -f tlvdump
