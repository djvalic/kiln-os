// SWD debug probe for the Creator 5 main board's GD32H7 (ESPHome)
//
// Watches the running board without stopping it, halts it the moment a
// trigger fires (Klipper's timer system stopped, by default), puts the
// motor outputs in their off state, and leaves the halted core for the
// host to read. The SWD layer is the SH03 dryer updater's (sh03_swd).
//
// Copyright (C) 2026  Hunter Laux
//
// This file may be distributed under the terms of the GNU GPLv3 license.

#include "kiln_swd.h"

#include <algorithm>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "driver/gpio.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "esphome/core/log.h"

namespace esphome::kiln_swd {

static const char *const TAG = "kiln_swd";

// ---- target constants -------------------------------------------------------
// Cortex-M7 system control space
static constexpr uint32_t CPUID = 0xE000ED00;
static constexpr uint32_t ICSR = 0xE000ED04;
static constexpr uint32_t AIRCR = 0xE000ED0C;
static constexpr uint32_t CCR = 0xE000ED14;
static constexpr uint32_t CCSIDR = 0xE000ED80;
static constexpr uint32_t CSSELR = 0xE000ED84;
static constexpr uint32_t DHCSR = 0xE000EDF0;
static constexpr uint32_t DCRSR = 0xE000EDF4;
static constexpr uint32_t DCRDR = 0xE000EDF8;
static constexpr uint32_t DEMCR = 0xE000EDFC;
static constexpr uint32_t DCCSW = 0xE000EF6C;  // D-cache clean by set/way
static constexpr uint32_t DWT_PCSR = 0xE000101C;
static constexpr uint32_t SYST_VAL = 0xE000E018;
// GD32H7
static constexpr uint32_t DBG_ID = 0xE00E1000;
static constexpr uint32_t DBG_CTL4 = 0xE00E1054;
static constexpr uint32_t DBG_CTL4_FWDGT_HOLD = 1u << 18;
static constexpr uint32_t GPIOA = 0x58020000, GPIOB = 0x58020400, GPIOC = 0x58020800;
static constexpr uint32_t GPIO_CTL = 0x00, GPIO_OMODE = 0x04, GPIO_PUD = 0x0C, GPIO_BOP = 0x18;

static constexpr uint8_t DP_IDCODE = 0x0, DP_ABORT = 0x0, DP_CTRLSTAT = 0x4, DP_SELECT = 0x8, DP_RDBUFF = 0xC;
static constexpr uint8_t AP_CSW = 0x00, AP_TAR = 0x04, AP_DRW = 0x0C;
static constexpr uint32_t CSW_32 = 0x23000002, CSW_32_INC = 0x23000012;

// Words every snapshot records (after the core registers)
struct Named {
  const char *name;
  uint32_t addr;
};
static const Named SNAP_WORDS[] = {
    {"icsr", 0xE000ED04},     {"vtor", 0xE000ED08},       {"shcsr", 0xE000ED24},     {"cfsr", 0xE000ED28},
    {"hfsr", 0xE000ED2C},     {"mmfar", 0xE000ED34},      {"bfar", 0xE000ED38},      {"syst_ctrl", 0xE000E010},
    {"syst_load", 0xE000E014}, {"syst_val", 0xE000E018},  {"nvic_iser0", 0xE000E100}, {"nvic_iser1", 0xE000E104},
    {"nvic_iser2", 0xE000E108}, {"nvic_ispr0", 0xE000E200}, {"nvic_ispr1", 0xE000E204}, {"nvic_ispr2", 0xE000E208},
    {"nvic_iabr0", 0xE000E300}, {"nvic_iabr1", 0xE000E304}, {"nvic_iabr2", 0xE000E308}, {"dwt_cyccnt", 0xE0001004},
    {"rcu_rstsck", 0x58024474}, {"overrun_why", 0x20000100}, {"overrun_value", 0x20000104},
    {"overrun_took_max", 0x20000108}, {"ctl_steps", 0x20000180}, {"ctl_gap_max", 0x20000184},
    {"ctl_gap_at", 0x20000188}, {"ctl_last", 0x2000018C},
};
// DCRSR register selectors
static const struct {
  const char *name;
  uint32_t sel;
} CORE_REGS[] = {
    {"r0", 0},   {"r1", 1},   {"r2", 2},     {"r3", 3},    {"r4", 4},   {"r5", 5},    {"r6", 6},
    {"r7", 7},   {"r8", 8},   {"r9", 9},     {"r10", 10},  {"r11", 11}, {"r12", 12},  {"sp", 13},
    {"lr", 14},  {"pc", 15},  {"xpsr", 16},  {"msp", 17},  {"psp", 18}, {"special", 20},
};

// ---- component --------------------------------------------------------------
void KilnSwd::setup() {
  this->clk_->setup();
  this->dio_->setup();
  // Weakest drive: slower edges, less ringing on unterminated wires.
  gpio_set_drive_capability((gpio_num_t) this->clk_->get_pin(), GPIO_DRIVE_CAP_0);
  gpio_set_drive_capability((gpio_num_t) this->dio_->get_pin(), GPIO_DRIVE_CAP_0);
  this->idle_pins_();
  auto *base = web_server_base::global_web_server_base;
  if (base == nullptr) {
    ESP_LOGE(TAG, "web_server_base not found");
    this->mark_failed();
    return;
  }
  base->add_handler(this);
  // Same priority as the main loop: FreeRTOS time-slices the two.
  xTaskCreate(KilnSwd::worker_entry_, "kiln_swd", 6144, this, 1, &this->worker_);
}

void KilnSwd::dump_config() {
  ESP_LOGCONFIG(TAG, "Creator 5 main board SWD probe");
  LOG_PIN("  SWCLK: ", this->clk_);
  LOG_PIN("  SWDIO: ", this->dio_);
  ESP_LOGCONFIG(TAG, "  Clock delay: %u us", (unsigned) this->delay_us_);
}

// ---- SWD bit level ----------------------------------------------------------
// Clock idles high. Host changes SWDIO while SWCLK is low; the target samples
// on the rising edge and changes its output after it.
void KilnSwd::drive_() {
  if (!this->driving_) {
    this->dio_->digital_write(true);
    this->dio_->pin_mode(gpio::FLAG_OUTPUT);
    this->driving_ = true;
  }
}

void KilnSwd::release_() {
  if (this->driving_) {
    this->dio_->pin_mode(gpio::FLAG_INPUT | gpio::FLAG_PULLUP);
    this->driving_ = false;
  }
}

void KilnSwd::idle_pins_() {
  // Leave both lines high-impedance while not in use.
  this->clk_->pin_mode(gpio::FLAG_INPUT);
  this->dio_->pin_mode(gpio::FLAG_INPUT);
  this->driving_ = false;
}

void KilnSwd::write_bits_(uint32_t v, int n) {
  for (int i = 0; i < n; i++) {
    this->dio_->digital_write(v & 1);
    v >>= 1;
    this->clk_->digital_write(false);
    esp_rom_delay_us(this->delay_us_);
    this->clk_->digital_write(true);
    esp_rom_delay_us(this->delay_us_);
  }
}

uint32_t KilnSwd::read_bits_(int n) {
  uint32_t v = 0;
  for (int i = 0; i < n; i++) {
    this->clk_->digital_write(false);
    esp_rom_delay_us(this->delay_us_);
    if (this->dio_->digital_read())
      v |= 1u << i;
    this->clk_->digital_write(true);
    esp_rom_delay_us(this->delay_us_);
  }
  return v;
}

// ---- SWD transactions -------------------------------------------------------
bool KilnSwd::xfer_once_(bool ap, bool rnw, uint8_t a, uint32_t *data) {
  uint32_t req = 1u | (ap << 1) | (rnw << 2) | (((a >> 2) & 3u) << 3);
  req |= (__builtin_popcount((req >> 1) & 0xF) & 1u) << 5;
  req |= 1u << 7;  // park
  for (int tries = 0; tries < 500; tries++) {
    this->drive_();
    this->write_bits_(req, 8);
    this->release_();
    this->read_bits_(1);  // turnaround
    uint32_t ack = this->read_bits_(3);
    if (ack == 1) {
      if (rnw) {
        uint32_t v = this->read_bits_(32);
        uint32_t p = this->read_bits_(1);
        this->read_bits_(1);  // turnaround
        this->drive_();
        this->write_bits_(0, 2);
        if ((uint32_t) (__builtin_popcount(v) & 1) != p) {
          this->last_ack_ = 1;
          this->last_error_ = "SWD read parity error (signal integrity?)";
          return false;
        }
        if (data != nullptr)
          *data = v;
        return true;
      }
      this->read_bits_(1);  // turnaround
      this->drive_();
      this->write_bits_(*data, 32);
      this->write_bits_(__builtin_popcount(*data) & 1, 1);
      this->write_bits_(0, 2);
      return true;
    }
    this->read_bits_(1);  // turnaround back to host
    this->drive_();
    this->write_bits_(0, 2);
    if (ack == 2) {  // WAIT
      esp_rom_delay_us(20);
      continue;
    }
    if (ack == 4) {
      this->last_ack_ = 4;
      this->last_error_ = "SWD FAULT response";
      uint32_t clr = 0x1E;
      this->xfer_once_(false, false, DP_ABORT, &clr);
      return false;
    }
    this->last_ack_ = ack;
    this->last_error_ = ack == 7 ? "no SWD response, SWDIO stays high (wiring? SWD disabled?)"
                                 : (ack == 0 ? "SWDIO held low (shorted? pins swapped?)" : "garbled SWD ack (signal integrity?)");
    return false;
  }
  this->last_ack_ = 2;
  this->last_error_ = "SWD WAIT timeout";
  return false;
}

// Line reset + JTAG->SWD + IDCODE, without touching the AP. Retries for a
// while: after a desync the target may need a moment.
bool KilnSwd::line_reset_and_id_(uint32_t *idcode) {
  this->drive_();
  this->write_bits_(0xFFFFFFFF, 32);  // line reset (>= 50 ones)
  this->write_bits_(0xFFFFFFFF, 32);
  this->write_bits_(0xE79E, 16);  // JTAG -> SWD
  this->write_bits_(0xFFFFFFFF, 32);
  this->write_bits_(0xFFFFFFFF, 32);
  this->write_bits_(0, 8);
  uint32_t id = 0;
  if (!this->xfer_once_(false, true, DP_IDCODE, &id))
    return false;
  if (idcode != nullptr)
    *idcode = id;
  return true;
}

bool KilnSwd::resync_() {
  for (int i = 0; i < 50; i++) {
    uint32_t clr = 0x1E, sel = 0, pwr = 0x50000000;
    if (this->line_reset_and_id_() && this->xfer_once_(false, false, DP_ABORT, &clr) &&
        this->xfer_once_(false, false, DP_SELECT, &sel) && this->xfer_once_(false, false, DP_CTRLSTAT, &pwr)) {
      this->resyncs_++;
      if (i > 0) {
        ESP_LOGV(TAG, "SWD resync needed %d attempts", i + 1);
      }
      return true;
    }
    vTaskDelay(2);  // a real yield (delay(1) can busy-wait): keep the task watchdog fed
  }
  return false;
}

// Transfer with recovery: on a missing/garbled response, resync and retry.
// AP registers (CSW/TAR) survive a line reset; posted AP read data does not,
// so block reads compare resyncs_ and redo the block.
bool KilnSwd::xfer_(bool ap, bool rnw, uint8_t a, uint32_t *data) {
  for (int attempt = 0; attempt < 4; attempt++) {
    if (this->xfer_once_(ap, rnw, a, data))
      return true;
    if (this->last_ack_ == 4 || this->last_ack_ == 2)  // FAULT / WAIT timeout: real errors
      return false;
    ESP_LOGV(TAG, "SWD %s %s 0x%x failed (%s), resyncing", ap ? "AP" : "DP", rnw ? "read" : "write", a,
             this->last_error_);
    if (!this->resync_())
      return false;
  }
  return false;
}

bool KilnSwd::connect_(uint32_t *idcode) {
  this->clk_->digital_write(true);
  this->clk_->pin_mode(gpio::FLAG_OUTPUT);
  this->driving_ = false;
  this->drive_();
  this->write_bits_(0xFFFFFFFF, 32);  // line reset (>= 50 ones)
  this->write_bits_(0xFFFFFFFF, 32);
  this->write_bits_(0xE79E, 16);  // JTAG -> SWD
  this->write_bits_(0xFFFFFFFF, 32);
  this->write_bits_(0xFFFFFFFF, 32);
  this->write_bits_(0, 8);
  uint32_t id = 0, st = 0;
  if (!this->dp_read_(DP_IDCODE, &id))
    return false;
  if (idcode != nullptr)
    *idcode = id;
  if (!this->dp_write_(DP_ABORT, 0x1E) || !this->dp_write_(DP_SELECT, 0) ||
      !this->dp_write_(DP_CTRLSTAT, 0x50000000))  // CSYSPWRUPREQ | CDBGPWRUPREQ
    return false;
  for (int i = 0; i < 100; i++) {
    if (!this->dp_read_(DP_CTRLSTAT, &st))
      return false;
    if ((st & 0xA0000000) == 0xA0000000) {
      this->csw_ = 0;
      return true;
    }
  }
  this->last_error_ = "debug power-up not acknowledged";
  return false;
}

bool KilnSwd::set_csw_(uint32_t csw) {
  if (this->csw_ == csw)
    return true;
  if (!this->ap_write_(AP_CSW, csw))
    return false;
  this->csw_ = csw;
  return true;
}

bool KilnSwd::read32_(uint32_t addr, uint32_t *v) {
  return this->set_csw_(CSW_32) && this->ap_write_(AP_TAR, addr) && this->xfer_(true, true, AP_DRW, nullptr) &&
         this->dp_read_(DP_RDBUFF, v);
}

bool KilnSwd::write32_(uint32_t addr, uint32_t v) {
  return this->set_csw_(CSW_32) && this->ap_write_(AP_TAR, addr) && this->ap_write_(AP_DRW, v);
}

bool KilnSwd::read_chunk_(uint32_t addr, uint32_t *out, size_t chunk) {
  if (!this->set_csw_(CSW_32_INC) || !this->ap_write_(AP_TAR, addr) ||
      !this->xfer_(true, true, AP_DRW, nullptr))  // prime the pipeline
    return false;
  for (size_t i = 0; i + 1 < chunk; i++) {
    if (!this->xfer_(true, true, AP_DRW, &out[i]))
      return false;
  }
  return this->dp_read_(DP_RDBUFF, &out[chunk - 1]);
}

bool KilnSwd::read_block_(uint32_t addr, uint32_t *out, size_t nwords) {
  while (nwords > 0) {
    // TAR auto-increment only wraps inside 1 KiB: reload it per chunk.
    // Small chunks: one glitch only costs a short re-read.
    size_t chunk = std::min<size_t>({nwords, (size_t) 32, (size_t) ((0x400 - (addr & 0x3FF)) >> 2)});
    int tries = 0;
    uint32_t again[32];
    for (;;) {
      uint32_t before = this->resyncs_;
      // Read twice and require identical copies: a bit slip on SWCLK can
      // pass the parity check (seen with the XIAO powered by the dryer only).
      if (this->read_chunk_(addr, out, chunk) && this->read_chunk_(addr, again, chunk) &&
          this->resyncs_ == before) {
        if (memcmp(out, again, chunk * 4) == 0)
          break;
        this->last_error_ = "two reads disagree (bit slip)";
      }
      // Lost sync (e.g. a glitch on SWCLK): line reset + reconnect, retry.
      if (++tries > 20)
        return false;
      this->resyncs_++;
      ESP_LOGW(TAG, "read @%08x failed (%s), retry %d", (unsigned) addr, this->last_error_, tries);
      vTaskDelay(2);
      if (!this->connect_())
        continue;
    }
    out += chunk;
    addr += chunk * 4;
    nwords -= chunk;
    // Bit-banging busy-waits; give the (single) core back every 1 KiB so the
    // idle task and Wi-Fi run and the task watchdog stays quiet.
    vTaskDelay(2);
  }
  return true;
}

// ---- target -----------------------------------------------------------------
bool KilnSwd::take_(uint32_t wait_ms) {
  uint32_t t0 = millis();
  for (;;) {
    bool expected = false;
    if (this->busy_.compare_exchange_strong(expected, true))
      return true;
    if (millis() - t0 > wait_ms)
      return false;
    vTaskDelay(pdMS_TO_TICKS(5));
  }
}

bool KilnSwd::is_halted_() {
  uint32_t v = 0;
  return this->read32_(DHCSR, &v) && (v & (1u << 17));
}

// The motor power stage's off state, as the firmware's creator5_stage_off
// sets it: PA0-PA3, PB6-PB9 and PC6-PC9 plain push-pull outputs driven low
// (both AT8236 inputs low: the bridges float). Level first, then the mode,
// so no pin is driven high on the way. The PWM timers keep running; their
// outputs no longer reach the pins.
bool KilnSwd::motors_off_() {
  static const struct {
    uint32_t base, mask;
  } PORTS[] = {{GPIOA, 0x000F}, {GPIOB, 0x03C0}, {GPIOC, 0x03C0}};
  for (const auto &p : PORTS) {
    uint32_t m2 = 0;
    for (int i = 0; i < 16; i++)
      if (p.mask & (1u << i))
        m2 |= 3u << (i * 2);
    uint32_t omode = 0, pud = 0, ctl = 0;
    if (!this->write32_(p.base + GPIO_BOP, p.mask << 16) || !this->read32_(p.base + GPIO_OMODE, &omode) ||
        !this->write32_(p.base + GPIO_OMODE, omode & ~p.mask) || !this->read32_(p.base + GPIO_PUD, &pud) ||
        !this->write32_(p.base + GPIO_PUD, pud & ~m2) || !this->read32_(p.base + GPIO_CTL, &ctl) ||
        !this->write32_(p.base + GPIO_CTL, (ctl & ~m2) | (0x55555555u & m2)))
      return false;
  }
  return true;
}

// Order: keep the watchdog from resetting a halted core, motor outputs
// off, halt, then make RAM readable (the core's D-cache is write-back).
bool KilnSwd::safe_halt_(std::string &log) {
  uint32_t dbg = 0;
  if (!this->read32_(DBG_CTL4, &dbg) || !this->write32_(DBG_CTL4, dbg | DBG_CTL4_FWDGT_HOLD)) {
    log += "watchdog hold failed; ";
    return false;
  }
  if (!this->motors_off_()) {
    log += "motor outputs off FAILED; ";
    return false;
  }
  log += "motor outputs off; ";
  if (!this->write32_(DHCSR, 0xA05F0003)) {  // DBGKEY | C_HALT | C_DEBUGEN
    log += "halt write failed; ";
    return false;
  }
  bool halted = false;
  for (int i = 0; i < 100 && !halted; i++) {
    halted = this->is_halted_();
    if (!halted)
      delay(1);
  }
  if (!halted) {
    log += "core did not halt; ";
    this->last_error_ = "core did not halt";
    return false;
  }
  log += "halted; ";
  this->clean_dcache_(log);
  return true;
}

// Debug reads go around the core's D-cache: write dirty lines back to RAM
// (clean by set/way, the way the core's own SCB_CleanDCache does it).
bool KilnSwd::clean_dcache_(std::string &log) {
  uint32_t ccr = 0, ccsidr = 0;
  if (!this->read32_(CCR, &ccr)) {
    log += "CCR read failed; ";
    return false;
  }
  if (!(ccr & (1u << 16))) {
    log += "D-cache off; ";
    return true;
  }
  if (!this->write32_(CSSELR, 0) || !this->read32_(CCSIDR, &ccsidr)) {
    log += "CCSIDR read failed; ";
    return false;
  }
  uint32_t line_shift = (ccsidr & 7) + 4;
  uint32_t ways = ((ccsidr >> 3) & 0x3FF) + 1;
  uint32_t sets = ((ccsidr >> 13) & 0x7FFF) + 1;
  uint32_t way_shift = ways > 1 ? __builtin_clz(ways - 1) : 0;  // 4 ways: 30
  if (!this->set_csw_(CSW_32) || !this->ap_write_(AP_TAR, DCCSW))
    return false;
  uint32_t n = 0;
  for (uint32_t s = 0; s < sets; s++) {
    for (uint32_t w = 0; w < ways; w++) {
      uint32_t before = this->resyncs_;
      if (!this->ap_write_(AP_DRW, (w << way_shift) | (s << line_shift)))
        return false;
      if (this->resyncs_ != before && !this->ap_write_(AP_TAR, DCCSW))
        return false;
      if ((++n & 255) == 0)
        vTaskDelay(1);
    }
  }
  char buf[64];
  snprintf(buf, sizeof(buf), "D-cache cleaned (%u sets x %u ways); ", (unsigned) sets, (unsigned) ways);
  log += buf;
  return true;
}

bool KilnSwd::read_core_reg_(uint32_t sel, uint32_t *v) {
  if (!this->write32_(DCRSR, sel))
    return false;
  for (int i = 0; i < 50; i++) {
    uint32_t dhcsr = 0;
    if (!this->read32_(DHCSR, &dhcsr))
      return false;
    if (dhcsr & (1u << 16))  // S_REGRDY
      return this->read32_(DCRDR, v);
  }
  this->last_error_ = "core register not ready";
  return false;
}

// Core registers and the words in SNAP_WORDS, as JSON. Core halted.
bool KilnSwd::snapshot_(std::string &json) {
  char buf[64];
  uint32_t dhcsr = 0;
  if (!this->read32_(DHCSR, &dhcsr))
    return false;
  snprintf(buf, sizeof(buf), "{\"dhcsr\":\"0x%08" PRIx32 "\",\"regs\":{", dhcsr);
  json = buf;
  bool first = true;
  for (const auto &r : CORE_REGS) {
    uint32_t v = 0;
    if (!this->read_core_reg_(r.sel, &v))
      return false;
    snprintf(buf, sizeof(buf), "%s\"%s\":\"0x%08" PRIx32 "\"", first ? "" : ",", r.name, v);
    json += buf;
    first = false;
  }
  json += "},\"words\":{";
  first = true;
  for (const auto &w : SNAP_WORDS) {
    uint32_t v = 0;
    if (!this->read32_(w.addr, &v))
      return false;
    snprintf(buf, sizeof(buf), "%s\"%s\":\"0x%08" PRIx32 "\"", first ? "" : ",", w.name, v);
    json += buf;
    first = false;
  }
  json += "}}";
  return true;
}

// Let the board start over: watchdog hold off, halt released, system reset.
// The firmware's start-up puts the motor outputs in their off state again.
bool KilnSwd::reset_target_() {
  uint32_t dbg = 0;
  if (!this->connect_() || !this->read32_(DBG_CTL4, &dbg))
    return false;
  this->write32_(DBG_CTL4, dbg & ~DBG_CTL4_FWDGT_HOLD);
  this->write32_(DEMCR, 0);
  this->write32_(DHCSR, 0xA05F0000);  // clear C_HALT and C_DEBUGEN
  this->write32_(AIRCR, 0x05FA0004);  // SYSRESETREQ (the ack may be lost)
  return true;
}

std::string KilnSwd::info_json_() {
  uint32_t idcode = 0, cpuid = 0, dbgid = 0, dhcsr = 0;
  char buf[256];
  if (!this->connect_(&idcode) || !this->read32_(CPUID, &cpuid) || !this->read32_(DHCSR, &dhcsr)) {
    snprintf(buf, sizeof(buf), "{\"ok\":false,\"error\":\"%s\",\"ack\":%u}", this->last_error_,
             (unsigned) this->last_ack_);
    return buf;
  }
  this->read32_(DBG_ID, &dbgid);
  // AP identification registers (APSEL 0-3, bank 0xF, register 0xC)
  std::string aps;
  for (uint32_t ap = 0; ap < 4; ap++) {
    uint32_t idr = 0;
    bool ok = this->dp_write_(DP_SELECT, (ap << 24) | 0xF0) && this->xfer_(true, true, 0xC, nullptr) &&
              this->dp_read_(DP_RDBUFF, &idr);
    snprintf(buf, sizeof(buf), "%s\"%s\"", ap ? "," : "", ok ? "" : "?");
    if (ok)
      snprintf(buf, sizeof(buf), "%s\"0x%08" PRIx32 "\"", ap ? "," : "", idr);
    aps += buf;
  }
  this->dp_write_(DP_SELECT, 0);
  this->csw_ = 0;
  snprintf(buf, sizeof(buf),
           "{\"ok\":true,\"idcode\":\"0x%08" PRIx32 "\",\"cpuid\":\"0x%08" PRIx32 "\",\"dbg_id\":\"0x%08" PRIx32
           "\",\"dhcsr\":\"0x%08" PRIx32 "\",\"halted\":%s,\"ap_idr\":[",
           idcode, cpuid, dbgid, dhcsr, (dhcsr & (1u << 17)) ? "true" : "false");
  return std::string(buf) + aps + "]}";
}

// ---- trigger watcher --------------------------------------------------------
void KilnSwd::worker_entry_(void *arg) {
  auto *self = static_cast<KilnSwd *>(arg);
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    self->run_watch_();
  }
}

