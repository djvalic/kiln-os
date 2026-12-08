# SPDX-License-Identifier: GPL-3.0-or-later
# Host build of SimpleFOC (pinned, as fetched) + Kiln's shim + the stepper
# simulation. tools/test_creator5_simplefoc.sh fetches SimpleFOC and calls
# this with SIMPLEFOC=<dir holding Arduino-FOC and Arduino-FOC-drivers>.
#
# Flags as on the MCU: C++17, no exceptions, no RTTI.
SIMPLEFOC ?= $(error set SIMPLEFOC=<checkout dir>)
OUT ?= build
CXX ?= g++
CXXFLAGS ?= -O2 -g
SHIM := ../shim
FOC := $(SIMPLEFOC)/Arduino-FOC/src
DRV := $(SIMPLEFOC)/Arduino-FOC-drivers/src
FLAGS := -std=c++17 -fno-exceptions -fno-rtti -Wall -I$(SHIM) -I$(FOC) -I$(DRV)

# SimpleFOC's portable part: no hardware_specific/, no Arduino-only sensors
FOC_SRC := \
	$(FOC)/common/base_classes/FOCMotor.cpp \
	$(FOC)/common/base_classes/CurrentSense.cpp \
	$(FOC)/common/base_classes/Sensor.cpp \
	$(FOC)/common/foc_utils.cpp \
	$(FOC)/common/lowpass_filter.cpp \
	$(FOC)/common/pid.cpp \
	$(FOC)/common/time_utils.cpp \
	$(FOC)/communication/SimpleFOCDebug.cpp \
	$(FOC)/StepperMotor.cpp \
	$(FOC)/drivers/StepperDriver4PWM.cpp \
	$(FOC)/current_sense/GenericCurrentSense.cpp \
	$(FOC)/sensors/GenericSensor.cpp \
	$(DRV)/encoders/MXLEMMING_observer/MXLEMMINGObserverSensor.cpp
SHIM_SRC := $(SHIM)/arduino_shim.cpp
SIM_SRC := sim_main.cpp hybrid_stepper.cpp

all: $(OUT)/simplefoc_sim

# SimpleFOC and the shim as one static library, as Klipper's build would
# link it
$(OUT)/libsimplefoc.a: $(FOC_SRC) $(SHIM_SRC) $(SHIM)/Arduino.h $(SHIM)/simplefoc_platform.h
	@mkdir -p $(OUT)/obj
	@set -e; for f in $(FOC_SRC) $(SHIM_SRC); do \
		o=$(OUT)/obj/$$(basename $$f .cpp).o; \
		$(CXX) $(FLAGS) $(CXXFLAGS) -c $$f -o $$o; done
	ar rcs $@ $(addprefix $(OUT)/obj/,$(notdir $(FOC_SRC:.cpp=.o) $(SHIM_SRC:.cpp=.o)))

$(OUT)/simplefoc_sim: $(SIM_SRC) hybrid_stepper.h $(OUT)/libsimplefoc.a
	$(CXX) $(FLAGS) $(CXXFLAGS) $(SIM_SRC) $(OUT)/libsimplefoc.a -o $@

.PHONY: all
