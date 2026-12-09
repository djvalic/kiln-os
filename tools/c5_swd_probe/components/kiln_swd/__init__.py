"""kiln_swd - SWD debug probe for the Creator 5 main board's GD32H7.

Bit-banged SWD on two GPIOs, driven over HTTP (endpoints under /c5/, behind
the web server's login): watch a word on the running board, halt it safely
when a trigger fires, read core registers and memory, reset it.
tools/c5_swd.py is the host side.
"""
# Copyright (C) 2026  Hunter Laux
#
# This file may be distributed under the terms of the GNU GPLv3 license.

from esphome import pins
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.const import CONF_ID

DEPENDENCIES = ["network"]
AUTO_LOAD = ["web_server_base"]

CONF_SWCLK_PIN = "swclk_pin"
CONF_SWDIO_PIN = "swdio_pin"
CONF_CLOCK_DELAY_US = "clock_delay_us"

kiln_swd_ns = cg.esphome_ns.namespace("kiln_swd")
KilnSwd = kiln_swd_ns.class_("KilnSwd", cg.Component)

CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(KilnSwd),
        cv.Required(CONF_SWCLK_PIN): pins.internal_gpio_output_pin_schema,
        cv.Required(CONF_SWDIO_PIN): pins.internal_gpio_output_pin_schema,
        cv.Optional(CONF_CLOCK_DELAY_US, default=2): cv.int_range(
            min=0, max=100),
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    clk = await cg.gpio_pin_expression(config[CONF_SWCLK_PIN])
    dio = await cg.gpio_pin_expression(config[CONF_SWDIO_PIN])
    cg.add(var.set_swclk_pin(clk))
    cg.add(var.set_swdio_pin(dio))
    cg.add(var.set_clock_delay_us(config[CONF_CLOCK_DELAY_US]))
