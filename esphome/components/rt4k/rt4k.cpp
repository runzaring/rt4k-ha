#include "rt4k.h"

#include <memory>

#include "esphome/core/application.h"
#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"
#include "esphome/core/version.h"

#ifdef USE_API
#include "esphome/components/api/api_server.h"
#include "esphome/components/api/user_services.h"
#endif

#ifdef USE_HOST
#include <fcntl.h>
#include <termios.h>
#include <unistd.h>
#endif

namespace esphome {
namespace rt4k {

static const char *const TAG = "rt4k";

// How long a request may wait while a Home Assistant client holds the line
static const uint32_t QUEUE_WAIT_MS = 10000;
static const size_t QUEUE_DEPTH = 8;
// How long the RT4K takes to start answering after `pwr on`
static const uint32_t BOOT_GRACE_MS = 30000;
// Lines longer than this are file transfer data passing through, not replies
static const size_t MAX_RX_LINE = 1024;
// While in standby, every this many silent polls also tries the other line speeds
static const uint32_t SCAN_EVERY = 8;

static bool starts(const std::string &text, const char *prefix) {
  return text.compare(0, strlen(prefix), prefix) == 0;
}

// ---------------------------------------------------------------- entities

#ifdef USE_SWITCH
void RT4KPowerSwitch::write_state(bool state) {
  this->parent_->set_power(state, [this](const Result &result) {
    if (!result.success)
      this->publish_state(this->parent_->get_power() == Power::ON);
  });
}
#endif

#ifdef USE_SELECT
bool RT4KNumberSelect::publish_number(int number) {
  for (size_t i = 0; i < this->numbers_.size(); i++) {
    if (this->numbers_[i] == number) {
      this->publish_state(i);
      return true;
    }
  }
  return false;
}

void RT4KNumberSelect::control(size_t index) {
  if (index >= this->numbers_.size())
    return;
  auto done = [this](const Result &result) {
    if (!result.success && this->has_state())
      this->publish_state(this->active_index().value());
  };
  if (this->is_output_) {
    this->parent_->select_output(this->numbers_[index], done);
  } else {
    this->parent_->select_input(this->numbers_[index], done);
  }
}
#endif

#ifdef USE_BUTTON
void RT4KKeyButton::press_action() { this->parent_->press(this->key_); }
#endif

// ---------------------------------------------------------------- Home Assistant actions

#ifdef USE_API
namespace {

#if ESPHOME_VERSION_CODE >= VERSION_CODE(2026, 12, 0)
using ActionDescriptor = api::UserServiceDescriptor;
#else
// Gives ESPHome 2026.11's descriptor the shape it has from 2026.12 on: the key lives
// in the base class, and one execute_service() is called once the key has matched.
class ActionDescriptor : public api::UserServiceDescriptor {
 public:
  bool execute_service(const api::ExecuteServiceRequest &req) override {
    return req.key == this->key_ && this->execute_service(req, 0, false);
  }
#ifdef USE_API_USER_DEFINED_ACTION_RESPONSES
  bool execute_service(const api::ExecuteServiceRequest &req, uint32_t action_call_id) override {
    return req.key == this->key_ && this->execute_service(req, action_call_id, req.return_response);
  }
#endif
  virtual bool execute_service(const api::ExecuteServiceRequest &req, uint32_t action_call_id,
                               bool return_response) = 0;

 protected:
  explicit ActionDescriptor(uint32_t key) : key_(key) {}

  uint32_t key_;
};
#endif

// A Home Assistant action whose handler finishes later, once the RT4K has answered.
// UserServiceDynamic cannot send responses, and the YAML actions' table is built by
// the api component, so the component describes its own.
class RT4KApiAction : public ActionDescriptor {
 public:
  struct Arg {
    const char *name;
    api::enums::ServiceArgType type;
  };
  using Handler = std::function<void(const api::ExecuteServiceRequest &, uint32_t, bool)>;

  RT4KApiAction(const char *name, std::vector<Arg> args, api::enums::SupportsResponseType mode, Handler handler)
      : ActionDescriptor(fnv1_hash(name)),
        name_(name),
        args_(std::move(args)),
        mode_(mode),
        handler_(std::move(handler)) {}

  api::ListEntitiesServicesResponse encode_list_service_response() override {
    api::ListEntitiesServicesResponse msg;
    msg.name = ProgmemStringRef(StringRef(this->name_));
    msg.key = this->key_;
    msg.supports_response = this->mode_;
    msg.args.init(this->args_.size());
    for (const auto &arg : this->args_) {
      auto &out = msg.args.emplace_back();
      out.name = ProgmemStringRef(StringRef(arg.name));
      out.type = arg.type;
    }
    return msg;
  }

  bool execute_service(const api::ExecuteServiceRequest &req, uint32_t action_call_id, bool return_response) override {
    if (req.args.size() != this->args_.size())
      return false;
    this->handler_(req, action_call_id, return_response);
    return true;
  }

