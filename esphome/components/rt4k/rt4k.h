#pragma once

// RetroTINK 4K control over its serial line, sharing the line with an ESPHome
// serial proxy.
//
// The component never reads the UART itself. It is the serial proxy's tap: the
// proxy reads the line and hands every byte to on_device_rx(), and the component
// writes through write_from_tap(). While a Home Assistant client holds the proxy
// (a file transfer, a firmware install), the component sends nothing: presses
// and actions wait in a short queue, polling stops, and the entities keep their
// last state. When the client lets go, the component checks the line speed and
// that the RT4K answers, then sends what waited.

#include <deque>
#include <functional>
#include <string>
#include <vector>

#include "esphome/core/automation.h"
#include "esphome/core/component.h"
#include "esphome/core/defines.h"
#include "esphome/components/serial_proxy/serial_proxy.h"
#include "esphome/components/uart/uart.h"

#ifdef USE_SWITCH
#include "esphome/components/switch/switch.h"
#endif
#ifdef USE_SELECT
#include "esphome/components/select/select.h"
#endif
#ifdef USE_BUTTON
#include "esphome/components/button/button.h"
#endif
#ifdef USE_TEXT_SENSOR
#include "esphome/components/text_sensor/text_sensor.h"
#endif
#ifdef USE_BINARY_SENSOR
#include "esphome/components/binary_sensor/binary_sensor.h"
#endif

#include "rt4k_protocol.h"

namespace esphome {
namespace rt4k {

/// What the RT4K is doing, as far as the component can tell
enum class Power : uint8_t { UNKNOWN, ON, STANDBY };

/// The end of a job: what a Home Assistant action or YAML action learns
struct Result {
  bool success{true};
  std::string error;
  /// load_profile: the RT4K's reply; command: unused
  std::string reply;
  /// command: every line the RT4K sent back
  std::vector<std::string> lines;
  /// command: whether anything came back
  bool answered{false};
};
using DoneFn = std::function<void(const Result &)>;

class RT4KComponent;

#ifdef USE_SWITCH
class RT4KPowerSwitch : public switch_::Switch, public Parented<RT4KComponent> {
 protected:
  void write_state(bool state) override;
};
#endif

#ifdef USE_SELECT
/// Input or output resolution. Options come from codegen, with the RT4K's number for each.
class RT4KNumberSelect : public select::Select, public Parented<RT4KComponent> {
 public:
  void set_is_output(bool is_output) { this->is_output_ = is_output; }
  void set_numbers(std::vector<int> numbers) { this->numbers_ = std::move(numbers); }
  /// Show the option for an RT4K number. False when this select has none for it.
  bool publish_number(int number);

 protected:
  void control(size_t index) override;
  bool is_output_{false};
  std::vector<int> numbers_;
};
#endif

#ifdef USE_BUTTON
class RT4KKeyButton : public button::Button, public Parented<RT4KComponent> {
 public:
  void set_key(const char *key) { this->key_ = key; }

 protected:
  void press_action() override;
  const char *key_{nullptr};
};
#endif

class RT4KComponent : public Component, public serial_proxy::SerialProxyTap {
 public:
  // -- configuration (codegen)
  void set_uart(uart::UARTComponent *uart) { this->uart_ = uart; }
  void set_proxy(serial_proxy::SerialProxy *proxy) { this->proxy_ = proxy; }
  void set_line_baud(uint32_t baud) { this->line_baud_ = baud; }
  void set_poll_interval(uint32_t ms) { this->poll_interval_ = ms; }
  void set_svs_keepalive(uint32_t ms) { this->svs_keepalive_ = ms; }
  void set_scan_speeds(bool scan) { this->scan_speeds_ = scan; }
  void set_register_actions(bool on) { this->ha_actions_ = on; }
#ifdef USE_HOST
  /// Host builds only: the pseudo-terminal behind the UART, so speed changes reach it
  void set_host_port(const char *port) { this->host_port_ = port; }
#endif
#ifdef USE_SWITCH
  void set_power_switch(RT4KPowerSwitch *s) { this->power_switch_ = s; }
#endif
#ifdef USE_SELECT
  void set_input_select(RT4KNumberSelect *s) { this->input_select_ = s; }
  void set_output_select(RT4KNumberSelect *s) { this->output_select_ = s; }
#endif
#ifdef USE_TEXT_SENSOR
  void set_profile_sensor(text_sensor::TextSensor *s) { this->profile_sensor_ = s; }
  void set_firmware_sensor(text_sensor::TextSensor *s) { this->firmware_sensor_ = s; }
  void set_model_sensor(text_sensor::TextSensor *s) { this->model_sensor_ = s; }
  void set_version_sensor(text_sensor::TextSensor *s) { this->version_sensor_ = s; }
#endif
#ifdef USE_BINARY_SENSOR
  void set_transfer_sensor(binary_sensor::BinarySensor *s) { this->transfer_sensor_ = s; }
#endif

