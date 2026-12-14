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

all: $(OUT)/foc_loop.elf $(OUT)/stepglue.elf $(OUT)/stagec.elf

include ../simplefoc.mk

$(OUT)/foc_loop.elf: foc_loop.cpp foc_loop.h backend.c m7.ld $(OUT)/libsimplefoc.a
	$(CXX) $(FLAGS) $(CXXFLAGS) -c foc_loop.cpp -o $(OUT)/foc_loop.o
	$(CC) $(CFLAGS) -I$(SHIM) -c backend.c -o $(OUT)/backend.o
	$(CC) $(CPU) -nostdlib -Wl,--gc-sections -T m7.ld -Wl,-u,foc_m7_step \
		-Wl,-Map,$(OUT)/foc_loop.map $(OUT)/foc_loop.o $(OUT)/backend.o \
		$(OUT)/libsimplefoc.a -lm -lc_nano -lgcc -o $@

# The step glue (../stepglue) for three motors on a stand-in board
# (stepglue_m7.c): its size, no static constructors (m7.ld), and with
# count_cycles.py the cost of stepglue_control(). Its C as Klipper compiles
# C (Makefile line 32-36: -flto=auto -fwhole-program
# -fno-use-linker-plugin): a C symbol the C++ objects need without
# STEPGLUE_VISIBLE fails the link.
LTO := -flto=auto -fwhole-program -fno-use-linker-plugin
GLUE := ../stepglue
GLUE_HDR := $(wildcard $(GLUE)/*.h)
$(OUT)/stepglue.elf: $(GLUE)/stepglue.c $(GLUE)/stepglue_foc.cpp $(GLUE)/stepglue_cxxrt.cpp \
		stepglue_m7.c $(GLUE_HDR) m7.ld $(OUT)/libsimplefoc.a
	$(CC) $(CFLAGS) $(LTO) -Wextra -Werror -I$(GLUE) -c $(GLUE)/stepglue.c -o $(OUT)/stepglue.o
	$(CC) $(CFLAGS) $(LTO) -Wextra -Werror -I$(GLUE) -c stepglue_m7.c -o $(OUT)/stepglue_m7.o
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) -c $(GLUE)/stepglue_foc.cpp -o $(OUT)/stepglue_foc.o
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) -c $(GLUE)/stepglue_cxxrt.cpp -o $(OUT)/stepglue_cxxrt.o
	$(CC) $(CPU) -O2 $(LTO) -nostdlib -Wl,--gc-sections -T m7.ld -Wl,--entry=sg_m7_setup \
		-Wl,-Map,$(OUT)/stepglue.map $(OUT)/stepglue.o $(OUT)/stepglue_m7.o \
		$(OUT)/stepglue_foc.o $(OUT)/stepglue_cxxrt.o $(OUT)/libsimplefoc.a -lm -lc_nano -lgcc -o $@

.PHONY: all

# The same with stage C (../stagec, docs/creator5/stagec.md): the glue
# built with STEPGLUE_STAGEC, the hybrid's C as Klipper compiles C, its
# SimpleFOC side with SimpleFOC
STAGEC := ../stagec
STAGEC_HDR := $(wildcard $(STAGEC)/*.h)
$(OUT)/stagec.elf: $(GLUE)/stepglue.c $(GLUE)/stepglue_foc.cpp $(GLUE)/stepglue_cxxrt.cpp \
		$(STAGEC)/stagec.c $(STAGEC)/stagec_foc.cpp stepglue_m7.c $(GLUE_HDR) $(STAGEC_HDR) m7.ld \
		$(OUT)/libsimplefoc.a
	$(CC) $(CFLAGS) $(LTO) -Wextra -Werror -DSTEPGLUE_STAGEC=1 -I$(GLUE) -I$(STAGEC) \
		-c $(GLUE)/stepglue.c -o $(OUT)/stepglue_c.o
	$(CC) $(CFLAGS) $(LTO) -Wextra -Werror -I$(GLUE) -c $(STAGEC)/stagec.c -o $(OUT)/stagec.o
	$(CC) $(CFLAGS) $(LTO) -Wextra -Werror -DSTEPGLUE_STAGEC=1 -I$(GLUE) -I$(STAGEC) \
		-c stepglue_m7.c -o $(OUT)/stepglue_m7_c.o
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) -c $(GLUE)/stepglue_foc.cpp -o $(OUT)/stepglue_foc.o
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) -c $(GLUE)/stepglue_cxxrt.cpp -o $(OUT)/stepglue_cxxrt.o
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) -I$(STAGEC) -c $(STAGEC)/stagec_foc.cpp -o $(OUT)/stagec_foc.o
	$(CC) $(CPU) -O2 $(LTO) -nostdlib -Wl,--gc-sections -T m7.ld -Wl,--entry=sg_m7_setup \
		-Wl,-Map,$(OUT)/stagec.map $(OUT)/stepglue_c.o $(OUT)/stagec.o $(OUT)/stepglue_m7_c.o \
		$(OUT)/stepglue_foc.o $(OUT)/stepglue_cxxrt.o $(OUT)/stagec_foc.o $(OUT)/libsimplefoc.a \
		-lm -lc_nano -lgcc -o $@