 protected:
  const char *name_;
  std::vector<Arg> args_;
  api::enums::SupportsResponseType mode_;
  Handler handler_;
};

std::string json_string(const std::string &text) {
  std::string out = "\"";
  for (unsigned char c : text) {
    switch (c) {
      case '"':
        out += "\\\"";
        break;
      case '\\':
        out += "\\\\";
        break;
      case '\n':
        out += "\\n";
        break;
      case '\r':
        out += "\\r";
        break;
      case '\t':
        out += "\\t";
        break;
      default:
        if (c < 0x20) {
          char buf[8];
          snprintf(buf, sizeof(buf), "\\u%04x", c);
          out += buf;
        } else {
          out += static_cast<char>(c);
        }
    }
  }
  out += '"';
  return out;
}

// Tell Home Assistant how an action went. data, when given, is the JSON response.
void respond(uint32_t call_id, bool return_response, const Result &result, const std::string &data) {
#ifdef USE_API_USER_DEFINED_ACTION_RESPONSES
  if (call_id == 0)
    return;
  StringRef error(result.error.c_str(), result.error.size());
#ifdef USE_API_USER_DEFINED_ACTION_RESPONSES_JSON
  if (return_response && !data.empty()) {
    api::global_api_server->send_action_response(call_id, result.success, error,
                                                  reinterpret_cast<const uint8_t *>(data.data()), data.size());
  } else {
    api::global_api_server->send_action_response(call_id, result.success, error);
  }
#else
  api::global_api_server->send_action_response(call_id, result.success, error);
#endif
  api::global_api_server->unregister_active_action_call(call_id);
#endif
}

}  // namespace

void RT4KComponent::register_actions_() {
  using api::enums::SERVICE_ARG_TYPE_BOOL;
  using api::enums::SERVICE_ARG_TYPE_FLOAT;
  using api::enums::SERVICE_ARG_TYPE_INT;
  using api::enums::SERVICE_ARG_TYPE_STRING;
  auto *server = api::global_api_server;
  if (server == nullptr)
    return;

  server->register_user_service(new RT4KApiAction(  // NOLINT
      "rt4k_press", {{"key", SERVICE_ARG_TYPE_STRING}}, api::enums::SUPPORTS_RESPONSE_STATUS,
      [this](const api::ExecuteServiceRequest &req, uint32_t call_id, bool return_response) {
        this->press(api::get_execute_arg_value<std::string>(req.args[0]),
                    [call_id, return_response](const Result &r) { respond(call_id, return_response, r, ""); });
      }));

  server->register_user_service(new RT4KApiAction(  // NOLINT
      "rt4k_load_profile", {{"path", SERVICE_ARG_TYPE_STRING}}, api::enums::SUPPORTS_RESPONSE_STATUS,
      [this](const api::ExecuteServiceRequest &req, uint32_t call_id, bool return_response) {
        this->load_profile(api::get_execute_arg_value<std::string>(req.args[0]),
                           [call_id, return_response](const Result &r) { respond(call_id, return_response, r, ""); });
      }));

  server->register_user_service(new RT4KApiAction(  // NOLINT
      "rt4k_svs", {{"input", SERVICE_ARG_TYPE_INT}, {"new", SERVICE_ARG_TYPE_BOOL}},
      api::enums::SUPPORTS_RESPONSE_STATUS,
      [this](const api::ExecuteServiceRequest &req, uint32_t call_id, bool return_response) {
        this->svs(api::get_execute_arg_value<int32_t>(req.args[0]), api::get_execute_arg_value<bool>(req.args[1]),
                  [call_id, return_response](const Result &r) { respond(call_id, return_response, r, ""); });
      }));

  server->register_user_service(new RT4KApiAction(  // NOLINT
      "rt4k_command", {{"text", SERVICE_ARG_TYPE_STRING}, {"timeout", SERVICE_ARG_TYPE_FLOAT}},
      api::enums::SUPPORTS_RESPONSE_ONLY,
      [this](const api::ExecuteServiceRequest &req, uint32_t call_id, bool return_response) {
        // seconds to wait for the first line; 0 or less for the default
        float timeout = api::get_execute_arg_value<float>(req.args[1]);
        uint32_t timeout_ms = timeout > 0 ? static_cast<uint32_t>(timeout * 1000.0f) : 0;
        this->command(api::get_execute_arg_value<std::string>(req.args[0]), timeout_ms,
                      [call_id](const Result &r) {
                        std::string data = "{\"answered\":";
                        data += r.answered ? "true" : "false";
                        data += ",\"lines\":[";
                        for (size_t i = 0; i < r.lines.size(); i++) {
                          if (i)
                            data += ',';
                          data += json_string(r.lines[i]);
                        }
                        data += "]}";
                        respond(call_id, true, r, data);
                      });
      }));
}
#endif

// ---------------------------------------------------------------- setup and loop

void RT4KComponent::setup() {
  this->proxy_->set_tap(this);
  this->proxy_->tap_request_port();
#ifdef USE_API
  if (this->ha_actions_)
    this->register_actions_();
#endif
#ifdef USE_TEXT_SENSOR
  if (this->version_sensor_ != nullptr)
    this->version_sensor_->publish_state(RT4K_COMPONENT_VERSION);
#endif
#ifdef USE_BINARY_SENSOR
  if (this->transfer_sensor_ != nullptr)
    this->transfer_sensor_->publish_state(false);
#endif
  this->need_probe_ = true;
  this->probe_scan_ = this->scan_speeds_;
}

void RT4KComponent::dump_config() {
  ESP_LOGCONFIG(TAG,
                "RetroTINK 4K:\n"
                "  Component version: %s\n"
                "  Line speed: %" PRIu32 " baud\n"
                "  Poll interval: %" PRIu32 " ms\n"
                "  SVS keepalive: %" PRIu32 " ms\n"
                "  Speed scan: %s\n"
                "  Home Assistant actions: %s",
                RT4K_COMPONENT_VERSION, this->line_baud_, this->poll_interval_, this->svs_keepalive_,
                YESNO(this->scan_speeds_), YESNO(this->ha_actions_));
#ifdef USE_SWITCH
  LOG_SWITCH("  ", "Power", this->power_switch_);
#endif
#ifdef USE_SELECT
  LOG_SELECT("  ", "Input", this->input_select_);
  LOG_SELECT("  ", "Output", this->output_select_);
#endif
#ifdef USE_TEXT_SENSOR
  LOG_TEXT_SENSOR("  ", "Loaded profile", this->profile_sensor_);
  LOG_TEXT_SENSOR("  ", "Firmware", this->firmware_sensor_);
#endif
}

void RT4KComponent::loop() {
  const uint32_t now = App.get_loop_component_start_time();

  const bool held = this->proxy_->get_api_connection() != nullptr;
  if (held != this->held_)
    this->on_hold_changed_(held);

  if (this->ex_active_)
    this->check_exchange_(now);

  // Requests that waited too long while the line was taken
  for (auto it = this->queue_.begin(); it != this->queue_.end();) {
    if (it->kind != Kind::SVS && (int32_t) (now - it->queued_at) > (int32_t) QUEUE_WAIT_MS) {
      DoneFn done = std::move(it->done);
      it = this->queue_.erase(it);
      this->fail_(done, this->held_ ? "A file transfer is running on the RT4K. Try again when it finishes."
                                    : "The RT4K was busy for too long");
    } else {
      ++it;
    }
  }

#ifdef USE_HOST
  this->host_follow_baud_();
#endif

  if (this->busy_ || this->held_)
    return;

  if (this->need_probe_) {
    this->need_probe_ = false;
    this->busy_ = true;
    this->probe_(this->probe_scan_);
    this->probe_scan_ = false;
    return;
  }
  if (!this->queue_.empty()) {
    Job job = std::move(this->queue_.front());
    this->queue_.pop_front();
    this->start_job_(std::move(job));
    return;
  }
  if (this->svs_keepalive_ > 0 && this->svs_input_ >= 0 && (int32_t) (now - this->next_keepalive_) >= 0) {
    this->next_keepalive_ = now + this->svs_keepalive_;
    Job job{Kind::SVS};
    job.number = this->svs_input_;
    job.flag = false;
    job.internal = true;
    this->start_job_(std::move(job));
    return;
  }
  if ((int32_t) (now - this->next_poll_) >= 0) {
    this->busy_ = true;
    this->poll_();
  }
}

void RT4KComponent::on_hold_changed_(bool held) {
  this->held_ = held;
  if (held) {
    this->held_since_ = millis();
    ESP_LOGI(TAG, "Home Assistant took the RT4K line; commands from here wait");
    if (this->ex_active_)
      this->end_exchange_(Outcome::INTERRUPTED);
  } else {
    this->release_baud_ = this->uart_->get_baud_rate();
    ESP_LOGI(TAG, "Home Assistant let go of the RT4K line at %" PRIu32 " baud", this->release_baud_);
    // Step 1 of the re-sync: the configured speed. Step 2, in the probe: ver, then the other speeds.
    this->set_baud_(this->line_baud_);
    // What waited gets its full time again from here
    for (auto &job : this->queue_)
      job.queued_at = millis();
    this->need_probe_ = true;
    this->probe_scan_ = this->scan_speeds_;
    this->rx_line_.clear();
  }
#ifdef USE_BINARY_SENSOR
  if (this->transfer_sensor_ != nullptr)
    this->transfer_sensor_->publish_state(held);
#endif
}

// ---------------------------------------------------------------- the line

void RT4KComponent::on_device_rx(const uint8_t *data, size_t len) {
  for (size_t i = 0; i < len; i++) {
    const char c = static_cast<char>(data[i]);
    if (c == '\r' || c == '\n') {
      if (!this->rx_overflow_ && !this->rx_line_.empty())
        this->handle_line_(this->rx_line_);
      this->rx_line_.clear();
      this->rx_overflow_ = false;
      continue;
    }
    if (this->rx_overflow_)
      continue;
    if (this->rx_line_.size() >= MAX_RX_LINE) {
      this->rx_line_.clear();
      this->rx_overflow_ = true;
      continue;
    }
    this->rx_line_ += c;
  }
}

void RT4KComponent::on_protocol_enabled() { ESP_LOGD(TAG, "Home Assistant shares the line's traffic"); }

void RT4KComponent::on_protocol_disabled() {
  ESP_LOGD(TAG, "Home Assistant stopped sharing the line's traffic");
  this->need_probe_ = true;
}

void RT4KComponent::on_device_disconnected() {
  ESP_LOGI(TAG, "The RT4K went away (unplugged or powered off)");
  if (this->ex_active_)
    this->end_exchange_(Outcome::INTERRUPTED);
  this->set_power_(Power::STANDBY);
  this->need_probe_ = true;
  this->probe_scan_ = false;
}

void RT4KComponent::handle_line_(const std::string &raw) {
  std::string line;
  if (!clean_line(raw, &line) || line.empty())
    return;
  ESP_LOGV(TAG, "<< %s", line.c_str());
  if (this->ex_active_ && !this->held_) {
    this->ex_lines_.push_back(line);
    this->ex_last_line_ = millis();
    if (this->ex_until_ && this->ex_until_(line))
      this->end_exchange_(Outcome::ANSWERED);
    return;
  }
  this->note_line_(line);
}

// A line nobody asked for: an answer to Home Assistant's own command passing
// through, or the RT4K speaking up.
void RT4KComponent::note_line_(const std::string &line) {
  ProfileState profile;
  InputState input;
  OutputState output;
  if (parse_profile(line, &profile)) {
    this->publish_profile_(profile);
  } else if (starts(line, "input") && parse_input(line, &input)) {
    this->publish_input_(input);
  } else if (parse_output(line, &output)) {
    this->publish_output_(output);
  } else if (line.find("Profile Loaded") != std::string::npos) {
    this->refresh_soon_(300);
  }
}

void RT4KComponent::write_line_(const std::string &text) {
  std::string out = text + "\r";
  ESP_LOGD(TAG, ">> %s", text.c_str());
  if (this->proxy_->write_from_tap(reinterpret_cast<const uint8_t *>(out.data()), out.size()))
    this->job_written_ = true;
}

void RT4KComponent::exchange_(const std::string &text, UntilFn until, uint32_t first_ms, uint32_t idle_ms,
                              uint32_t total_ms, ExchangeFn done) {
  if (this->held_ || !this->proxy_->tap_is_observed()) {
    this->defer([done]() {
      std::vector<std::string> none;
      done(Outcome::INTERRUPTED, none);
    });
    return;
  }
  this->ex_lines_.clear();
  this->ex_until_ = std::move(until);
  this->ex_done_ = std::move(done);
  this->ex_first_ms_ = first_ms;
  this->ex_idle_ms_ = idle_ms;
  this->ex_total_ms_ = total_ms;
  this->ex_started_ = millis();
  this->ex_last_line_ = this->ex_started_;
  this->ex_active_ = true;
  this->write_line_(text);
}

void RT4KComponent::check_exchange_(uint32_t now) {
  const uint32_t elapsed = millis() - this->ex_started_;
  if (this->ex_lines_.empty()) {
    if (elapsed >= this->ex_first_ms_ || elapsed >= this->ex_total_ms_)
      this->end_exchange_(Outcome::SILENT);
    return;
  }
  if (millis() - this->ex_last_line_ >= this->ex_idle_ms_ || elapsed >= this->ex_total_ms_)
    this->end_exchange_(Outcome::ANSWERED);
}

void RT4KComponent::end_exchange_(Outcome outcome) {
  this->ex_active_ = false;
  ExchangeFn done = std::move(this->ex_done_);
  this->ex_done_ = nullptr;
  this->ex_until_ = nullptr;
  std::vector<std::string> lines = std::move(this->ex_lines_);
  this->ex_lines_.clear();
  if (done)
    done(outcome, lines);
}

void RT4KComponent::set_baud_(uint32_t baud) {
  if (this->uart_->get_baud_rate() == baud)
    return;
  ESP_LOGD(TAG, "Line speed %" PRIu32 " -> %" PRIu32 " baud", this->uart_->get_baud_rate(), baud);
  this->uart_->set_baud_rate(baud);
#if defined(USE_ESP32) || defined(USE_ESP8266)
  this->uart_->load_settings(false);
#endif
#ifdef USE_HOST
  this->host_follow_baud_();
#endif
  this->rx_line_.clear();
}

#ifdef USE_HOST
// The host UART does not apply speed changes, from the component or from the
// serial proxy, so a host build would talk past the simulated RT4K after one.
// This puts each change on the pseudo-terminal, as the ESP32's UART would.
void RT4KComponent::host_follow_baud_() {
  const uint32_t baud = this->uart_->get_baud_rate();
  if (this->host_port_ == nullptr || baud == this->host_baud_applied_)
    return;
  speed_t speed;
  switch (baud) {
    case 9600:
      speed = B9600;
      break;
    case 19200:
      speed = B19200;
      break;
    case 38400:
      speed = B38400;
      break;
    case 57600:
      speed = B57600;
      break;
    case 115200:
      speed = B115200;
      break;
    case 230400:
      speed = B230400;
      break;
    case 460800:
      speed = B460800;
      break;
    case 500000:
      speed = B500000;
      break;
    case 921600:
      speed = B921600;
      break;
    case 1000000:
      speed = B1000000;
      break;
    case 1500000:
      speed = B1500000;
      break;
    case 2000000:
      speed = B2000000;
      break;
    default:
      ESP_LOGW(TAG, "Host build: %" PRIu32 " baud cannot be set on the pseudo-terminal", baud);
      this->host_baud_applied_ = baud;
      return;
  }
  int fd = ::open(this->host_port_, O_RDWR | O_NOCTTY | O_NONBLOCK);
  if (fd < 0) {
    ESP_LOGW(TAG, "Host build: cannot open %s to set its speed", this->host_port_);
    this->host_baud_applied_ = baud;
    return;
  }
  struct termios options;
  if (tcgetattr(fd, &options) == 0) {
    cfsetispeed(&options, speed);
    cfsetospeed(&options, speed);
    tcsetattr(fd, TCSANOW, &options);
  }
  ::close(fd);
  this->host_baud_applied_ = baud;
  ESP_LOGD(TAG, "Host build: pseudo-terminal now at %" PRIu32 " baud", baud);
}
#endif

// ---------------------------------------------------------------- requests

void RT4KComponent::fail_(DoneFn &done, const std::string &error) {
  ESP_LOGW(TAG, "%s", error.c_str());
  if (done) {
    Result result;
    result.success = false;
    result.error = error;
    done(result);
  }
}

void RT4KComponent::enqueue_(Job job) {
  job.queued_at = millis();
  if (job.kind == Kind::SVS) {
    // Only the newest SVS selection matters; it replaces one still waiting
    for (auto it = this->queue_.begin(); it != this->queue_.end(); ++it) {
      if (it->kind == Kind::SVS && !it->internal) {
        if (it->done) {
          Result replaced;
          it->done(replaced);
        }
        *it = std::move(job);
        return;
      }
    }
  }
  if (this->queue_.size() >= QUEUE_DEPTH) {
    this->fail_(job.done, "Too many RT4K commands are waiting");
    return;
  }
  if (this->held_)
    ESP_LOGI(TAG, "Waiting for Home Assistant to let go of the line");
  this->queue_.push_back(std::move(job));
}

void RT4KComponent::press(const std::string &name, DoneFn done) {
  std::string key;
  if (!resolve_key(name, &key)) {
    this->fail_(done, "'" + name + "' is not a RetroTINK remote button");
    return;
  }
  if (key == POWER_ON) {
    this->set_power(true, std::move(done));
    return;
  }
  // The remote's power button only turns the RT4K off over serial: asleep, it answers nothing
  if (key == POWER_OFF || key == "pwr") {
    this->set_power(false, std::move(done));
    return;
  }
  Job job{Kind::PRESS};
  job.text = key;
  job.done = std::move(done);
  this->enqueue_(std::move(job));
}

void RT4KComponent::set_power(bool on, DoneFn done) {
  Job job{on ? Kind::POWER_ON : Kind::POWER_OFF};
  job.done = std::move(done);
  this->enqueue_(std::move(job));
}

void RT4KComponent::select_input(int number, DoneFn done) {
  Job job{Kind::SET_INPUT};
  job.number = number;
  job.done = std::move(done);
  this->enqueue_(std::move(job));
}

void RT4KComponent::select_output(int number, DoneFn done) {
  Job job{Kind::SET_OUTPUT};
  job.number = number;
  job.done = std::move(done);
  this->enqueue_(std::move(job));
}

void RT4KComponent::load_profile(const std::string &path, DoneFn done) {
  std::string relative, error;
  if (!profile_relative_path(path, &relative, &error)) {
    this->fail_(done, error);
    return;
  }
  Job job{Kind::LOAD_PROFILE};
  job.text = relative;
  job.done = std::move(done);
  this->enqueue_(std::move(job));
}

void RT4KComponent::svs(int input, bool is_new, DoneFn done) {
  if (input < 0 || input > 9999) {
    this->fail_(done, "SVS input numbers run from 0 to 9999");
    return;
  }
  this->svs_input_ = input;
  this->next_keepalive_ = millis() + this->svs_keepalive_;
  Job job{Kind::SVS};
  job.number = input;
  job.flag = is_new;
  job.done = std::move(done);
  this->enqueue_(std::move(job));
}

void RT4KComponent::command(const std::string &text, uint32_t timeout_ms, DoneFn done) {
  std::string clean = text;
  while (!clean.empty() && (clean.back() == ' ' || clean.back() == '\r' || clean.back() == '\n'))
    clean.pop_back();
  while (!clean.empty() && clean.front() == ' ')
    clean.erase(0, 1);
  if (clean.empty()) {
    this->fail_(done, "No command given");
    return;
  }
  if (clean.size() > MAX_COMMAND_LENGTH) {
    this->fail_(done, "The command is longer than 250 characters");
    return;
  }
  for (unsigned char c : clean) {
    if (c < 0x20 || c == 0x7F) {
      this->fail_(done, "The command has a control character in it");
      return;
    }
  }
  if (is_proxy_only_command(clean)) {
    this->fail_(done, "'" + clean + "' changes the line speed or answers in binary frames; it needs the serial proxy");
    return;
  }
  Job job{Kind::COMMAND};
  job.text = clean;
  job.timeout_ms = timeout_ms == 0 ? 2000 : std::min<uint32_t>(timeout_ms, 25000);
  job.done = std::move(done);
  this->enqueue_(std::move(job));
}

// ---------------------------------------------------------------- jobs

void RT4KComponent::start_job_(Job job) {
  this->busy_ = true;
  this->job_written_ = false;
  this->run_job_(job);
}

void RT4KComponent::finish_job_(Job &job, const Result &result) {
  if (!result.success)
    ESP_LOGW(TAG, "%s", result.error.c_str());
  this->busy_ = false;
  if (job.done) {
    DoneFn done = std::move(job.done);
    done(result);
  }
}

void RT4KComponent::run_job_(Job &job_ref) {
  auto job = std::make_shared<Job>(std::move(job_ref));

  // A job that met a file transfer: sent again later if nothing went out yet
  auto interrupted = [this, job]() {
    if (!this->job_written_ || job->kind == Kind::SVS) {
      job->queued_at = millis();
      this->queue_.push_front(std::move(*job));
      this->busy_ = false;
      return;
    }
    Result r;
    r.success = false;
    r.error = "A file transfer started before the RT4K answered";
    this->finish_job_(*job, r);
  };
  auto standby = [this, job]() {
    if ((int32_t) (millis() - this->boot_grace_until_) >= 0)
      this->set_power_(Power::STANDBY);
    Result r;
    r.success = false;
    r.error = "The RT4K did not answer. It may be in standby.";
    this->finish_job_(*job, r);
  };

  switch (job->kind) {
    case Kind::PRESS: {
      std::string key = job->text;
      this->exchange_(
          "remote " + key,
          [](const std::string &l) { return starts(l, "Serial Remote") || is_bad_command(l, "remote"); }, 2000, 500,
          4000, [this, job, key, interrupted, standby](Outcome o, std::vector<std::string> &lines) {
            if (o == Outcome::INTERRUPTED)
              return interrupted();
            if (o == Outcome::SILENT)
              return standby();
            Result r;
            bool took = false;
            for (auto &l : lines)
              took |= starts(l, "Serial Remote");
            if (!took && is_bad_command(lines.back(), "remote")) {
              r.success = false;
              r.error = "The RT4K did not take the remote button '" + key + "'";
            } else {
              this->set_power_(Power::ON);
              // Buttons that change what the entities show
              if (starts(key, "prof") || starts(key, "res") || key == "input" || key == "output")
                this->refresh_soon_();
            }
            this->finish_job_(*job, r);
          });
      return;
    }

    case Kind::POWER_ON: {
      if (this->power_ != Power::ON)
        this->set_baud_(this->line_baud_);  // the RT4K listens at its start-up speed while asleep
      this->exchange_(
          "\r\rpwr on",
          [](const std::string &l) { return l.find("Power On") != std::string::npos || is_bad_command(l, "pwr"); },
          2000, 500, 3000, [this, job, interrupted](Outcome o, std::vector<std::string> &lines) {
            if (o == Outcome::INTERRUPTED)
              return interrupted();
            Result r;
            bool booting = false, awake = false;
            for (auto &l : lines) {
              booting |= l.find("Power On") != std::string::npos;
              awake |= is_bad_command(l, "pwr");
            }
            if (booting) {
              ESP_LOGI(TAG, "The RT4K is starting");
              this->boot_grace_until_ = millis() + BOOT_GRACE_MS;
              this->set_power_(Power::ON);
              this->refresh_soon_(3000);
            } else if (awake) {
              this->set_power_(Power::ON);
            } else {
              r.success = false;
              r.error = "The RT4K did not answer pwr on. Check the wiring and that it has power.";
              this->need_probe_ = true;
            }
            this->finish_job_(*job, r);
          });
      return;
    }

    case Kind::POWER_OFF: {
      if (this->power_ == Power::STANDBY) {
        this->finish_job_(*job, Result());
        return;
      }
      this->exchange_(
          "remote pwr",
          [](const std::string &l) { return starts(l, "Serial Remote") || is_bad_command(l, "remote"); }, 2000, 500,
          4000, [this, job, interrupted](Outcome o, std::vector<std::string> &lines) {
            if (o == Outcome::INTERRUPTED)
              return interrupted();
            Result r;
            if (o == Outcome::ANSWERED && is_bad_command(lines.back(), "remote")) {
              r.success = false;
              r.error = "The RT4K did not take the power button";
            } else {
              // Silent: it was asleep already
              this->boot_grace_until_ = millis();
              this->set_power_(Power::STANDBY);
            }
            this->finish_job_(*job, r);
          });
      return;
    }

    case Kind::SET_INPUT: {
      int number = job->number;
      this->exchange_(
          "input " + to_string(number),
          [](const std::string &l) {
            InputState s;
            return parse_input(l, &s) || is_bad_command(l, "input") || (starts(l, "input") && is_refusal(l));
          },
          2000, 500, 5000, [this, job, number, interrupted, standby](Outcome o, std::vector<std::string> &lines) {
            if (o == Outcome::INTERRUPTED)
              return interrupted();
            if (o == Outcome::SILENT)
              return standby();
            Result r;
            InputState s;
            if (parse_input(lines.back(), &s)) {
              this->set_power_(Power::ON);
              this->publish_input_(s);
              if (s.number != number) {
                r.success = false;
                r.error = "The RT4K stayed on input " + to_string(s.number);
              }
            } else if (is_bad_command(lines.back(), "input")) {
              this->no_input_cmd_ = true;
              r.success = false;
              r.error = "This RT4K firmware cannot select inputs over serial";
            } else {
              r.success = false;
              r.error = "The RT4K refused input " + to_string(number) + ": " + lines.back();
            }
            this->finish_job_(*job, r);
          });
      return;
    }

    case Kind::SET_OUTPUT: {
      int mode = job->number;
      this->exchange_(
          "output " + to_string(mode),
          [](const std::string &l) {
            OutputState s;
            return parse_output(l, &s) || is_bad_command(l, "output") || (starts(l, "output") && is_refusal(l));
          },
          2000, 500, 5000,
          [this, job, mode, interrupted, standby](Outcome o, std::vector<std::string> &lines) {
            if (o == Outcome::INTERRUPTED)
              return interrupted();
            if (o == Outcome::SILENT)
              return standby();
            OutputState s;
            if (parse_output(lines.back(), &s)) {
              this->set_power_(Power::ON);
              this->publish_output_(s);
              this->finish_job_(*job, Result());
              return;
            }
            // Firmware without `output <n>`: the remote's resolution button, where there is one
            const char *key = output_key(mode);
            if (key == nullptr) {
              Result r;
              r.success = false;
              r.error = "The RT4K refused output mode " + to_string(mode) + ": " + lines.back();
              this->finish_job_(*job, r);
              return;
            }
            ESP_LOGD(TAG, "output %d refused (%s); pressing %s", mode, lines.back().c_str(), key);
            std::string keyname = key;
            this->exchange_(
                "remote " + keyname,
                [](const std::string &l) { return starts(l, "Serial Remote") || is_bad_command(l, "remote"); }, 2000,
                500, 4000, [this, job, mode, interrupted, standby](Outcome o2, std::vector<std::string> &lines2) {
                  if (o2 == Outcome::INTERRUPTED)
                    return interrupted();
                  if (o2 == Outcome::SILENT)
                    return standby();
                  Result r;
                  if (is_bad_command(lines2.back(), "remote")) {
                    r.success = false;
                    r.error = "The RT4K refused output mode " + to_string(mode);
                  } else {
                    this->output_mode_ = mode;
#ifdef USE_SELECT
                    if (this->output_select_ != nullptr)
                      this->output_select_->publish_number(mode);
#endif
                    this->refresh_soon_();
                  }
                  this->finish_job_(*job, r);
                });
          });
      return;
    }

    case Kind::LOAD_PROFILE: {
      std::string relative = job->text;
      this->exchange_(
          "prof load " + relative,
          [](const std::string &l) { return starts(l, "prof load") || is_bad_command(l, "prof"); }, 3000, 1000, 15000,
          [this, job, relative, interrupted, standby](Outcome o, std::vector<std::string> &lines) {
            if (o == Outcome::INTERRUPTED)
              return interrupted();
            if (o == Outcome::SILENT)
              return standby();
            Result r;
            r.reply = lines.back();
            if (starts(r.reply, "prof load ok")) {
              this->set_power_(Power::ON);
              ProfileState state;
              state.loaded = true;
              state.path = clean_path("/profile/" + relative);
              this->publish_profile_(state);
              this->refresh_soon_();
            } else if (is_bad_command(r.reply, "prof")) {
              r.success = false;
              r.error = "This RT4K firmware cannot load profiles over serial";
            } else {
              r.success = false;
              r.error = "The RT4K did not load " + relative + ": " + r.reply;
            }
            this->finish_job_(*job, r);
          });
      return;
    }

    case Kind::SVS: {
      char buf[40];
      snprintf(buf, sizeof(buf), "SVS %s INPUT=%d", job->flag ? "NEW" : "CURRENT", job->number);
      if (!job->internal)
        ESP_LOGI(TAG, "%s", buf);
      // No reply is expected; the short wait keeps the next command from running into it
      this->exchange_(buf, nullptr, 120, 50, 300,
                      [this, job, interrupted](Outcome o, std::vector<std::string> &lines) {
                        if (o == Outcome::INTERRUPTED)
                          return interrupted();
                        this->finish_job_(*job, Result());
                      });
      return;
    }

    case Kind::COMMAND: {
      uint32_t timeout = job->timeout_ms;
      this->exchange_(job->text, nullptr, timeout, 500, std::max<uint32_t>(timeout, 10000),
                      [this, job, interrupted](Outcome o, std::vector<std::string> &lines) {
                        if (o == Outcome::INTERRUPTED)
                          return interrupted();
                        Result r;
                        r.answered = o == Outcome::ANSWERED;
                        r.lines = lines;
                        if (r.answered)
                          this->set_power_(Power::ON);
                        this->finish_job_(*job, r);
                      });
      return;
    }
  }
}

// ---------------------------------------------------------------- polling

void RT4KComponent::refresh_soon_(uint32_t delay_ms) {
  uint32_t when = millis() + delay_ms;
  if ((int32_t) (this->next_poll_ - when) > 0)
    this->next_poll_ = when;
}

void RT4KComponent::poll_() {
  if (this->power_ != Power::ON) {
    this->silent_polls_++;
    this->probe_(this->scan_speeds_ && this->silent_polls_ % SCAN_EVERY == 0, true);
    return;
  }
  this->poll_status_(0, 0, 0);
}

// prof get, input and output in turn. When none of them is answered the RT4K
// went to standby, or the line speed changed under the component.
void RT4KComponent::poll_status_(int step, int silent, int asked) {
  while (step < 3 && ((step == 0 && this->no_profile_cmd_) || (step == 1 && this->no_input_cmd_) ||
                      (step == 2 && this->no_output_cmd_)))
    step++;
  if (step >= 3) {
    if (asked == 0) {
      // Firmware without any of the three: ver says whether it is on
      this->probe_(false);
      return;
    }
    if (silent == asked) {
      if ((int32_t) (millis() - this->boot_grace_until_) < 0) {
        this->busy_ = false;
        this->next_poll_ = millis() + this->poll_interval_;
        return;
      }
      ESP_LOGD(TAG, "The RT4K stopped answering");
      this->probe_(this->scan_speeds_);
      return;
    }
    this->busy_ = false;
    this->next_poll_ = millis() + this->poll_interval_;
    return;
  }
  static const char *const COMMANDS[] = {"prof get", "input", "output"};
  static const char *const PREFIXES[] = {"prof loaded", "input", "output"};
  static const char *const WORDS[] = {"prof", "input", "output"};
  const char *prefix = PREFIXES[step];
  const char *word = WORDS[step];
  this->exchange_(
      COMMANDS[step], [prefix, word](const std::string &l) { return starts(l, prefix) || is_bad_command(l, word); },
      1000, 400, 4000, [this, step, silent, asked, word](Outcome o, std::vector<std::string> &lines) {
        if (o == Outcome::INTERRUPTED) {
          this->busy_ = false;
          return;
        }
        if (o == Outcome::SILENT) {
          this->poll_status_(step + 1, silent + 1, asked + 1);
          return;
        }
        const std::string &line = lines.back();
        if (is_bad_command(line, word)) {
          ESP_LOGI(TAG, "This firmware cannot report its %s over serial",
                   step == 0 ? "profile" : (step == 1 ? "input" : "output"));
          if (step == 0)
            this->no_profile_cmd_ = true;
          if (step == 1)
            this->no_input_cmd_ = true;
          if (step == 2)
            this->no_output_cmd_ = true;
          this->poll_status_(step + 1, silent, asked);
          return;
        }
        this->silent_polls_ = 0;
        for (auto it = lines.rbegin(); it != lines.rend(); ++it) {
          ProfileState p;
          InputState i;
          OutputState out;
          if (step == 0 && parse_profile(*it, &p)) {
            this->publish_profile_(p);
            break;
          }
          if (step == 1 && parse_input(*it, &i)) {
            this->publish_input_(i);
            break;
          }
          if (step == 2 && parse_output(*it, &out)) {
            this->publish_output_(out);
            break;
          }
        }
        this->set_power_(Power::ON);
        this->poll_status_(step + 1, silent, asked + 1);
      });
}

// ver at the line's speed, and with scan, then at every other speed the RT4K takes until one answers
void RT4KComponent::probe_(bool scan, bool yield) {
  this->probe_yield_ = yield;
  this->probe_rates_.clear();
  this->probe_rates_.push_back(this->line_baud_);
  if (scan) {
    // Next the speed Home Assistant left the line at, which is where an RT4K left
    // at its transfer speed is; then the rest
    if (this->release_baud_ != 0 && this->release_baud_ != this->line_baud_)
      this->probe_rates_.push_back(this->release_baud_);
    for (size_t i = 0; i < SUPPORTED_BAUD_COUNT; i++)
      if (SUPPORTED_BAUDS[i] != this->line_baud_ && SUPPORTED_BAUDS[i] != this->release_baud_)
        this->probe_rates_.push_back(SUPPORTED_BAUDS[i]);
  }
  this->probe_rate_(0);
}

void RT4KComponent::probe_rate_(size_t index) {
  if (index >= this->probe_rates_.size()) {
    this->probe_failed_();
    return;
  }
  if (index > 0 && this->probe_yield_ && !this->queue_.empty()) {
    // A routine look while in standby: someone is waiting, they come first
    this->probe_failed_();
    return;
  }
  const uint32_t rate = this->probe_rates_[index];
  this->set_baud_(rate);
  this->set_timeout("probe", 60, [this, index, rate]() {
    if (this->held_) {
      this->busy_ = false;
      this->need_probe_ = true;
      return;
    }
    // A bare line ending clears anything half-received on the RT4K's side
    this->write_line_("");
    this->set_timeout("probe", 150, [this, index, rate]() {
      this->exchange_("ver", [](const std::string &l) { return starts(l, "Build tag:"); }, 900, 400, 2500,
                      [this, index, rate](Outcome o, std::vector<std::string> &lines) {
                        if (o == Outcome::INTERRUPTED) {
                          this->busy_ = false;
                          this->need_probe_ = true;
                          return;
                        }
                        VersionInfo info;
                        for (auto &l : lines)
                          parse_version_line(l, &info);
                        if (info.firmware.empty()) {
                          this->probe_rate_(index + 1);
                          return;
                        }
                        if (rate != this->line_baud_)
                          ESP_LOGW(TAG,
                                   "The RT4K answers at %" PRIu32 " baud, not %" PRIu32
                                   "; staying there. SVS switches on the line will not reach it until it "
                                   "restarts or Home Assistant sets it back.",
                                   rate, this->line_baud_);
                        this->silent_polls_ = 0;
                        this->publish_version_(info);
                        this->set_power_(Power::ON);
                        this->poll_status_(0, 0, 0);
                      });
    });
  });
}

void RT4KComponent::probe_failed_() {
  this->set_baud_(this->line_baud_);
  if ((int32_t) (millis() - this->boot_grace_until_) >= 0)
    this->set_power_(Power::STANDBY);
  this->busy_ = false;
  this->next_poll_ = millis() + this->poll_interval_;
}

// ---------------------------------------------------------------- state

void RT4KComponent::set_power_(Power power) {
  if (power == this->power_)
    return;
  const Power before = this->power_;
  this->power_ = power;
  ESP_LOGI(TAG, "RT4K %s", power == Power::ON ? "on" : "in standby");
#ifdef USE_SWITCH
  if (this->power_switch_ != nullptr)
    this->power_switch_->publish_state(power == Power::ON);
#endif
  if (power == Power::ON && before != Power::ON)
    this->refresh_soon_(0);
  if (before != Power::UNKNOWN)
    this->power_callbacks_.call(power == Power::ON);
}

void RT4KComponent::publish_profile_(const ProfileState &state) {
  // The path under /profile, as prof load takes it (DV1/MENU.rt4); a profile
  // elsewhere on the card keeps its full path
  std::string path = state.loaded ? state.path : "";
  if (path.size() > 9 && path.compare(0, 9, "/profile/") == 0)
    path = path.substr(9);
  const bool changed = !this->has_profile_ || path != this->profile_.path;
  const bool first = !this->has_profile_;
  this->has_profile_ = true;
  this->profile_.loaded = state.loaded;
  this->profile_.path = path;
#ifdef USE_TEXT_SENSOR
  if (this->profile_sensor_ != nullptr &&
      (changed || !this->profile_sensor_->has_state()))
    this->profile_sensor_->publish_state(path);
#endif
  if (changed && !first && !path.empty())
    this->profile_callbacks_.call(path);
}

void RT4KComponent::publish_input_(const InputState &state) {
  const bool changed = state.number != this->input_number_;
  const bool first = this->input_number_ < 0;
  this->input_number_ = state.number;
  std::string name = state.name;
#ifdef USE_SELECT
  if (this->input_select_ != nullptr) {
    if (!this->input_select_->publish_number(state.number))
      ESP_LOGW(TAG, "Input %d is not in this model's list", state.number);
    else if (name.empty())
      name = this->input_select_->current_option();
  }
#endif
  if (changed && !first)
    this->input_callbacks_.call(state.number, name);
}

void RT4KComponent::publish_output_(const OutputState &state) {
  this->output_mode_ = state.selected;
#ifdef USE_SELECT
  if (this->output_select_ != nullptr && !this->output_select_->publish_number(state.selected))
    ESP_LOGW(TAG, "Output mode %d is not in this model's list", state.selected);
#endif
}

void RT4KComponent::publish_version_(const VersionInfo &info) {
  const bool changed = info.firmware != this->version_.firmware || info.model != this->version_.model;
  this->version_ = info;
  if (changed)
    ESP_LOGI(TAG, "%s, firmware %s", info.model.c_str(), info.firmware.c_str());
#ifdef USE_TEXT_SENSOR
  if (this->firmware_sensor_ != nullptr && (changed || !this->firmware_sensor_->has_state()))
    this->firmware_sensor_->publish_state(info.firmware);
  if (this->model_sensor_ != nullptr && (changed || !this->model_sensor_->has_state()))
    this->model_sensor_->publish_state(info.model);
#endif
}

}  // namespace rt4k
}  // namespace esphome
