#!/usr/bin/env python3
"""Read the Creator 5 main board's GD32H7 configuration registers, read-only.

usage: mainboard-dump.py [--port /dev/ttyS2] [--baud 230400] [--state a]
                         [--out FILE.json] [--include-uncertain]
       mainboard-dump.py --list [--include-uncertain]
       mainboard-dump.py --fake VALUES.json [--out FILE.json]
       mainboard-dump.py --self-test
       mainboard-dump.py --diff A.json B.json

Talks to the main board's stock Klipper firmware like mcu-identify.py
(identify handshake, nothing configured) and then sends only `debug_read`
(32-bit, order=2) for a fixed, reviewed list of register addresses, plus
`get_config` once to record whether the board was configured or shut down.
It never sends `debug_write` or any other command: the one function that
sends anything refuses every command but those two, and refuses any address
not in the list below.

Peripherals are read only while their clock is on: the clock controller
(RCU) is read first, and a peripheral whose enable bit is clear is skipped.
Timer capture/compare value registers are read only for channels in output
mode. Registers with read side effects are never in the list (EXCLUDED
says which and why).

Run it with Klipper stopped, right after the printer is powered on, with
the motors disabled (docs/creator5/mainboard-dump.md).

Register addresses and fields come from GigaDevice's GD32H7xx firmware
library V1.2.0 (BSD-3-Clause, as mirrored in RT-Thread-packages:
gd32-arm-cmsis@62766d01 Include/gd32h7xx.h and gd32-arm-series@f465b9ab
GD32H7xx_standard_peripheral/Include/gd32h7xx_<periph>.h), which follows
the GD32H7xx user manual's register chapters; Cortex-M7 core registers from
the ARMv7-M Architecture Reference Manual. Only facts (addresses, bit
positions) are used, no code.
"""
import argparse
import json
import sys
import time

TOOL_VERSION = 1
DEFAULT_PORT = "/dev/ttyS2"
DEFAULT_BAUD = 230400

# Sources, cited per register (short tag -> where).
SOURCES = {
    "lib:cmsis": "GD32H7xx firmware library V1.2.0, gd32h7xx.h (memory map)",
    "lib:rcu": "GD32H7xx firmware library V1.2.0, gd32h7xx_rcu.h",
    "lib:gpio": "GD32H7xx firmware library V1.2.0, gd32h7xx_gpio.h",
    "lib:timer": "GD32H7xx firmware library V1.2.0, gd32h7xx_timer.h/.c",
    "lib:adc": "GD32H7xx firmware library V1.2.0, gd32h7xx_adc.h/.c",
    "lib:fmc": "GD32H7xx firmware library V1.2.0, gd32h7xx_fmc.h/.c",
    "lib:dbg": "GD32H7xx firmware library V1.2.0, gd32h7xx_dbg.h",
    "lib:pmu": "GD32H7xx firmware library V1.2.0, gd32h7xx_pmu.h",
    "lib:syscfg": "GD32H7xx firmware library V1.2.0, gd32h7xx_syscfg.h",
    "lib:trigsel": "GD32H7xx firmware library V1.2.0, gd32h7xx_trigsel.h",
    "lib:dma": "GD32H7xx firmware library V1.2.0, gd32h7xx_dma.h",
    "armv7m": "ARMv7-M Architecture Reference Manual, B3.2 System control "
              "block",
    "uncertain": "not confirmed for the GD32H7; read only with "
                 "--include-uncertain",
}

# The only commands this tool sends after the identify handshake.
ALLOWED_COMMANDS = ("debug_read", "get_config")
DEBUG_READ_FORMAT = "debug_read order=%c addr=%u"
ORDER_32BIT = 2     # mainline src/debugcmds.c: 0 = 8, 1 = 16, 2 = 32 bit

# ---------------------------------------------------------------------------
# Clock gates: (RCU register name, bit). A gate of None means always readable.

RCU_BASE = 0x58024400
RCU_REGS = [
    # name, offset, note
    ("CTL", 0x00, "oscillator and PLL enables and ready flags"),
    ("PLL0", 0x04, "PLL0 prescaler, multiplier, P and R dividers"),
    ("CFG0", 0x08, "system clock switch and status, AHB/APB prescalers"),
    ("AHB1EN", 0x30, "clock enables: DMA0/1, DMAMUX, ENET, USBHS"),
    ("AHB2EN", 0x34, "clock enables: AHB2"),
    ("AHB3EN", 0x38, "clock enables: EXMC, MDMA, OSPI, CPU"),
    ("AHB4EN", 0x3C, "clock enables: GPIO A-K, CRC, HWSEM"),
    ("APB1EN", 0x40,
     "clock enables: TIMER1-6, 22, 23, 30, 31, 50, 51, USART1-7, I2C"),
    ("APB2EN", 0x44,
     "clock enables: TIMER0, 7, 14-16, 40-44, USART0, ADC0-2, SPI, TRIGSEL"),
    ("APB3EN", 0x48, "clock enables: APB3"),
    ("APB4EN", 0x4C, "clock enables: SYSCFG, CMP, VREF, LPDTS, PMU"),
    ("BDCTL", 0x70, "backup domain: LXTAL, RTC clock"),
    ("RSTSCK", 0x74, "IRC32K enable; reset source flags (read-only view)"),
    ("PLLADDCTL", 0x80, "PLL Q dividers and P/Q/R output enables"),
    ("PLL1", 0x84, "PLL1 configuration"),
    ("PLL2", 0x88, "PLL2 configuration"),
    ("CFG1", 0x8C, "peripheral clock sources, TIMERSEL"),
    ("CFG2", 0x90, "peripheral clock sources"),
    ("CFG3", 0x94, "peripheral clock sources"),
    ("PLLALL", 0x98, "PLL source select and input ranges"),
    ("PLL0FRA", 0x9C, "PLL0 fractional part"),
    ("PLL1FRA", 0xA0, "PLL1 fractional part"),
    ("PLL2FRA", 0xA4, "PLL2 fractional part"),
    ("ADDCTL0", 0xC0, "additional clock control"),
    ("CFG4", 0xD0, "peripheral clock sources"),
    ("ADDAPB2EN", 0xE4, "additional APB2 clock enables"),
    ("CFG5", 0xF0, "peripheral clock sources"),
]

GPIO_BASE = 0x58020000
GPIO_PORTS = [
    # port, offset from GPIO_BASE, AHB4EN bit
    ("A", 0x0000, 0), ("B", 0x0400, 1), ("C", 0x0800, 2), ("D", 0x0C00, 3),
    ("E", 0x1000, 4), ("F", 0x1400, 5), ("G", 0x1800, 6), ("H", 0x1C00, 7),
    ("J", 0x2400, 8), ("K", 0x2800, 9),     # no port I on the GD32H7
]
GPIO_REGS = [
    ("CTL", 0x00, "pin mode: input, output, alternate function, analog"),
    ("OMODE", 0x04, "output type: push-pull or open drain"),
    ("OSPD", 0x08, "output speed"),
    ("PUD", 0x0C, "pull-up / pull-down"),
    ("ISTAT", 0x10, "input levels (read-only)"),
    ("OCTL", 0x14, "output levels"),
    ("AFSEL0", 0x20, "alternate function, pins 0-7"),
    ("AFSEL1", 0x24, "alternate function, pins 8-15"),
    ("IFL", 0x30, "input filter period"),
    ("IFTP", 0x34, "input filter type"),
]