// Poll one word as fast as SWD allows, without halting or writing anything.
// "eq": trigger once (word & mask) == value has held for w_ms_ and at least
// 16 polls in a row. "stuck": trigger once the word has not changed for as
// long. Then halt safely and keep a snapshot. Holds the SWD link throughout.
void KilnSwd::run_watch_() {
  if (!this->take_(5000)) {
    std::lock_guard<std::mutex> lock(this->mu_);
    this->state_ = "watch: SWD busy";
    this->w_armed_ = false;
    return;
  }
  auto set_state = [this](const std::string &s) {
    std::lock_guard<std::mutex> lock(this->mu_);
    this->state_ = s;
  };
  if (!this->connect_()) {
    set_state(std::string("watch: no SWD: ") + this->last_error_);
    this->idle_pins_();
    this->w_armed_ = false;
    this->give_();
    return;
  }
  set_state("armed");
  this->w_polls_ = 0;
  uint32_t last = 0, run = 0, resyncs = ~0u;
  int64_t since = 0, yield_at = esp_timer_get_time() + 2000;
  bool have_last = false, fired = false;
  while (!this->w_stop_) {
    if (resyncs != this->resyncs_) {
      // (Re)load the address; the first read after it is the posted one.
      this->csw_ = 0;
      if (!this->set_csw_(CSW_32) || !this->ap_write_(AP_TAR, this->w_addr_) ||
          !this->xfer_(true, true, AP_DRW, nullptr)) {
        set_state(std::string("watch: SWD lost: ") + this->last_error_);
        break;
      }
      resyncs = this->resyncs_;
      have_last = false;
      run = 0;
    }
    uint32_t v = 0;
    if (!this->xfer_(true, true, AP_DRW, &v)) {
      set_state(std::string("watch: SWD lost: ") + this->last_error_);
      break;
    }
    if (resyncs != this->resyncs_)
      continue;  // that value came across a resync: not trusted
    this->w_polls_++;
    int64_t now = esp_timer_get_time();
    bool hit = this->w_stuck_ ? (have_last && ((v ^ last) & this->w_mask_) == 0) : ((v & this->w_mask_) == this->w_value_);
    last = v;
    have_last = true;
    if (!hit) {
      run = 0;
    } else if (run++ == 0) {
      since = now;
    } else if (run >= 16 && now - since >= (int64_t) this->w_ms_ * 1000) {
      fired = true;
      break;
    }
    if (now >= yield_at) {
      vTaskDelay(1);  // Wi-Fi and the web server; a gap only delays a trigger
      yield_at = esp_timer_get_time() + 2000;
      // A gap must not count as time the condition held without polls
      if (run > 0 && esp_timer_get_time() - now > 5000)
        run = 0;
    }
  }
  if (fired) {
    std::string log = "triggered; ";
    ESP_LOGW(TAG, "trigger fired at word %08x = %08x", (unsigned) this->w_addr_, (unsigned) last);
    std::string snap;
    if (this->safe_halt_(log) && this->snapshot_(snap)) {
      std::lock_guard<std::mutex> lock(this->mu_);
      this->snapshot_json_ = snap;
    } else {
      log += std::string("error: ") + this->last_error_;
    }
    set_state(log);
    ESP_LOGW(TAG, "%s", log.c_str());
  } else if (this->w_stop_) {
    set_state("disarmed");
  }
  this->idle_pins_();
  this->w_armed_ = false;
  this->give_();
}