  // -- triggers
  void add_on_power_callback(std::function<void(bool)> &&cb) { this->power_callbacks_.add(std::move(cb)); }
  void add_on_profile_callback(std::function<void(std::string)> &&cb) {
    this->profile_callbacks_.add(std::move(cb));
  }
  void add_on_input_callback(std::function<void(int, std::string)> &&cb) {
    this->input_callbacks_.add(std::move(cb));
  }

  // -- Component
  void setup() override;
  void loop() override;
  void dump_config() override;
  // Before the serial proxy (AFTER_CONNECTION), so the proxy sees the tap when it sets up
  float get_setup_priority() const override { return setup_priority::DATA; }

  // -- SerialProxyTap
  void on_device_rx(const uint8_t *data, size_t len) override;
  void on_client_tx(const uint8_t *data, size_t len) override {}
  bool tap_needs_port() const override { return true; }
  void on_protocol_enabled() override;
  void on_protocol_disabled() override;
  void on_device_disconnected() override;

  // -- requests from entities, YAML actions and Home Assistant actions
  /// A remote button by any name resolve_key() takes; power_on and power_off included
  void press(const std::string &key, DoneFn done = nullptr);
  void set_power(bool on, DoneFn done = nullptr);
  void select_input(int number, DoneFn done = nullptr);
  void select_output(int number, DoneFn done = nullptr);
  void load_profile(const std::string &path, DoneFn done = nullptr);
  /// `SVS NEW INPUT=n` (is_new) or `SVS CURRENT INPUT=n`. The input is remembered
  /// for the keepalive.
  void svs(int input, bool is_new, DoneFn done = nullptr);
  /// Any text command the RT4K takes, answered with the lines it sends back
  void command(const std::string &text, uint32_t timeout_ms, DoneFn done = nullptr);

  Power get_power() const { return this->power_; }
  bool is_held() const { return this->held_; }

 protected:
  // No INPUT or OUTPUT here: Arduino defines both as macros, and ESP32 builds
  // with the Arduino framework would fail on them.
  enum class Kind : uint8_t { PRESS, POWER_ON, POWER_OFF, SET_INPUT, SET_OUTPUT, LOAD_PROFILE, SVS, COMMAND };
  struct Job {
    Kind kind;
    std::string text;
    int number{0};
    bool flag{false};
    uint32_t timeout_ms{0};
    uint32_t queued_at{0};
    bool internal{false};
    DoneFn done;
  };
  enum class Outcome : uint8_t { ANSWERED, SILENT, INTERRUPTED };
  using UntilFn = std::function<bool(const std::string &)>;
  using ExchangeFn = std::function<void(Outcome, std::vector<std::string> &)>;

  // queue
  void enqueue_(Job job);
  void start_job_(Job job);
  void run_job_(Job &job);
  void finish_job_(Job &job, const Result &result);
  void fail_(DoneFn &done, const std::string &error);

  // one command and its reply
  void exchange_(const std::string &text, UntilFn until, uint32_t first_ms, uint32_t idle_ms, uint32_t total_ms,
                 ExchangeFn done);
  void write_line_(const std::string &text);
  void check_exchange_(uint32_t now);
  void end_exchange_(Outcome outcome);
  void handle_line_(const std::string &line);
  void note_line_(const std::string &line);

  // polling and finding the RT4K
  void poll_();
  void poll_status_(int step, int silent, int asked);
  void probe_(bool scan, bool yield = false);
  void probe_rate_(size_t index);
  void probe_failed_();
  void set_baud_(uint32_t baud);
  void refresh_soon_(uint32_t delay_ms = 1500);
  void wake_after_(const std::string &line);

  // state
  void set_power_(Power power);
  void publish_profile_(const ProfileState &state);
  void publish_input_(const InputState &state);
  void publish_output_(const OutputState &state);
  void publish_version_(const VersionInfo &info);
  void on_hold_changed_(bool held);
  void host_follow_baud_();

#ifdef USE_API
  void register_actions_();
#endif