TIMERS = [
    # name, base, (enable register, bit), kind
    ("TIMER0", 0x40010000, ("APB2EN", 0), "advanced"),
    ("TIMER7", 0x40010400, ("APB2EN", 1), "advanced"),
    ("TIMER1", 0x40000000, ("APB1EN", 0), "general"),
    ("TIMER2", 0x40000400, ("APB1EN", 1), "general"),
    ("TIMER3", 0x40000800, ("APB1EN", 2), "general"),
    ("TIMER4", 0x40000C00, ("APB1EN", 3), "general"),
    ("TIMER22", 0x4000E000, ("APB1EN", 6), "general"),
]
TIMER_REGS_COMMON = [
    ("CTL0", 0x00, "counter enable, direction, alignment, clock division"),
    ("CTL1", 0x04, "master mode, idle output states"),
    ("SMCFG", 0x08, "slave mode, trigger select"),
    ("DMAINTEN", 0x0C, "DMA and interrupt enables"),
    ("CHCTL0", 0x18, "channel 0/1 mode and compare control"),
    ("CHCTL1", 0x1C, "channel 2/3 mode and compare control"),
    ("CHCTL2", 0x20, "channel output enables and polarity"),
    ("PSC", 0x28, "prescaler"),
    ("CAR", 0x2C, "auto-reload (period)"),
]
# Composite PWM control: TIMER0-4, 7, 22 (gd32h7xx_timer.c: composite PWM
# and channel value functions, x=0~4,7,...,22,...).
TIMER_REGS_CPWM = [
    ("CTL2", 0x74, "composite PWM enables, dead-time and break per channel"),
]
# Advanced timers only (TIMER0, TIMER7; gd32h7xx_timer.c: x=0,7,...).
TIMER_REGS_ADVANCED = [
    ("CREP0", 0x30, "repetition counter"),
    ("CCHP", 0x44, "primary output enable, dead time, break inputs"),
    ("MCHCTL0", 0x48,
     "multi-mode channel 0/1 control (complementary pins as channels)"),
    ("MCHCTL1", 0x4C, "multi-mode channel 2/3 control"),
    ("MCHCTL2", 0x50, "multi-mode channel enables and polarity"),
    ("FCCHP0", 0x7C, "free complementary channel protection 0"),
    ("FCCHP1", 0x80, "free complementary channel protection 1"),
    ("FCCHP2", 0x84, "free complementary channel protection 2"),
    ("FCCHP3", 0x88, "free complementary channel protection 3"),
    ("AFCTL0", 0x8C, "break 0 input sources and polarity"),
    ("AFCTL1", 0x90, "break 1 input sources and polarity"),
    ("CREP1", 0x98, "repetition counter (32-bit)"),
    ("CFG", 0xFC, "repetition and shadow register selection"),
]
# Channel compare values: read only when the channel is an output (see
# EXCLUDED: in input capture mode the value register is a capture result).
TIMER_CV = [("CH0CV", 0x34, 0), ("CH1CV", 0x38, 1), ("CH2CV", 0x3C, 2),
            ("CH3CV", 0x40, 3)]
TIMER_ADDCV = [("CH0COMV_ADD", 0x64, 0), ("CH1COMV_ADD", 0x68, 1),
               ("CH2COMV_ADD", 0x6C, 2), ("CH3COMV_ADD", 0x70, 3)]

ADC_BASES = [("ADC0", 0x40012400, 8), ("ADC1", 0x40012800, 9),
             ("ADC2", 0x40012C00, 10)]
ADC_REGS = [
    ("CTL0", 0x04, "scan, discontinuous, resolution, interrupt enables"),
    ("CTL1", 0x08, "ADC on, DMA, external trigger modes, internal channels"),
    ("IOFF0", 0x0C, "inserted channel offset 0"),
    ("IOFF1", 0x10, "inserted channel offset 1"),
    ("IOFF2", 0x14, "inserted channel offset 2"),
    ("IOFF3", 0x18, "inserted channel offset 3"),
    ("WDHT0", 0x1C, "watchdog 0 high threshold"),
    ("WDLT0", 0x20, "watchdog 0 low threshold"),
] + [("RSQ%d" % i, 0x24 + 4 * i, "regular sequence %d" % i)
     for i in range(9)] + [
    ("ISQ0", 0x48, "inserted sequence 0 and length"),
    ("ISQ1", 0x4C, "inserted sequence 1"),
    ("ISQ2", 0x50, "inserted sequence 2"),
    ("OVSAMPCTL", 0x80, "oversampling"),
    ("WD1SR", 0xA0, "watchdog 1 channel selection"),
    ("WD2SR", 0xA4, "watchdog 2 channel selection"),
    ("DIFCTL", 0xB8, "differential mode per channel"),
]

SYSCFG_BASE = 0x58000400
# SYSCFG_TIMERCFGx index per timer (gd32h7xx_syscfg.h SYSCFG_TIMERx).
SYSCFG_TIMER_INDEX = [("TIMER0", 0), ("TIMER1", 1), ("TIMER2", 2),
                      ("TIMER3", 3), ("TIMER4", 4), ("TIMER7", 5),
                      ("TIMER22", 7)]

TRIGSEL_BASE = 0x40018400
TRIGSEL_REGS = [
    ("EXTOUT0", 0x00), ("EXTOUT1", 0x04), ("EXTOUT2", 0x08), ("EXTOUT3", 0x0C),
    ("ADC0", 0x10), ("ADC1", 0x14), ("ADC2", 0x18),
    ("TIMER0BRKIN", 0x24), ("TIMER7BRKIN", 0x28),
    ("TIMER0ETI", 0x5C), ("TIMER1ETI", 0x60), ("TIMER2ETI", 0x64),
    ("TIMER3ETI", 0x68),
    ("TIMER4ETI", 0x6C), ("TIMER7ETI", 0x70), ("TIMER22ETI", 0x74),
    ("TIMER0ITI14", 0x8C), ("TIMER1ITI14", 0x90), ("TIMER2ITI14", 0x94),
    ("TIMER3ITI14", 0x98), ("TIMER4ITI14", 0x9C), ("TIMER7ITI14", 0xA0),
    ("TIMER22ITI14", 0xA8),
]

DMA_BASES = [("DMA0", 0x40020000, 21), ("DMA1", 0x40020400, 22)]
DMAMUX_BASE = 0x40020800

PMU_BASE = 0x58005800
FMC_BASE = 0x52002000
DBG_BASE = 0xE00E1000
SCB_CPUID = 0xE000ED00
FLASH_DENSITY = 0x1FF0F7E0


class Reg:
    __slots__ = ("group", "name", "addr", "gate", "src", "note", "cond")

    def __init__(self, group, name, addr, gate, src, note="", cond=None):
        self.group = group      # peripheral, e.g. "GPIOB"
        self.name = name        # register, e.g. "CTL"
        self.addr = addr
        self.gate = gate        # None or (RCU register name, bit)
        self.src = src          # key into SOURCES
        self.note = note
        self.cond = cond        # None or (CHCTLx register name, channel)

    @property
    def full(self):
        return "%s_%s" % (self.group, self.name)


