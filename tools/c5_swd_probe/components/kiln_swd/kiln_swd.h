// SWD debug probe for the Creator 5 main board's GD32H7 (ESPHome)
//
// Copyright (C) 2026  Hunter Laux
//
// This file may be distributed under the terms of the GNU GPLv3 license.
#pragma once

#include <atomic>
#include <mutex>
#include <string>

#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/core/component.h"
#include "esphome/core/hal.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace esphome::kiln_swd {

class KilnSwd : public Component, public AsyncWebHandler {
 public:
  void set_swclk_pin(InternalGPIOPin *p) { this->clk_ = p; }
  void set_swdio_pin(InternalGPIOPin *p) { this->dio_ = p; }
  void set_clock_delay_us(uint32_t d) { this->delay_us_ = d; }

  void setup() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::AFTER_WIFI; }

  bool canHandle(AsyncWebServerRequest *request) const override;
  void handleRequest(AsyncWebServerRequest *request) override;
  // NOLINTNEXTLINE(readability-identifier-naming)
  bool isRequestHandlerTrivial() const override { return false; }

 protected:
  // SWD bit level
  void drive_();
  void release_();
  void idle_pins_();
  void write_bits_(uint32_t v, int n);
  uint32_t read_bits_(int n);
  // SWD transaction level; return false on error (last_error_ set)
  bool xfer_(bool ap, bool rnw, uint8_t a, uint32_t *data);
  bool xfer_once_(bool ap, bool rnw, uint8_t a, uint32_t *data);
  bool line_reset_and_id_(uint32_t *idcode = nullptr);
  bool resync_();
  bool dp_read_(uint8_t a, uint32_t *v) { return this->xfer_(false, true, a, v); }
  bool dp_write_(uint8_t a, uint32_t v) { return this->xfer_(false, false, a, &v); }
  bool ap_write_(uint8_t a, uint32_t v) { return this->xfer_(true, false, a, &v); }
  bool connect_(uint32_t *idcode = nullptr);
  bool set_csw_(uint32_t csw);
  bool read32_(uint32_t addr, uint32_t *v);
  bool write32_(uint32_t addr, uint32_t v);
  bool read_chunk_(uint32_t addr, uint32_t *out, size_t chunk);
  bool read_block_(uint32_t addr, uint32_t *out, size_t nwords);

  // Target
  bool take_(uint32_t wait_ms = 2000);
  void give_() { this->busy_.store(false); }
  bool is_halted_();
  bool motors_off_();
  bool safe_halt_(std::string &log);
  bool clean_dcache_(std::string &log);
  bool read_core_reg_(uint32_t sel, uint32_t *v);
  bool snapshot_(std::string &json);
  bool reset_target_();
  std::string info_json_();

  // Trigger watcher (worker task)
  static void worker_entry_(void *arg);
  void run_watch_();

  InternalGPIOPin *clk_{nullptr};
  InternalGPIOPin *dio_{nullptr};
  uint32_t delay_us_{2};
  bool driving_{true};
  uint32_t csw_{0};
  std::atomic<bool> busy_{false};
  const char *last_error_{""};
  uint32_t last_ack_{0};
  uint32_t resyncs_{0};

  TaskHandle_t worker_{nullptr};
  // Watch configuration, set by POST /c5/arm before the worker starts
  uint32_t w_addr_{0};
  uint32_t w_mask_{0};
  uint32_t w_value_{0};
  uint32_t w_ms_{0};
  bool w_stuck_{false};  // trigger when the word stops changing, not when it equals w_value_
  std::atomic<bool> w_armed_{false};
  std::atomic<bool> w_stop_{false};
  std::atomic<uint32_t> w_polls_{0};
  // Results, guarded by mu_
  std::mutex mu_;
  std::string state_{"idle"};
  std::string snapshot_json_;
};

}  // namespace esphome::kiln_swd