  uart::UARTComponent *uart_{nullptr};
  serial_proxy::SerialProxy *proxy_{nullptr};
  uint32_t line_baud_{9600};
  uint32_t poll_interval_{2000};
  uint32_t svs_keepalive_{0};
  bool scan_speeds_{true};
  bool ha_actions_{true};

#ifdef USE_SWITCH
  RT4KPowerSwitch *power_switch_{nullptr};
#endif
#ifdef USE_SELECT
  RT4KNumberSelect *input_select_{nullptr};
  RT4KNumberSelect *output_select_{nullptr};
#endif
#ifdef USE_TEXT_SENSOR
  text_sensor::TextSensor *profile_sensor_{nullptr};
  text_sensor::TextSensor *firmware_sensor_{nullptr};
  text_sensor::TextSensor *model_sensor_{nullptr};
  text_sensor::TextSensor *version_sensor_{nullptr};
#endif
#ifdef USE_BINARY_SENSOR
  binary_sensor::BinarySensor *transfer_sensor_{nullptr};
#endif

  CallbackManager<void(bool)> power_callbacks_;
  CallbackManager<void(std::string)> profile_callbacks_;
  CallbackManager<void(int, std::string)> input_callbacks_;

  // the line
  std::string rx_line_;
  bool rx_overflow_{false};
  bool held_{false};
  uint32_t held_since_{0};

  // the exchange in progress
  bool ex_active_{false};
  UntilFn ex_until_;
  ExchangeFn ex_done_;
  uint32_t ex_first_ms_{0};
  uint32_t ex_idle_ms_{0};
  uint32_t ex_total_ms_{0};
  uint32_t ex_started_{0};
  uint32_t ex_last_line_{0};
  std::vector<std::string> ex_lines_;

  // jobs
  std::deque<Job> queue_;
  bool busy_{false};
  bool job_written_{false};
  bool need_probe_{true};
  bool probe_scan_{true};
  uint32_t next_poll_{0};
  uint32_t next_keepalive_{0};
  uint32_t silent_polls_{0};
  uint32_t boot_grace_until_{0};
  std::vector<uint32_t> probe_rates_;
  bool probe_yield_{false};
  uint32_t release_baud_{0};

  // what the RT4K reported
  Power power_{Power::UNKNOWN};
  bool has_profile_{false};
  ProfileState profile_;
  int input_number_{-1};
  int output_mode_{-1};
  VersionInfo version_;
  bool no_profile_cmd_{false};
  bool no_input_cmd_{false};
  bool no_output_cmd_{false};
  int svs_input_{-1};

#ifdef USE_HOST
  const char *host_port_{nullptr};
  uint32_t host_baud_applied_{0};
#endif
};

// -- YAML actions

template<typename... Ts> class PressAction : public Action<Ts...>, public Parented<RT4KComponent> {
 public:
  TEMPLATABLE_VALUE(std::string, key)
  void play(const Ts &...x) override { this->parent_->press(this->key_.value(x...)); }
};

template<typename... Ts> class LoadProfileAction : public Action<Ts...>, public Parented<RT4KComponent> {
 public:
  TEMPLATABLE_VALUE(std::string, path)
  void play(const Ts &...x) override { this->parent_->load_profile(this->path_.value(x...)); }
};

template<typename... Ts> class SVSAction : public Action<Ts...>, public Parented<RT4KComponent> {
 public:
  TEMPLATABLE_VALUE(int, input)
  TEMPLATABLE_VALUE(bool, is_new)
  void play(const Ts &...x) override { this->parent_->svs(this->input_.value(x...), this->is_new_.value(x...)); }
};

template<typename... Ts> class CommandAction : public Action<Ts...>, public Parented<RT4KComponent> {
 public:
  TEMPLATABLE_VALUE(std::string, text)
  TEMPLATABLE_VALUE(uint32_t, timeout)
  void play(const Ts &...x) override { this->parent_->command(this->text_.value(x...), this->timeout_.value(x...)); }
};

// -- triggers

class PowerTrigger : public Trigger<bool> {
 public:
  explicit PowerTrigger(RT4KComponent *parent) {
    parent->add_on_power_callback([this](bool on) { this->trigger(on); });
  }
};

class ProfileLoadedTrigger : public Trigger<std::string> {
 public:
  explicit ProfileLoadedTrigger(RT4KComponent *parent) {
    parent->add_on_profile_callback([this](std::string path) { this->trigger(path); });
  }
};

class InputTrigger : public Trigger<int, std::string> {
 public:
  explicit InputTrigger(RT4KComponent *parent) {
    parent->add_on_input_callback([this](int number, std::string name) { this->trigger(number, name); });
  }
};

}  // namespace rt4k
}  // namespace esphome