def build_registers(include_uncertain=False):
    regs = []

    def add(*a, **k):
        regs.append(Reg(*a, **k))

    # Core identity, always readable.
    add("SCB", "CPUID", SCB_CPUID, None, "armv7m",
        "Cortex-M core part and revision")
    add("DBG", "ID", DBG_BASE + 0x00, None, "lib:dbg",
        "DBG_ID code (device family/revision)")
    add("DBG", "CTL0", DBG_BASE + 0x04, None, "lib:dbg",
        "debug hold bits, trace pin assignment")
    add("SIG", "DENSITY", FLASH_DENSITY, None, "lib:fmc",
        "memory density information; main flash size in KB = value >> 16 "
        "(fmc.c)")
    # Flash controller: no RCU enable bit (it serves the running firmware).
    for name, off, note in [
        ("CTL", 0x0C, "flash lock and operation bits (lock state)"),
        ("STAT", 0x10,
         "busy and error flags (cleared by writing, not by reading)"),
        ("OBCTL", 0x18, "option byte lock state"),
        ("OBSTAT0_EFT", 0x1C,
         "effective option bytes: security level (SPC), BOR, watchdog"),
        ("OBSTAT0_MDF", 0x20, "pending (modified) option bytes"),
        ("DCRPADDR_EFT", 0x28, "effective code read protection area"),
        ("SCRADDR_EFT", 0x30, "effective secure access area"),
        ("WP_EFT", 0x38, "effective erase/program protection per sector group"),
        ("BTADDR_EFT", 0x40,
         "effective boot addresses (BOOT0 low/high), address >> 16"),
        ("OBSTAT1_EFT", 0x50,
         "effective shared RAM split (ITCM/DTCM), user data"),
        ("NODEC", 0x60, "NO-RTDEC area"),
        ("PID0", 0x100, "product ID 0"),
        ("PID1", 0x104, "product ID 1"),
    ]:
        add("FMC", name, FMC_BASE + off, None, "lib:fmc", note)
    # Clock controller, always readable.
    for name, off, note in RCU_REGS:
        add("RCU", name, RCU_BASE + off, None, "lib:rcu", note)
    # Power: supply mode and voltage scaling.
    for name, off, note in [
        ("CTL0", 0x00, "low voltage detector, backup write enable"),
        ("CTL2", 0x10, "supply configuration: BYPASS, LDOEN, DVSEN (DC-DC)"),
        ("CTL3", 0x14, "core voltage scaling (LDOVS), voltage ready"),
    ]:
        add("PMU", name, PMU_BASE + off, ("APB4EN", 4), "lib:pmu", note)
    # GPIO.
    for port, off, bit in GPIO_PORTS:
        for name, roff, note in GPIO_REGS:
            add("GPIO" + port, name, GPIO_BASE + off + roff, ("AHB4EN", bit),
                "lib:gpio", note)
    # Timers.
    for tname, base, gate, kind in TIMERS:
        for name, off, note in TIMER_REGS_COMMON:
            add(tname, name, base + off, gate, "lib:timer", note)
        for name, off, note in TIMER_REGS_CPWM:
            add(tname, name, base + off, gate, "lib:timer", note)
        if kind == "advanced":
            for name, off, note in TIMER_REGS_ADVANCED:
                add(tname, name, base + off, gate, "lib:timer", note)
        for name, off, ch in TIMER_CV:
            chctl = "CHCTL0" if ch < 2 else "CHCTL1"
            add(tname, name, base + off, gate, "lib:timer",
                "channel %d compare value (output mode only)" % ch,
                cond=(chctl, ch))
        for name, off, ch in TIMER_ADDCV:
            chctl = "CHCTL0" if ch < 2 else "CHCTL1"
            add(tname, name, base + off, gate, "lib:timer",
                "channel %d additional compare value (output mode only)" % ch,
                cond=(chctl, ch))
    # ADCs.
    for aname, base, bit in ADC_BASES:
        for name, off, note in ADC_REGS:
            add(aname, name, base + off, ("APB2EN", bit), "lib:adc", note)
    add("ADC0", "SYNCCTL", 0x40012400 + 0x304, ("APB2EN", 8), "lib:adc",
        "ADC0/ADC1 sync mode and clock prescaler")
    add("ADC2", "SYNCCTL", 0x40012C00 + 0x304, ("APB2EN", 10), "lib:adc",
        "ADC2 clock prescaler")
    # Routing: SYSCFG timer trigger config, TRIGSEL, DMAMUX, DMA channels.
    add("SYSCFG", "PMCFG", SYSCFG_BASE + 0x04, ("APB4EN", 0), "lib:syscfg",
        "peripheral mode configuration")
    for i in range(7):
        add("SYSCFG", "TIMERCISEL%d" % i, SYSCFG_BASE + 0x34 + 4 * i,
            ("APB4EN", 0), "lib:syscfg", "timer input selection %d" % i)
    for tname, idx in SYSCFG_TIMER_INDEX:
        for j in range(3):
            add("SYSCFG", "%s_CFG%d" % (tname, j),
                SYSCFG_BASE + 0x100 + idx * 0x0C + 4 * j,
                ("APB4EN", 0), "lib:syscfg",
                "%s trigger/slave mode configuration %d" % (tname, j))
    for name, off in TRIGSEL_REGS:
        add("TRIGSEL", name, TRIGSEL_BASE + off, ("APB2EN", 31), "lib:trigsel",
            "trigger source for " + name)
    for i in range(16):
        add("DMAMUX", "RM_CH%dCFG" % i, DMAMUX_BASE + 4 * i, ("AHB1EN", 23),
            "lib:dma", "DMA request multiplexer channel %d: request ID" % i)
    for dname, base, bit in DMA_BASES:
        for ch in range(8):
            add(dname, "CH%dCTL" % ch, base + 0x10 + 0x18 * ch, ("AHB1EN", bit),
                "lib:dma", "channel %d control" % ch)
            add(dname, "CH%dPADDR" % ch, base + 0x18 + 0x18 * ch,
                ("AHB1EN", bit), "lib:dma",
                "channel %d peripheral address" % ch)
    if include_uncertain:
        regs.extend(build_uncertain())
    return regs


def build_uncertain():
    """Registers whose address is not confirmed from a GigaDevice source for
    the GD32H7. Not read unless --include-uncertain."""
    return [
        Reg("SIG", "UID0", 0x1FF0F7E8, None, "uncertain",
            "unique ID word 0: address assumed by analogy (density + 8); not "
            "in the library"),
        Reg("SIG", "UID1", 0x1FF0F7EC, None, "uncertain",
            "unique ID word 1 (assumed)"),
        Reg("SIG", "UID2", 0x1FF0F7F0, None, "uncertain",
            "unique ID word 2 (assumed)"),
    ]


# Registers deliberately never read, with the reason. read32() also refuses
# these addresses, as a second check on the list above.
def build_excluded():
    ex = []
    for aname, base, _ in ADC_BASES:
        ex.append((base + 0x00, aname + "_STAT",
                   "status flags stock's ADC code polls; not needed for "
                   "configuration"))
        for i in range(4):
            ex.append((base + 0x54 + 4 * i, "%s_IDATA%d" % (aname, i),
                       "inserted data: the motor current samples; data "
                       "registers are never read"))
        ex.append((base + 0x64, aname + "_RDATA",
                   "regular data: reading clears the end-of-conversion flag "
                   "and could take a "
                   "sample from stock's analog_in or motor loop"))
    ex.append((0x40012400 + 0x308, "ADC_SYNCDATA0",
               "sync data register: as RDATA"))
    ex.append((0x40012400 + 0x30C, "ADC_SYNCDATA1",
               "sync data register: as RDATA"))
    for tname, base, _, kind in TIMERS:
        ex.append((base + 0x10, tname + "_INTF",
                   "interrupt flags (cleared by writing 0); not needed"))
        ex.append((base + 0x14, tname + "_SWEVG",
                   "write-only event generation"))
        ex.append((base + 0x24, tname + "_CNT",
                   "counter: changes every tick, no information"))
        ex.append((base + 0xE4, tname + "_DMATB",
                   "DMA transfer buffer: an access drives the timer's DMA "
                   "burst"))
        if kind == "advanced":
            for i in range(4):
                ex.append((base + 0x54 + 4 * i, "%s_MCH%dCV" % (tname, i),
                           "multi-mode channel value: a capture register when "
                           "its channel is an input; not needed"))
    for port, off, _ in GPIO_PORTS:
        b = GPIO_BASE + off
        ex.append((b + 0x18, "GPIO%s_BOP" % port, "write-only bit set/reset"))
        ex.append((b + 0x1C, "GPIO%s_LOCK" % port,
                   "reads are part of the lock key sequence"))
        ex.append((b + 0x28, "GPIO%s_BC" % port, "write-only bit clear"))
        ex.append((b + 0x2C, "GPIO%s_TG" % port, "write-only bit toggle"))
    ex.append((FMC_BASE + 0x04, "FMC_KEY",
               "flash unlock key register: never touched"))
    ex.append((FMC_BASE + 0x08, "FMC_OBKEY",
               "option byte unlock key register: never touched"))
    ex.append((RCU_BASE + 0x0C, "RCU_INT",
               "clock interrupt flags and clear bits; not needed"))
    for dname, base, _ in DMA_BASES:
        for off, n in ((0x00, "INTF0"), (0x04, "INTF1"), (0x08, "INTC0"),
                       (0x0C, "INTC1")):
            ex.append((base + off, "%s_%s" % (dname, n),
                       "interrupt flags / flag clear"))
    ex.append((DMAMUX_BASE + 0x80, "DMAMUX_RM_INTF", "interrupt flags"))
    ex.append((DMAMUX_BASE + 0x84, "DMAMUX_RM_INTC", "interrupt flag clear"))
    # USART0 is the host link: its data register belongs to Klipper's receive
    # path. None of its registers is read.
    for off in range(0, 0x30, 4):
        ex.append((0x40011000 + off, "USART0+0x%02X" % off,
                   "host link USART: data and status registers belong to the "
                   "running link"))
    return ex


