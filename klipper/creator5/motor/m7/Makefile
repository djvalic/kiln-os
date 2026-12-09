# SPDX-License-Identifier: GPL-3.0-or-later
# Cortex-M7 build of SimpleFOC + Kiln's shim + the per-motor loop
# (foc_loop.cpp), linked as Klipper links its firmware: -nostdlib with
# libgcc and newlib-nano's libc (plus libm, which Klipper doesn't link:
# SimpleFOC calls fmod), --gc-sections, no exception tables.
# tools/test_creator5_simplefoc.sh calls it with SIMPLEFOC=<checkout dir>.
#
# Klipper's flags for an M7 (src/stm32/Makefile, CONFIG_MACH_STM32H7) are
# -mcpu=cortex-m7 -mthumb -O2 -ffunction-sections -fdata-sections, with
# the default soft-float ABI. FLOAT_ABI=hard (the default here) uses the
# GD32H7's double-precision FPU with the hard-float ABI; FLOAT_ABI=softfp
# uses the FPU but links with Klipper's soft-float objects.
SIMPLEFOC ?= $(error set SIMPLEFOC=<checkout dir>)
OUT ?= build
CROSS ?= arm-none-eabi-
CXX := $(CROSS)g++
CC := $(CROSS)gcc
AR := $(CROSS)ar
FLOAT_ABI ?= hard
CPU := -mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16 -mfloat-abi=$(FLOAT_ABI)
COMMON := $(CPU) -O2 -g -ffunction-sections -fdata-sections -DSIMPLEFOC_DISABLE_DEBUG
CXXFLAGS := $(COMMON) -fno-threadsafe-statics -fno-use-cxa-atexit
CFLAGS := $(COMMON) -std=gnu11 -Wall

all: $(OUT)/foc_loop.elf

include ../simplefoc.mk

$(OUT)/foc_loop.elf: foc_loop.cpp foc_loop.h backend.c m7.ld $(OUT)/libsimplefoc.a
	$(CXX) $(FLAGS) $(CXXFLAGS) -c foc_loop.cpp -o $(OUT)/foc_loop.o
	$(CC) $(CFLAGS) -I$(SHIM) -c backend.c -o $(OUT)/backend.o
	$(CC) $(CPU) -nostdlib -Wl,--gc-sections -T m7.ld -Wl,-u,foc_m7_step \
		-Wl,-Map,$(OUT)/foc_loop.map $(OUT)/foc_loop.o $(OUT)/backend.o \
		$(OUT)/libsimplefoc.a -lm -lc_nano -lgcc -o $@

.PHONY: all
