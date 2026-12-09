# SPDX-License-Identifier: GPL-3.0-or-later
# Host build of SimpleFOC (pinned, as fetched) + Kiln's shim + the stepper
# simulation. tools/test_creator5_simplefoc.sh fetches SimpleFOC and calls
# this with SIMPLEFOC=<dir holding Arduino-FOC and Arduino-FOC-drivers>.
SIMPLEFOC ?= $(error set SIMPLEFOC=<checkout dir>)
OUT ?= build
CXX ?= g++
CXXFLAGS ?= -O2 -g

all: $(OUT)/simplefoc_sim

include ../simplefoc.mk

SIM_SRC := sim_main.cpp hybrid_stepper.cpp

$(OUT)/simplefoc_sim: $(SIM_SRC) hybrid_stepper.h $(OUT)/libsimplefoc.a
	$(CXX) $(FLAGS) $(CXXFLAGS) $(SIM_SRC) $(OUT)/libsimplefoc.a -o $@

.PHONY: all