EXCLUDED = build_excluded()
EXCLUDED_ADDRS = {a: (n, why) for a, n, why in EXCLUDED}


def check_tables(regs):
    seen = {}
    for r in regs:
        assert r.addr % 4 == 0, "unaligned " + r.full
        assert r.addr not in seen, "duplicate address %08x: %s, %s" % (
            r.addr, seen[r.addr], r.full)
        assert r.addr not in EXCLUDED_ADDRS, \
            "excluded register in list: " + r.full
        seen[r.addr] = r.full


# ---------------------------------------------------------------------------
# Transports


class DumpError(Exception):
    pass


class Reader:
    """Sends debug_read for approved addresses only."""

    def __init__(self, transport, regs):
        self.transport = transport
        self.approved = {r.addr: r for r in regs}

    def read32(self, addr):
        if addr in EXCLUDED_ADDRS:
            raise DumpError("refusing excluded register %08x (%s)" % (
                addr, EXCLUDED_ADDRS[addr][0]))
        if addr not in self.approved or addr % 4:
            raise DumpError("refusing unknown address %08x" % addr)
        res = self.transport.command(
            "debug_read order=%d addr=%d" % (ORDER_32BIT, addr), "debug_result")
        return res["val"] & 0xFFFFFFFF

    def get_config(self):
        return self.transport.command("get_config", "config")


def check_command(msg):
    name = msg.split()[0]
    if name not in ALLOWED_COMMANDS:
        raise DumpError("refusing command %r" % name)
    return name


class FakeTransport:
    """Answers debug_read from a dict {address: value}, as the dry run's
    stand-in for the board. A read of an address not in the dict fails, so
    a test can prove that a gated peripheral was not read."""

    def __init__(self, values, constants=None):
        self.values = values
        self.reads = []
        self.constants = constants or {"MCU": "gd32h757zg",
                                       "CLOCK_FREQ": 600000000}

    def identify(self):
        return {"version": "fake", "constants": self.constants,
                "debug_read": DEBUG_READ_FORMAT}

    def command(self, msg, response):
        name = check_command(msg)
        if name == "get_config":
            return {"is_config": 0, "crc": 0, "is_shutdown": 0, "move_count": 0}
        args = dict(p.split("=", 1) for p in msg.split()[1:])
        addr = int(args["addr"])
        if int(args["order"]) != ORDER_32BIT:
            raise DumpError("fake: unexpected order")
        if addr not in self.values:
            raise DumpError("fake: read of %08x, which the fake board does not "
                            "expect" % addr)
        self.reads.append(addr)
        return {"val": self.values[addr]}


class KlipperTransport:
    """Klipper's serialhdl on the printer, as mcu-identify.py uses it."""

    def __init__(self, ser):
        self.ser = ser

    def command(self, msg, response):
        check_command(msg)
        return self.ser.send_with_response(msg, response)


def run_on_board(port, baud, job):
    """Identify, then job(transport, identify_info) inside the reactor."""
    sys.path.insert(0, "/usr/lib/klipper/klippy")
    import serial
    import reactor
    import serialhdl
    r = reactor.Reactor()
    ser = serialhdl.SerialReader(r)
    out = {}

    def run(eventtime):
        try:
            dev = serial.Serial(baudrate=baud, timeout=0, exclusive=True)
            dev.port = port
            dev.rts = False
            dev.open()
        except (OSError, IOError, serial.SerialException) as e:
            out["error"] = "can't open %s: %s" % (port, e)
            r.end()
            return
        try:
            if not ser._start_session(dev):
                out["error"] = "no answer to identify"
                return
            mp = ser.get_msgparser()
            try:
                mp.lookup_command(DEBUG_READ_FORMAT)
            except Exception as e:
                out["error"] = "firmware has no '%s': %s" % (
                    DEBUG_READ_FORMAT, e)
                return
            info = {"version": mp.get_version_info()[0],
                    "constants": mp.get_constants(),
                    "debug_read": DEBUG_READ_FORMAT}
            out["result"] = job(KlipperTransport(ser), info)
        except Exception as e:
            out["error"] = "%s: %s" % (type(e).__name__, e)
        finally:
            ser.disconnect()
            r.end()

    r.register_callback(run)
    r.run()
    r.finalize()
    return out


# ---------------------------------------------------------------------------
# The dump


def bits(v, lo, hi):
    return (v >> lo) & ((1 << (hi - lo + 1)) - 1)


def channel_is_output(chctl_val, ch):
    """CHxMS (2 bits plus a high bit on the GD32H7) == 0 means output."""
    if ch % 2 == 0:
        ms = bits(chctl_val, 0, 1) | (bits(chctl_val, 30, 30) << 2)
    else:
        ms = bits(chctl_val, 8, 9) | (bits(chctl_val, 31, 31) << 2)
    return ms == 0


def dump(transport, info, regs, state):
    mcu = str(info["constants"].get("MCU", ""))
    if not mcu.startswith("gd32h7"):
        raise DumpError("not the GD32H7 main board (MCU %r); refusing" % mcu)
    reader = Reader(transport, regs)
    values = {}
    skipped = {}
    result = {"tool": "mainboard-dump", "tool_version": TOOL_VERSION,
              "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "state": state,
              "firmware": info.get("version"), "constants": info["constants"],
              "values": values, "skipped": skipped}
    try:
        cfg = reader.get_config()
        result["get_config"] = {k: cfg.get(k) for k in (
            "is_config", "is_shutdown", "move_count")}
        # Ungated first (core, flash controller, RCU); the RCU decides the rest.
        for r in regs:
            if r.gate is None:
                values[r.full] = reader.read32(r.addr)
        for r in regs:
            if r.gate is None:
                continue
            en = values.get("RCU_" + r.gate[0])
            if en is None or not (en >> r.gate[1]) & 1:
                skipped[r.full] = "clock off (RCU_%s bit %d)" % r.gate
                continue
            if r.cond is not None:
                chctl = values.get("%s_%s" % (r.group, r.cond[0]))
                if chctl is None or not channel_is_output(chctl, r.cond[1]):
                    skipped[r.full] = ("channel %d not in output mode"
                                       % r.cond[1])
                    continue
            values[r.full] = reader.read32(r.addr)
    except Exception as e:
        result["error"] = "%s: %s (dump stopped; partial results kept)" % (
            type(e).__name__, e)
    result["addresses"] = {r.full: "0x%08X" % r.addr for r in regs}
    return result


# ---------------------------------------------------------------------------
# Decoding

APB_DIV = {0: 1, 1: 1, 2: 1, 3: 1, 4: 2, 5: 4, 6: 8, 7: 16}
AHB_DIV = {8: 2, 9: 4, 10: 8, 11: 16, 12: 64, 13: 128, 14: 256, 15: 512}
SCS_NAMES = {0: "IRC64MDIV", 1: "HXTAL", 2: "LPIRC4M", 3: "PLL0P"}
PLLSRC_NAMES = {0: "IRC64MDIV", 1: "LPIRC4M", 2: "HXTAL", 3: "reserved"}

