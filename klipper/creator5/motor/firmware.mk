# SPDX-License-Identifier: GPL-3.0-or-later
# The step glue's C++ side and SimpleFOC for Klipper's main board firmware
# (docs/creator5/stepglue.md, "Wiring"). Klipper's build calls this (MCU
# patch creator5/0012, src/stm32/Makefile) with its own CPU flags, so the
# objects match the firmware's float ABI; the glue's C (stepglue.c,
# stepglue_klipper.c) Klipper compiles itself.
#
#   make -f firmware.mk OUT=<dir> SIMPLEFOC=<checkout> CPU="<-mcpu... flags>"
#     [CROSS=arm-none-eabi-]
#
# Output: $(OUT)/stepglue_foc.o, $(OUT)/stepglue_cxxrt.o, $(OUT)/stagec_foc.o (linked as
# objects: SimpleFOC's vtables need __cxa_pure_virtual) and
# $(OUT)/libsimplefoc.a (SimpleFOC, pinned and patched, with Kiln's shim).
# Flags as docs/creator5/simplefoc.md section 4 and m7/Makefile: C++17, no
# exceptions, RTTI, thread-safe statics or atexit; no static constructors
# (Klipper's link script refuses them).
SIMPLEFOC ?= $(error set SIMPLEFOC=<SimpleFOC checkout dir>)
OUT ?= $(error set OUT=<output dir>)
CPU ?= $(error set CPU=<the firmware's -mcpu/-mfpu/-mfloat-abi flags>)
CROSS ?= arm-none-eabi-
CXX := $(CROSS)g++
AR := $(CROSS)ar
CXXFLAGS := $(CPU) -O2 -g -ffunction-sections -fdata-sections \
	-DSIMPLEFOC_DISABLE_DEBUG -fno-threadsafe-statics -fno-use-cxa-atexit

all: $(OUT)/libsimplefoc.a $(OUT)/stepglue_foc.o $(OUT)/stepglue_cxxrt.o \
	$(OUT)/stagec_foc.o

include $(dir $(lastword $(MAKEFILE_LIST)))simplefoc.mk

GLUE := $(MOTOR_DIR)stepglue
$(OUT)/stepglue_%.o: $(GLUE)/stepglue_%.cpp $(wildcard $(GLUE)/*.h) $(FOC_HDR) \
		$(SHIM)/Arduino.h $(SHIM)/simplefoc_platform.h $(OUT)/libsimplefoc.flags
	@mkdir -p $(OUT)
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) -c $< -o $@

# Stage C's SimpleFOC side (docs/creator5/stagec.md): with the glue's
# headers and its own
STAGEC := $(MOTOR_DIR)stagec
$(OUT)/stagec_foc.o: $(STAGEC)/stagec_foc.cpp $(wildcard $(STAGEC)/*.h) \
		$(wildcard $(GLUE)/*.h) $(FOC_HDR) $(SHIM)/Arduino.h \
		$(SHIM)/simplefoc_platform.h $(OUT)/libsimplefoc.flags
	@mkdir -p $(OUT)
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) -I$(STAGEC) -c $< -o $@

.PHONY: all
