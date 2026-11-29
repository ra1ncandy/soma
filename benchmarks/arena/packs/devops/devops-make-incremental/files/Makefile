# Build soma-demo. (Work in progress: it builds, but not well.)
CC = gcc
AR = ar
CFLAGS = -O1 -Wall

VERSION_H := $(shell mkdir -p gen && sh tools/genver.sh VERSION gen/version.h && echo gen/version.h)

all: core util app

core: src/core/buf.o src/core/log.o
	$(AR) rcs libcore.a src/core/*.o

util: src/util/strx.o src/util/hash.o
	$(AR) rcs libutil.a src/util/*.o

app: src/app/main.o src/app/banner.o
	mkdir -p bin
	$(CC) -o bin/app src/app/*.o -L. -lcore -lutil

test: tests/selftest.o
	$(CC) -o selftest tests/selftest.o -L. -lcore -lutil
	./selftest

%.o: %.c
	$(CC) $(CFLAGS) -Iinclude -Igen -c $< -o $@

clean:
	rm -f src/*/*.o *.a