ENABLE_BITS = {
    "AHB1EN": {21: "DMA0", 22: "DMA1", 23: "DMAMUX", 14: "USBHS0", 29: "USBHS1",
               25: "ENET0", 0: "ENET1"},
    "AHB3EN": {0: "EXMC", 1: "IPA", 2: "SDIO0", 3: "MDMA", 4: "OSPIM",
               5: "OSPI0", 6: "OSPI1", 10: "RAMECCMU0", 15: "CPU"},
    "AHB4EN": {0: "GPIOA", 1: "GPIOB", 2: "GPIOC", 3: "GPIOD", 4: "GPIOE",
               5: "GPIOF", 6: "GPIOG", 7: "GPIOH", 8: "GPIOJ", 9: "GPIOK",
               13: "BKPSRAM", 14: "CRC", 15: "HWSEM"},
    "APB1EN": {0: "TIMER1", 1: "TIMER2", 2: "TIMER3", 3: "TIMER4", 4: "TIMER5",
               5: "TIMER6", 6: "TIMER22", 7: "TIMER23", 8: "TIMER30",
               9: "TIMER31",
               10: "TIMER50", 11: "TIMER51", 13: "RSPDIF", 14: "SPI1",
               15: "SPI2",
               16: "MDIO", 17: "USART1", 18: "USART2", 19: "UART3", 20: "UART4",
               21: "I2C0", 22: "I2C1", 23: "I2C2", 24: "I2C3", 27: "CTC",
               28: "DACHOLD", 29: "DAC", 30: "UART6", 31: "UART7"},
    "APB2EN": {0: "TIMER0", 1: "TIMER7", 4: "USART0", 5: "USART5", 8: "ADC0",
               9: "ADC1", 10: "ADC2", 12: "SPI0", 13: "SPI3", 16: "TIMER14",
               17: "TIMER15", 18: "TIMER16", 19: "HPDF", 20: "SPI4", 21: "SPI5",
               22: "SAI0", 23: "SAI1", 24: "SAI2", 25: "TIMER40", 26: "TIMER41",
               27: "TIMER42", 28: "TIMER43", 29: "TIMER44", 30: "EDOUT",
               31: "TRIGSEL"},
    "APB4EN": {0: "SYSCFG", 1: "CMP", 2: "VREF", 3: "LPDTS", 4: "PMU"},
}

# What other sources say each pin does, for the pin tables (docs/borrowed.md,
# docs/creator5/mainboard-firmware.md section 2). Claims to check, not facts.
KNOWN_PINS = {
    "PA0": "TIMER1_CH0 motor PWM? (OC); ADC2 ch12 in stock's table (MF)",
    "PA1": "TIMER1_CH1 motor PWM? (OC)",
    "PA2": "TIMER1_CH2 motor PWM? (OC)",
    "PA3": "TIMER1_CH3 motor PWM? (OC)",
    "PA6": "current sense (OC)", "PA7": "current sense (OC)",
    "PA9": "USART0 TX, host link (stock dict)",
    "PA10": "USART0 RX, host link (stock dict)",
    "PA13": "SWDIO by default", "PA14": "SWCLK by default",
    "PA15": "X endstop (stock config)",
    "PB0": "current sense (OC)", "PB1": "current sense (OC)",
    "PB5": "chamber light (stock config)",
    "PB6": "TIMER3_CH0 motor PWM (OC)", "PB7": "TIMER3_CH1 motor PWM (OC)",
    "PB8": "TIMER3_CH2 motor PWM (OC)", "PB9": "TIMER3_CH3 motor PWM (OC)",
    "PB10": "chamber fan (stock config)",
    "PC0": "PTC heater thermistor, ADC2 ch10 (stock config, MF)",
    "PC1": "chamber thermistor, ADC2 ch11 (stock config, MF)",
    "PC2": "ADC2 ch0 (MF)",
    "PC3": "bed thermistor, ADC2 ch1 (stock config, MF)",
    "PC4": "current sense (OC)", "PC5": "current sense (OC)",
    "PC6": "TIMER7_CH0 motor PWM (OC)", "PC7": "TIMER7_CH1 motor PWM (OC)",
    "PC8": "TIMER7_CH2 motor PWM (OC)", "PC9": "TIMER7_CH3 motor PWM (OC)",
    "PD2": "BED HEATER (stock config)", "PD12": "chamber fan (stock config)",
    "PD14": "board fan (stock config)",
    "PE0": "front door (stock config)", "PE5": "chamber fan (stock config)",
    "PE11": "chamber fan (stock config)",
    "PE13": "CHAMBER HEATER (stock config)",
    "PE14": "heater controller fan (stock config)",
    "PF3": "ADC2 ch5 (MF)", "PF4": "ADC2 ch9 (MF)", "PF5": "ADC2 ch4 (MF)",
    "PF6": "ADC2 ch8 (MF)", "PF7": "ADC2 ch3 (MF)", "PF8": "ADC2 ch7 (MF)",
    "PF9": "ADC2 ch2 (MF)", "PF10": "ADC2 ch6 (MF)",
    "PH2": "step inhibit / 'TMC enable' (MF, stock config)",
    "PH3": "step inhibit / 'TMC enable' (MF, stock config)",
}

MODE_NAMES = {0: "in", 1: "out", 2: "AF", 3: "analog"}
SPEED_NAMES = {0: "low", 1: "med", 2: "high", 3: "vhigh"}
PULL_NAMES = {0: "-", 1: "up", 2: "down", 3: "rsvd"}
OC_MODES = {0: "timing", 1: "set-on-match", 2: "clear-on-match", 3: "toggle",
            4: "force-low", 5: "force-high", 6: "PWM0", 7: "PWM1"}


def decode_identity(v, out):
    cpuid = v.get("SCB_CPUID")
    if cpuid is not None:
        out.append("CPUID 0x%08X: implementer 0x%02X, part 0x%03X%s, r%dp%d" % (
            cpuid, bits(cpuid, 24, 31), bits(cpuid, 4, 15),
            " (Cortex-M7)" if bits(cpuid, 4, 15) == 0xC27 else "",
            bits(cpuid, 20, 23), bits(cpuid, 0, 3)))
    if "DBG_ID" in v:
        out.append("DBG_ID 0x%08X (compare with GigaDevice's table for "
                   "H737/H757)" % v["DBG_ID"])
    if "FMC_PID0" in v:
        out.append("FMC_PID0/1 0x%08X 0x%08X" % (v["FMC_PID0"],
                                                 v.get("FMC_PID1", 0)))
    d = v.get("SIG_DENSITY")
    if d is not None:
        out.append("Density word 0x%08X: main flash %d KB (high half); "
                   "low half %d "
                   "(SRAM size in KB on other GD32 families, unconfirmed here)"
                   % (d, d >> 16, d & 0xFFFF))
    for k in ("SIG_UID0", "SIG_UID1", "SIG_UID2"):
        if k in v:
            out.append("%s 0x%08X (address uncertain)" % (k, v[k]))


def decode_clocks(v, constants, out):
    ctl, cfg0 = v.get("RCU_CTL"), v.get("RCU_CFG0")
    if ctl is None or cfg0 is None:
        return None
    oscs = []
    for name, en, stb in (("HXTAL", 16, 17), ("IRC64M", 30, 31),
                          ("PLL0", 24, 25), ("PLL1", 26, 27), ("PLL2", 28, 29)):
        if (ctl >> en) & 1:
            oscs.append("%s on%s" % (
                name, ", stable" if (ctl >> stb) & 1 else ", NOT stable"))
    if (ctl >> 18) & 1:
        oscs.append("HXTAL bypass (external clock, not a crystal)")
    if (ctl >> 19) & 1:
        oscs.append("HXTAL clock monitor on")
    out.append("Oscillators: " + "; ".join(oscs))
    scss = bits(cfg0, 2, 3)
    ahb_div = AHB_DIV.get(bits(cfg0, 4, 7), 1)
    apb = {n: APB_DIV[bits(cfg0, lo, lo + 2)]
           for n, lo in (("APB1", 10), ("APB2", 13), ("APB4", 24),
                         ("APB3", 27))}
    out.append("System clock source (SCSS): %s; AHB /%d; %s" % (
        SCS_NAMES[scss], ahb_div,
        ", ".join("%s /%d" % kv for kv in sorted(apb.items()))))
    res = {"scss": SCS_NAMES[scss], "ahb_div": ahb_div, "apb_div": apb}
    pll0, pllall = v.get("RCU_PLL0"), v.get("RCU_PLLALL")
    if pll0 is not None and pllall is not None:
        psc = bits(pll0, 0, 5)
        n = bits(pll0, 6, 14) + 1
        p = bits(pll0, 16, 22) + 1
        rr = bits(pll0, 24, 30) + 1
        src = PLLSRC_NAMES[bits(pllall, 16, 17)]
        out.append("PLL0: source %s, PSC %d, N %d, P %d, R %d, input range "
                   "code %d" % (src, psc, n, p, rr, bits(pllall, 0, 1)))
        res["pll0"] = {"src": src, "psc": psc, "n": n, "p": p, "r": rr}
        sysclk = constants.get("CLOCK_FREQ")
        if scss == 3 and sysclk and psc:
            fin = float(sysclk) * p * psc / n
            out.append("  -> if CK_SYS = %.0f MHz (dictionary CLOCK_FREQ), the "
                       "PLL input (%s) is %.3f MHz"
                       % (sysclk / 1e6, src, fin / 1e6))
            res["pll_source_hz"] = fin
        if sysclk:
            ahb = float(sysclk) / ahb_div
            cfg1 = v.get("RCU_CFG1", 0)
            mul4 = (cfg1 >> 24) & 1
            tclk = {}
            for bus in ("APB1", "APB2"):
                d = apb[bus]
                if (not mul4 and d <= 2) or (mul4 and d <= 4):
                    tclk[bus] = ahb
                else:
                    tclk[bus] = ahb / d * (4 if mul4 else 2)
            res["timer_clock_hz"] = tclk
            out.append("  -> derived: AHB %.0f MHz, timer clock APB1 %.0f MHz, "
                       "APB2 %.0f MHz (TIMERSEL %d; derived, check)" % (
                           ahb / 1e6, tclk["APB1"] / 1e6, tclk["APB2"] / 1e6,
                           mul4))
    rst = v.get("RCU_RSTSCK")
    if rst is not None:
        flags = [n for b, n in ((25, "BOR"), (26, "pin"), (27, "power"),
                                (28, "software"),
                                (29, "FWDGT"), (30, "WWDGT"), (31, "low-power"))
                 if (rst >> b) & 1]
        out.append("Reset flags: %s; IRC32K %s (the free watchdog runs on "
                   "it)" % (
            ", ".join(flags) or "none", "on" if rst & 1 else "off"))
    return res


