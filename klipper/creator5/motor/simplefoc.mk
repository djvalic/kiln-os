# SPDX-License-Identifier: GPL-3.0-or-later
# SimpleFOC (pinned, as fetched and patched) + Kiln's shim as one static
# library, the way Klipper's firmware build will link it. Included by
# sim/Makefile (host) and m7/Makefile (Cortex-M7); each sets SIMPLEFOC,
# OUT, CXX and CXXFLAGS first.
#
# Flags as on the MCU: C++17, no exceptions, no RTTI.
MOTOR_DIR := $(dir $(lastword $(MAKEFILE_LIST)))
SHIM := $(MOTOR_DIR)shim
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
FOC_HDR := $(wildcard $(FOC)/*.h $(FOC)/*/*.h $(FOC)/*/*/*.h \
	$(DRV)/encoders/MXLEMMING_observer/*.h)

# Rebuilt when the compiler or its flags change
SIMPLEFOC_CMD := $(CXX) $(FLAGS) $(CXXFLAGS)
$(OUT)/libsimplefoc.flags: FORCE
	@mkdir -p $(OUT)
	@echo '$(SIMPLEFOC_CMD)' | cmp -s - $@ || echo '$(SIMPLEFOC_CMD)' > $@

$(OUT)/libsimplefoc.a: $(FOC_SRC) $(SHIM_SRC) $(FOC_HDR) $(SHIM)/Arduino.h $(SHIM)/simplefoc_platform.h \
		$(OUT)/libsimplefoc.flags
	@mkdir -p $(OUT)/obj
	@set -e; for f in $(FOC_SRC) $(SHIM_SRC); do \
		o=$(OUT)/obj/$$(basename $$f .cpp).o; \
		$(CXX) $(FLAGS) $(CXXFLAGS) -c $$f -o $$o; done
	@rm -f $@
	$(AR) rcs $@ $(addprefix $(OUT)/obj/,$(notdir $(FOC_SRC:.cpp=.o) $(SHIM_SRC:.cpp=.o)))

FORCE:
.PHONY: FORCE
