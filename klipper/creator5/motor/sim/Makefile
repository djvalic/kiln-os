# SPDX-License-Identifier: GPL-3.0-or-later
# Host build of SimpleFOC (pinned, as fetched) + Kiln's shim + the stepper
# simulation, and of the step glue's simulation (stepglue_sim) with, given
# KLIPPER=<a Klipper checkout>, the step generator on Klipper's own code
# (stepgen). tools/fetch_simplefoc.sh fetches SimpleFOC;
# tools/test_creator5_simplefoc.sh and test_creator5_stepglue.sh call this with
# SIMPLEFOC=<dir holding Arduino-FOC and Arduino-FOC-drivers>.
SIMPLEFOC ?= $(error set SIMPLEFOC=<checkout dir>)
OUT ?= build
CXX ?= g++
CC ?= gcc
CXXFLAGS ?= -O2 -g
CFLAGS ?= -O2 -g

all: $(OUT)/simplefoc_sim $(OUT)/stepglue_sim $(OUT)/stagec_sim $(if $(KLIPPER),$(OUT)/stepgen)

include ../simplefoc.mk

SIM_SRC := sim_main.cpp hybrid_stepper.cpp

$(OUT)/simplefoc_sim: $(SIM_SRC) hybrid_stepper.h $(OUT)/libsimplefoc.a
	$(CXX) $(FLAGS) $(CXXFLAGS) $(SIM_SRC) $(OUT)/libsimplefoc.a -o $@

GLUE := ../stepglue
GLUE_HDR := $(wildcard $(GLUE)/*.h)

$(OUT)/stepglue.o: $(GLUE)/stepglue.c $(GLUE_HDR)
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -std=gnu11 -Wall -Wextra -Werror -c $< -o $@

$(OUT)/stepglue_sim: stepglue_sim.cpp hybrid_stepper.cpp hybrid_stepper.h stepglue_scenarios.h \
		$(GLUE)/stepglue_foc.cpp $(GLUE_HDR) $(OUT)/stepglue.o $(OUT)/libsimplefoc.a
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) stepglue_sim.cpp hybrid_stepper.cpp \
		$(GLUE)/stepglue_foc.cpp $(OUT)/stepglue.o $(OUT)/libsimplefoc.a -o $@

# Stage C (../stagec, docs/creator5/stagec.md): the glue built with
# STEPGLUE_STAGEC, the hybrid and its SimpleFOC side
STAGEC := ../stagec
STAGEC_HDR := $(wildcard $(STAGEC)/*.h)
$(OUT)/stepglue_stagec.o: $(GLUE)/stepglue.c $(GLUE_HDR) $(STAGEC_HDR)
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -std=gnu11 -Wall -Wextra -Werror -DSTEPGLUE_STAGEC=1 -I$(STAGEC) -c $< -o $@
$(OUT)/stagec.o: $(STAGEC)/stagec.c $(STAGEC_HDR) $(GLUE_HDR)
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -std=gnu11 -Wall -Wextra -Werror -DSTAGEC_TEST=1 -I$(GLUE) -c $< -o $@
$(OUT)/stagec_sim: stagec_sim.cpp hybrid_stepper.cpp hybrid_stepper.h stepglue_scenarios.h \
		$(GLUE)/stepglue_foc.cpp $(STAGEC)/stagec_foc.cpp $(GLUE_HDR) $(STAGEC_HDR) \
		$(OUT)/stepglue_stagec.o $(OUT)/stagec.o $(OUT)/libsimplefoc.a
	$(CXX) $(FLAGS) $(CXXFLAGS) -I$(GLUE) -I$(STAGEC) stagec_sim.cpp hybrid_stepper.cpp \
		$(GLUE)/stepglue_foc.cpp $(STAGEC)/stagec_foc.cpp $(OUT)/stepglue_stagec.o $(OUT)/stagec.o \
		$(OUT)/libsimplefoc.a -lm -o $@

# Klipper's host step generation, as built for klippy (klippy/chelper)
CHELPER = $(KLIPPER)/klippy/chelper
CHELPER_SRC = itersolve.c trapq.c stepcompress.c kin_cartesian.c kin_shaper.c pyhelper.c msgblock.c
$(OUT)/stepgen: stepgen.c stepglue_scenarios.h
	$(CC) $(CFLAGS) -Wall -I$(CHELPER) -I. stepgen.c $(addprefix $(CHELPER)/,$(CHELPER_SRC)) -lm -o $@

.PHONY: all