def decode_enables(v, out):
    on = []
    for reg, table in ENABLE_BITS.items():
        val = v.get("RCU_" + reg)
        if val is None:
            continue
        on += [name for b, name in sorted(table.items()) if (val >> b) & 1]
    out.append("Clocks on: " + ", ".join(on))
    return on


def decode_power(v, out):
    c2, c3 = v.get("PMU_CTL2"), v.get("PMU_CTL3")
    if c2 is None:
        out.append("PMU: not read (clock off)")
        return
    out.append("PMU_CTL2 0x%08X: BYPASS %d, LDOEN %d, DVSEN (DC-DC) %d, "
               "DVSRF %d" % (
        c2, c2 & 1, (c2 >> 1) & 1, (c2 >> 2) & 1, (c2 >> 16) & 1))
    if c3 is not None:
        out.append("PMU_CTL3 0x%08X: LDOVS (voltage scaling) %d, VOVRF %d" % (
            c3, bits(c3, 12, 14), (c3 >> 16) & 1))


def decode_gpio(v, out):
    ports = {}
    for port, _, _ in GPIO_PORTS:
        g = "GPIO" + port
        if g + "_CTL" not in v:
            out.append("Port %s: not read (clock off)" % port)
            continue
        ctl, om, sp, pud = (v[g + "_" + n] for n in ("CTL", "OMODE", "OSPD",
                                                     "PUD"))
        ist, oct_ = v[g + "_ISTAT"], v[g + "_OCTL"]
        af = v[g + "_AFSEL0"] | (v[g + "_AFSEL1"] << 32)
        rows = []
        out.append("Port %s:" % port)
        out.append("  pin   mode   type speed pull AF  out in  known use "
                   "(claims)")
        for pin in range(16):
            mode = bits(ctl, 2 * pin, 2 * pin + 1)
            row = {"mode": MODE_NAMES[mode],
                   "type": "od" if (om >> pin) & 1 else "pp",
                   "speed": SPEED_NAMES[bits(sp, 2 * pin, 2 * pin + 1)],
                   "pull": PULL_NAMES[bits(pud, 2 * pin, 2 * pin + 1)],
                   "af": bits(af, 4 * pin, 4 * pin + 3),
                   "out": (oct_ >> pin) & 1, "in": (ist >> pin) & 1}
            name = "P%s%d" % (port, pin)
            rows.append(row)
            out.append("  %-5s %-6s %-4s %-5s %-4s %-3s %-3s %-3s %s" % (
                name, row["mode"], row["type"] if mode in (1, 2) else "",
                row["speed"] if mode in (1, 2) else "", row["pull"],
                "AF%d" % row["af"] if mode == 2 else "",
                row["out"] if mode == 1 else "", row["in"],
                KNOWN_PINS.get(name, "")))
        ports[port] = rows
    return ports


def decode_timers(v, timer_clock, out):
    res = {}
    for tname, _, gate, _kind in TIMERS:
        if tname + "_CTL0" not in v:
            out.append("%s: not read (clock off)" % tname)
            continue
        ctl0, psc, car = (v[tname + "_CTL0"], v[tname + "_PSC"],
                          v[tname + "_CAR"])
        cam = bits(ctl0, 5, 6)
        align = "edge" if cam == 0 else "center %d" % cam
        line = "%s: %s, %s-aligned%s, PSC %d, CAR %d" % (
            tname, "RUNNING" if ctl0 & 1 else "stopped", align,
            ", down" if (ctl0 >> 4) & 1 and cam == 0 else "", psc, car)
        tclk = (timer_clock or {}).get(gate[0].replace("EN", ""))
        if tclk and car:
            per = (car + 1) * (psc + 1) * (2 if cam else 1)
            hz = tclk / per
            line += (", -> %.1f kHz (derived)" % (hz / 1e3) if hz >= 1000
                     else ", -> %.3f Hz (derived)" % hz)
        out.append(line)
        ctl2 = v.get(tname + "_CTL2", 0)
        chctl2 = v[tname + "_CHCTL2"]
        chans = []
        for ch in range(4):
            chctl = v[tname + ("_CHCTL0" if ch < 2 else "_CHCTL1")]
            sh = 8 * (ch % 2)
            if not channel_is_output(chctl, ch):
                desc = "input/capture"
            else:
                ocm = (bits(chctl, 4 + sh, 6 + sh)
                       | (bits(chctl, 16 + sh, 16 + sh) << 3))
                desc = OC_MODES.get(ocm, "mode %d" % ocm)
                cv = v.get("%s_CH%dCV" % (tname, ch))
                if cv is not None:
                    desc += " CV %d" % cv
                    if car:
                        desc += " (%.1f%%)" % (100.0 * cv / (car + 1))
            en = (chctl2 >> (4 * ch)) & 1
            pol = (chctl2 >> (4 * ch + 1)) & 1
            nen = (chctl2 >> (4 * ch + 2)) & 1
            desc += ", out %s%s%s" % ("on" if en else "off",
                                      " inverted" if pol else "",
                                      ", CH%dN on" % ch if nen else "")
            if (ctl2 >> (28 + ch)) & 1:
                desc += ", composite PWM"
            chans.append(desc)
            out.append("  CH%d: %s" % (ch, desc))
        cchp = v.get(tname + "_CCHP")
        if cchp is not None:
            out.append("  CCHP 0x%08X: POEN %d, OAEN %d, dead time code %d, "
                       "BRK0EN %d (polarity %d), BRK1EN %d, ROS %d, IOS %d, "
                       "PROT %d" % (
                           cchp, (cchp >> 15) & 1, (cchp >> 14) & 1,
                           cchp & 0xFF, (cchp >> 12) & 1, (cchp >> 13) & 1,
                           (cchp >> 24) & 1, (cchp >> 11) & 1,
                           (cchp >> 10) & 1, bits(cchp, 8, 9)))
            out.append("  CTL1 idle states 0x%02X, AFCTL0 0x%08X, AFCTL1 "
                       "0x%08X" % (
                           bits(v[tname + "_CTL1"], 8, 15),
                           v.get(tname + "_AFCTL0", 0),
                           v.get(tname + "_AFCTL1", 0)))
        res[tname] = {"running": ctl0 & 1, "align": align, "psc": psc,
                      "car": car, "channels": chans}
    return res


