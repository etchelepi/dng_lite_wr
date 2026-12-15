# dng_lite_wr: a small DNG writer in plain C, with no dependencies.
#
#   make              Windows DLL (MinGW-w64)      -> ../dng_lite_wr/dng_lite_wr.dll
#   make linux        Linux shared library (gcc)   -> ../dng_lite_wr/dng_lite_wr.so
#   make DEBUG=1 ...  any target with debug info and DNG_LITE_WR_DEBUG (write_linear_dng prints a hex dump)
#   make test         C test program: dng_lite_wr_test.exe [OUT_PREFIX] writes two test DNGs and checks them
#   make linux_test   the same test program on Linux: ./dng_lite_wr_test [OUT_PREFIX]
#                     (Python tests: python tests/test_dng_layout.py and python tests/test_tag_ids.py)
#   make clean
#
# The library goes into the Python package folder (../dng_lite_wr), where the dng_lite_wr package loads it.

CC        = x86_64-w64-mingw32-gcc
LINUX_CC  = gcc

CFLAGS    = -Wall -Wextra -O3
ifeq ($(DEBUG),1)
CFLAGS   += -g -DDNG_LITE_WR_DEBUG
else
# Strip symbols and debug info from release builds
LDSTRIP   = -s
endif

PKG       = ../dng_lite_wr
TESTS     = ../tests
SRCS      = dng_lite_wr.c
HEADERS   = dng_lite_wr.h dng_defs.h dng_tags.h

WIN_DLL   = $(PKG)/dng_lite_wr.dll
LINUX_SO  = $(PKG)/dng_lite_wr.so

default: win

win: $(WIN_DLL)

linux: $(LINUX_SO)

$(WIN_DLL): $(SRCS) $(HEADERS)
	$(CC) $(CFLAGS) -shared $(SRCS) -o $@ -static $(LDSTRIP)

$(LINUX_SO): $(SRCS) $(HEADERS)
	$(LINUX_CC) $(CFLAGS) -shared -fPIC $(SRCS) -o $@ $(LDSTRIP)

test: dng_lite_wr_test.exe

dng_lite_wr_test.exe: $(TESTS)/dng_lite_wr_test.c $(SRCS) $(HEADERS)
	$(CC) $(CFLAGS) -I. $(TESTS)/dng_lite_wr_test.c $(SRCS) -o $@ -static

linux_test: dng_lite_wr_test

dng_lite_wr_test: $(TESTS)/dng_lite_wr_test.c $(SRCS) $(HEADERS)
	$(LINUX_CC) $(CFLAGS) -I. $(TESTS)/dng_lite_wr_test.c $(SRCS) -o $@

clean:
	$(RM) $(WIN_DLL) $(LINUX_SO) dng_lite_wr_test.exe dng_lite_wr_test

.PHONY: default win linux test linux_test clean