// ---- HTTP -------------------------------------------------------------------
// GET  /c5/info                 link, IDs, halted?
// GET  /c5/status               watcher state, polls, last snapshot
// GET  /c5/read?addr=&n=        n words (max 256); while running, one pass
// GET  /c5/pcsample?n=          DWT_PCSR samples while running (max 256)
// POST /c5/halt                 safe halt + snapshot
// POST /c5/arm?addr=&mask=&value=&ms=&mode=stuck|eq   (default: SysTick VAL
//                               unchanged for 40 ms: Klipper's timers stopped)
// POST /c5/disarm
// POST /c5/write?addr=&value=
// POST /c5/reset                release and reset the board
bool KilnSwd::canHandle(AsyncWebServerRequest *request) const {
  char url_buf[AsyncWebServerRequest::URL_BUF_SIZE];
  auto url = request->url_to(url_buf);
  return url.size() > 4 && memcmp(url.c_str(), "/c5/", 4) == 0;
}

static uint32_t num_arg(AsyncWebServerRequest *request, const char *name, uint32_t def) {
  if (!request->hasParam(name))
    return def;
  return strtoul(request->arg(name).c_str(), nullptr, 0);
}

void KilnSwd::handleRequest(AsyncWebServerRequest *request) {
  char url_buf[AsyncWebServerRequest::URL_BUF_SIZE];
  auto ref = request->url_to(url_buf);
  std::string url(ref.c_str(), ref.size());
  bool post = request->method() == HTTP_POST;
  auto reply = [request](int code, const std::string &body) {
    request->send(code, "application/json", body.c_str());
  };

  if (url == "/c5/status") {
    char buf[96];
    std::lock_guard<std::mutex> lock(this->mu_);
    snprintf(buf, sizeof(buf), "{\"armed\":%s,\"polls\":%" PRIu32 ",\"state\":\"", this->w_armed_ ? "true" : "false",
             this->w_polls_.load());
    reply(200, std::string(buf) + this->state_ + "\",\"snapshot\":" +
                   (this->snapshot_json_.empty() ? "null" : this->snapshot_json_) + "}");
    return;
  }
  if (url == "/c5/disarm" && post) {
    this->w_stop_ = true;
    reply(200, "{\"ok\":true}");
    return;
  }
  if (url == "/c5/arm" && post) {
    if (this->w_armed_) {
      reply(409, "{\"error\":\"already armed\"}");
      return;
    }
    this->w_addr_ = num_arg(request, "addr", SYST_VAL);
    this->w_mask_ = num_arg(request, "mask", 0x00FFFFFF);
    this->w_value_ = num_arg(request, "value", 0);
    this->w_ms_ = num_arg(request, "ms", 40);
    this->w_stuck_ = !request->hasParam("mode") || request->arg("mode") != "eq";
    this->w_stop_ = false;
    this->w_armed_ = true;
    {
      std::lock_guard<std::mutex> lock(this->mu_);
      this->state_ = "arming";
    }
    xTaskNotifyGive(this->worker_);
    reply(200, "{\"ok\":true}");
    return;
  }
  if (this->w_armed_ || !this->take_()) {
    reply(409, "{\"error\":\"SWD busy (armed?)\"}");
    return;
  }
  if (url == "/c5/info") {
    reply(200, this->info_json_());
  } else if (url == "/c5/read") {
    uint32_t addr = num_arg(request, "addr", 0) & ~3u;
    uint32_t n = std::min<uint32_t>(num_arg(request, "n", 1), 256);
    static uint32_t words[256];
    bool ok = this->connect_();
    bool halted = ok && this->is_halted_();
    if (ok && halted) {
      ok = this->read_block_(addr, words, n);
    } else if (ok) {
      for (uint32_t i = 0; ok && i < n;) {
        uint32_t chunk = std::min<uint32_t>({n - i, 32u, (0x400 - ((addr + i * 4) & 0x3FF)) >> 2});
        ok = this->read_chunk_(addr + i * 4, words + i, chunk);
        i += chunk;
      }
    }
    if (!ok) {
      reply(500, std::string("{\"error\":\"") + this->last_error_ + "\"}");
    } else {
      char buf[24];
      std::string out = "{\"addr\":\"";
      snprintf(buf, sizeof(buf), "0x%08" PRIx32 "\"", addr);
      out += std::string(buf) + ",\"halted\":" + (halted ? "true" : "false") + ",\"words\":[";
      for (uint32_t i = 0; i < n; i++) {
        snprintf(buf, sizeof(buf), "%s\"0x%08" PRIx32 "\"", i ? "," : "", words[i]);
        out += buf;
      }
      reply(200, out + "]}");
    }
  } else if (url == "/c5/pcsample") {
    uint32_t n = std::min<uint32_t>(num_arg(request, "n", 64), 256);
    std::string out = "{\"pc\":[";
    bool ok = this->connect_();
    char buf[16];
    for (uint32_t i = 0; ok && i < n; i++) {
      uint32_t v = 0;
      ok = this->read32_(DWT_PCSR, &v);
      snprintf(buf, sizeof(buf), "%s\"0x%08" PRIx32 "\"", i ? "," : "", v);
      out += buf;
    }
    reply(ok ? 200 : 500, ok ? out + "]}" : std::string("{\"error\":\"") + this->last_error_ + "\"}");
  } else if (url == "/c5/halt" && post) {
    std::string log, snap;
    bool ok = this->connect_() && this->safe_halt_(log) && this->snapshot_(snap);
    if (ok) {
      std::lock_guard<std::mutex> lock(this->mu_);
      this->snapshot_json_ = snap;
      this->state_ = log;
    }
    reply(ok ? 200 : 500, ok ? snap : "{\"error\":\"" + log + this->last_error_ + "\"}");
  } else if (url == "/c5/write" && post) {
    if (!request->hasParam("addr") || !request->hasParam("value")) {
      reply(400, "{\"error\":\"addr and value required\"}");
    } else {
      bool ok = this->connect_() && this->write32_(num_arg(request, "addr", 0), num_arg(request, "value", 0));
      reply(ok ? 200 : 500, ok ? "{\"ok\":true}" : std::string("{\"error\":\"") + this->last_error_ + "\"}");
    }
  } else if (url == "/c5/reset" && post) {
    bool ok = this->reset_target_();
    {
      std::lock_guard<std::mutex> lock(this->mu_);
      this->state_ = ok ? "reset" : "reset failed";
    }
    reply(ok ? 200 : 500, ok ? "{\"ok\":true}" : std::string("{\"error\":\"") + this->last_error_ + "\"}");
  } else {
    reply(404, "{\"error\":\"unknown endpoint or method\"}");
  }
  this->idle_pins_();
  this->give_();
}

}  // namespace esphome::kiln_swd