def decode_adcs(v, out):
    for aname, _, _ in ADC_BASES:
        if aname + "_CTL1" not in v:
            out.append("%s: not read (clock off)" % aname)
            continue
        c0, c1 = v[aname + "_CTL0"], v[aname + "_CTL1"]
        rl = bits(v[aname + "_RSQ0"], 20, 23) + 1
        il = bits(v[aname + "_ISQ0"], 20, 21) + 1
        chans = set()
        for name in ["RSQ%d" % i for i in range(9)] + ["ISQ0", "ISQ1", "ISQ2"]:
            val = v[aname + "_" + name]
            chans.add(bits(val, 0, 4))
            chans.add(bits(val, 16, 20))
        out.append("%s: %s, DMA %d, scan %d, regular trigger mode %d, "
                   "inserted trigger mode %d, resolution code %d, regular "
                   "length %d, inserted length %d, channel fields seen %s "
                   "(ranks not decoded)" % (
                       aname, "ON" if c1 & 1 else "off", (c1 >> 8) & 1,
                       (c0 >> 8) & 1,
                       bits(c1, 28, 29), bits(c1, 20, 21), bits(c0, 24, 25), rl,
                       il, sorted(chans)))
    for k in ("ADC0_SYNCCTL", "ADC2_SYNCCTL"):
        if k in v:
            out.append("%s 0x%08X: sync mode %d, clock prescaler %d, "
                       "sync clock %d" % (
                           k, v[k], bits(v[k], 0, 3), bits(v[k], 20, 23),
                           bits(v[k], 16, 19)))


def decode_routing(v, out):
    for name, _ in TRIGSEL_REGS:
        val = v.get("TRIGSEL_" + name)
        if val:
            out.append("TRIGSEL %s 0x%08X (input IDs per byte: %s)" % (
                name, val,
                ", ".join("%d" % bits(val, 8 * i, 8 * i + 7)
                          for i in range(4))))
    if "TRIGSEL_ADC0" not in v:
        out.append("TRIGSEL: not read (clock off)")
    for i in range(16):
        val = v.get("DMAMUX_RM_CH%dCFG" % i)
        if val:
            out.append("DMAMUX channel %d: request ID %d (raw 0x%08X)"
                       % (i, val & 0xFF, val))
    names = {r.addr: r.full for r in build_registers()}
    adc_data = {}
    for aname, base, _ in ADC_BASES:
        adc_data[base + 0x64] = aname + "_RDATA"
        for i in range(4):
            adc_data[base + 0x54 + 4 * i] = "%s_IDATA%d" % (aname, i)
    for dname, _, _ in DMA_BASES:
        for ch in range(8):
            ctl = v.get("%s_CH%dCTL" % (dname, ch))
            if ctl is None or not ctl & 1:
                continue
            pa = v.get("%s_CH%dPADDR" % (dname, ch), 0)
            out.append("%s channel %d ENABLED: CTL 0x%08X, peripheral 0x%08X "
                       "%s" % (
                dname, ch, ctl, pa, adc_data.get(pa, names.get(pa, ""))))


def decode_fmc(v, out):
    ob = v.get("FMC_OBSTAT0_EFT")
    if ob is None:
        return
    spc = bits(ob, 8, 15)
    level = {0xAA: "no protection", 0xCC: "HIGH (permanent)"}.get(spc, "low")
    out.append("Option bytes (effective): SPC 0x%02X = %s; BOR threshold %d; "
               "NWDG_HW %d (1 = software watchdog); SCR %d" % (
                   spc, level, bits(ob, 2, 3), (ob >> 4) & 1, (ob >> 21) & 1))
    if v.get("FMC_OBSTAT0_MDF") not in (None, ob):
        out.append("  pending option byte changes: OBSTAT0_MDF 0x%08X differs"
                   % v["FMC_OBSTAT0_MDF"])
    bt = v.get("FMC_BTADDR_EFT")
    if bt is not None:
        out.append("Boot addresses: BOOT0 low -> 0x%08X, BOOT0 high -> 0x%08X "
                   "(factory: 0x08000000 / 0x1FF00000, the ROM boot loader)" % (
                       (bt & 0xFFFF) << 16, (bt >> 16) << 16))
    wp = v.get("FMC_WP_EFT")
    if wp is not None:
        out.append("Erase/program protection WP_EFT 0x%08X (bits 0-29; check "
                   "the manual for which value means protected)" % wp)
    for k in ("FMC_DCRPADDR_EFT", "FMC_SCRADDR_EFT"):
        if k in v:
            out.append("%s 0x%08X" % (k, v[k]))


def summarize(result):
    v = result["values"]
    out = []
    out.append("== Main board dump, state %s, %s ==" % (
        result.get("state"), result.get("time")))
    if "get_config" in result:
        out.append("get_config: %s" % result["get_config"])
    if result.get("error"):
        out.append("ERROR: " + result["error"])
    out.append("-- Identity")
    decode_identity(v, out)
    out.append("-- Clocks")
    clk = decode_clocks(v, result.get("constants", {}), out) or {}
    decode_enables(v, out)
    out.append("-- Power")
    decode_power(v, out)
    out.append("-- Flash controller")
    decode_fmc(v, out)
    out.append("-- Timers")
    decoded = {"clocks": clk}
    decoded["timers"] = decode_timers(v, clk.get("timer_clock_hz"), out)
    out.append("-- ADCs")
    decode_adcs(v, out)
    out.append("-- Trigger and DMA routing")
    decode_routing(v, out)
    out.append("-- GPIO")
    decoded["gpio"] = decode_gpio(v, out)
    out.append("-- Skipped: %d registers (clock off or channel not an "
               "output); read: %d" % (
                   len(result.get("skipped", {})), len(v)))
    return "\n".join(out), decoded


# ---------------------------------------------------------------------------
# Self-test: a fake board with a plausible stock state


def fake_values(regs):
    """A register image as stock might leave it: clocks for GPIOA-E/H, TIMER3,
    TIMER7, TIMER2, TIMER4, TIMER22, ADC0-2, DMA0, DMAMUX, TRIGSEL, SYSCFG on;
    TIMER0, TIMER1, PMU and GPIOF/G/J/K off. Every gated register of a
    clock-off peripheral is left out, so reading one fails the test."""
    v = {}
    put = lambda name, val: v.__setitem__(addr_of[name], val)  # noqa: E731
    addr_of = {r.full: r.addr for r in regs}
    for r in regs:
        if r.gate is None:
            v[r.addr] = 0
    put("SCB_CPUID", 0x411FC271)
    put("SIG_DENSITY", 0x04000400)
    put("FMC_OBSTAT0_EFT", 0x0000AA00 | (1 << 4))
    put("FMC_OBSTAT0_MDF", 0x0000AA00 | (1 << 4))
    put("FMC_BTADDR_EFT", 0x1FF00800)
    put("RCU_CTL",
        (1 << 16) | (1 << 17) | (1 << 24) | (1 << 25) | (1 << 30) | (1 << 31))
    put("RCU_CFG0",
        3 | (3 << 2) | (8 << 4) | (4 << 10) | (4 << 13) | (4 << 24) | (4 << 27))
    # 25 MHz / 5 = 5 MHz, x 120 = 600 MHz VCO, P = 1
    put("RCU_PLL0", 5 | ((120 - 1) << 6) | (0 << 16) | ((2 - 1) << 24))
    put("RCU_PLLALL", (2 << 16) | 2)
    put("RCU_AHB4EN", 0b0010011111)
    put("RCU_APB1EN", (1 << 1) | (1 << 2) | (1 << 3) | (1 << 6))
    put("RCU_APB2EN",
        (1 << 1) | (1 << 4) | (1 << 8) | (1 << 9) | (1 << 10) | (1 << 31))
    put("RCU_AHB1EN", (1 << 21) | (1 << 23))
    put("RCU_APB4EN", 1)
    put("RCU_RSTSCK", (1 << 26) | (1 << 27))
    enabled = {"AHB4EN": 0b0010011111,
               "APB1EN": (1 << 1) | (1 << 2) | (1 << 3) | (1 << 6),
               "APB2EN": (1 << 1) | (1 << 4) | (1 << 8) | (1 << 9) | (1 << 10)
               | (1 << 31),
               "AHB1EN": (1 << 21) | (1 << 23), "APB4EN": 1}
    for r in regs:
        if r.gate and (enabled.get(r.gate[0], 0) >> r.gate[1]) & 1:
            v[r.addr] = 0
    # TIMER2 channels 0 and 1 in input capture: their value registers must
    # not be read, so the fake board doesn't answer for them.
    put("TIMER2_CHCTL0", 1 | (1 << 8))
    for name in ("TIMER2_CH0CV", "TIMER2_CH1CV", "TIMER2_CH0COMV_ADD",
                 "TIMER2_CH1COMV_ADD"):
        del v[addr_of[name]]
    # PB6-PB9 AF2 (TIMER3), PC6-PC9 AF3 (TIMER7), PA9/PA10 AF7, PD2 output low.
    put("GPIOB_CTL", sum(2 << (2 * p) for p in (6, 7, 8, 9)))
    put("GPIOB_AFSEL0", (2 << 24) | (2 << 28))
    put("GPIOB_AFSEL1", 2 | (2 << 4))
    put("GPIOC_CTL",
        sum(2 << (2 * p) for p in (6, 7, 8, 9)) | (3 << 0) | (3 << 2))
    put("GPIOC_AFSEL0", (3 << 24) | (3 << 28))
    put("GPIOC_AFSEL1", 3 | (3 << 4))
    put("GPIOA_CTL", (2 << 18) | (2 << 20) | (2 << 26) | (2 << 28))
    put("GPIOA_AFSEL1", (7 << 4) | (7 << 8))
    put("GPIOD_CTL", 1 << 4)
    for t in ("TIMER3", "TIMER7"):
        put(t + "_CTL0", 1)
        put(t + "_CAR", 14999)
        put(t + "_CHCTL0", (6 << 4) | (6 << 12))
        put(t + "_CHCTL1", (6 << 4) | (6 << 12))
        put(t + "_CHCTL2", 0x1111)
        put(t + "_CTL2", 0xF << 28)
        for ch in range(4):
            v[addr_of["%s_CH%dCV" % (t, ch)]] = 7500
            v[addr_of["%s_CH%dCOMV_ADD" % (t, ch)]] = 0
    put("TIMER7_CCHP", 1 << 15)
    put("TIMER22_CTL0", 1)
    put("TIMER22_CAR", 0xFFFFFFFF)
    put("ADC0_CTL1", 1 | (1 << 8))
    put("ADC2_CTL1", 1)
    put("DMA0_CH0CTL", 1)
    put("DMA0_CH0PADDR", 0x40012400 + 0x64)
    put("DMAMUX_RM_CH0CFG", 9)
    return v


def self_test():
    regs = build_registers()
    check_tables(regs)
    fake = FakeTransport(fake_values(regs))
    result = dump(fake, fake.identify(), regs, "self-test")
    assert "error" not in result, result.get("error")
    text, decoded = summarize(result)
    # Gating: nothing of TIMER1, TIMER0, GPIOF or PMU was read.
    read_names = {r.full for r in regs if r.addr in set(fake.reads)}
    for bad in ("TIMER1_CTL0", "TIMER0_CCHP", "GPIOF_CTL", "PMU_CTL2",
                "TIMER2_CH0CV", "TIMER2_CH1COMV_ADD"):
        assert bad not in read_names, bad + " was read"
    for good in ("TIMER3_CH0CV", "TIMER2_CH2CV", "GPIOH_CTL",
                 "FMC_OBSTAT0_EFT"):
        assert good in read_names, good + " was not read"
    # Refusals: an unknown address, an excluded register, a write command.
    reader = Reader(fake, regs)
    for addr in (0x40012464, 0x08000000, 0x40011024, 0x58020018):
        try:
            reader.read32(addr)
        except DumpError:
            pass
        else:
            raise AssertionError("read of %08x not refused" % addr)
    for msg in ("debug_write order=2 addr=1 val=0", "reset", "emergency_stop"):
        try:
            fake.command(msg, "x")
        except DumpError:
            pass
        else:
            raise AssertionError("command %r not refused" % msg)
    # Decoding of the fake's settings.
    pb = decoded["gpio"]["B"]
    assert pb[6]["mode"] == "AF" and pb[6]["af"] == 2, pb[6]
    assert decoded["gpio"]["C"][9]["af"] == 3
    assert abs(decoded["clocks"]["pll_source_hz"] - 25e6) < 1, decoded["clocks"]
    assert abs(decoded["clocks"]["timer_clock_hz"]["APB1"] - 300e6) < 1
    assert "20.0 kHz" in text, "TIMER3 period not decoded as 20 kHz"
    # A board that answers with a non-GD32 dictionary is refused.
    other = FakeTransport({}, {"MCU": "stm32f103xe"})
    try:
        dump(other, other.identify(), regs, "x")
    except DumpError:
        pass
    else:
        raise AssertionError("non-GD32 board not refused")
    assert not other.reads
    print(text)
    print("self-test passed: %d registers in the list, %d read from the fake, "
          "%d skipped" % (len(regs), len(fake.reads), len(result["skipped"])))
    return 0


# ---------------------------------------------------------------------------


def print_list(regs):
    print("%-26s %-10s %-14s %-9s %s" % ("register", "address", "clock gate",
                                         "source", "note"))
    for r in regs:
        gate = "RCU_%s.%d" % r.gate if r.gate else "always"
        note = r.note + (" [only if %s says output]" % r.cond[0]
                         if r.cond else "")
        print("%-26s 0x%08X %-14s %-9s %s" % (r.full, r.addr, gate, r.src,
                                              note))
    print()
    print("Never read (%d addresses):" % len(EXCLUDED))
    for a, n, why in EXCLUDED:
        print("  %-22s 0x%08X %s" % (n, a, why))
    print()
    print("%d registers in the list. Sources:" % len(regs))
    for k, s in SOURCES.items():
        print("  %-9s %s" % (k, s))


def diff(a_path, b_path):
    with open(a_path) as f:
        a = json.load(f)
    with open(b_path) as f:
        b = json.load(f)
    va, vb = a["values"], b["values"]
    for k in sorted(set(va) | set(vb)):
        x, y = va.get(k), vb.get(k)
        if x != y:
            fmt = lambda z: "-" if z is None else "0x%08X" % z  # noqa: E731
            print("%-26s %s -> %s" % (k, fmt(x), fmt(y)))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    ap.add_argument("--state", default="a",
                    help="label for the board state (a, b, ...)")
    ap.add_argument("--out",
                    help="JSON output (default /tmp/mainboard-dump-STATE.json)")
    ap.add_argument("--list", action="store_true",
                    help="print the register list and exit")
    ap.add_argument("--include-uncertain", action="store_true",
                    help="also read registers whose address is not confirmed "
                         "(UID)")
    ap.add_argument("--fake", metavar="VALUES.json",
                    help="dry run against a fake board: JSON {\"0xADDR\": "
                         "value}")
    ap.add_argument("--self-test", action="store_true",
                    help="dry run against a built-in fake board, with checks")
    ap.add_argument("--diff", nargs=2, metavar=("A.json", "B.json"))
    args = ap.parse_args(argv)

    regs = build_registers(args.include_uncertain)
    check_tables(regs)
    if args.list:
        print_list(regs)
        return 0
    if args.self_test:
        return self_test()
    if args.diff:
        return diff(*args.diff)
    out_path = args.out or "/tmp/mainboard-dump-%s.json" % args.state

    def job(transport, info):
        return dump(transport, info, regs, args.state)

    if args.fake:
        with open(args.fake) as f:
            values = {int(k, 0): int(v) for k, v in json.load(f).items()}
        fake = FakeTransport(values)
        result = job(fake, fake.identify())
    else:
        res = run_on_board(args.port, args.baud, job)
        if "error" in res:
            print("%s: %s" % (args.port, res["error"]))
            return 1
        result = res["result"]
    text, decoded = summarize(result)
    result["decoded"] = decoded
    with open(out_path, "w") as f:
        json.dump(result, f, indent=1, sort_keys=True)
    print(text)
    print("JSON: " + out_path)
    return 2 if result.get("error") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
