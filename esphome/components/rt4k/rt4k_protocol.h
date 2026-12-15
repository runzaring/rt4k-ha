#pragma once

// The RT4K's text protocol: line cleanup, the replies to `prof get`, `input`,
// `output` and `ver`, and the remote's button names. Plain C++ with no ESPHome
// headers, so tests/esphome/test_protocol.cpp can build it on its own.
//
// It follows custom_components/rt4k/control.py and client.py, so the
// integration and the component accept the same names and read the same
// replies. tests/esphome/test_protocol.cpp has the same cases as
// tests/test_control.py.

#include <cstddef>
#include <cstdint>
#include <string>

namespace esphome {
namespace rt4k {

/// Pseudo-keys that turn the RT4K on (`pwr on`) and off (`remote pwr` while on)
extern const char *const POWER_ON;
extern const char *const POWER_OFF;

/// The RT4K's 52 `remote <key>` names, in RetroTINK's order
extern const char *const REMOTE_KEYS[];
extern const size_t REMOTE_KEY_COUNT;

/// Speeds the RT4K accepts on the HD-15 port, slowest first (client.py SUPPORTED_BAUDS)
extern const uint32_t SUPPORTED_BAUDS[];
extern const size_t SUPPORTED_BAUD_COUNT;

/// Longest command line the RT4K takes (client.py MAX_COMMAND_LENGTH)
static const size_t MAX_COMMAND_LENGTH = 250;
/// Longest SD card path (client.py MAX_PATH_LENGTH)
static const size_t MAX_PATH_LENGTH = 160;

/// A received line without its [COM] or [MCU] tag and line ending. False for
/// binary noise: an untagged line with control characters or broken UTF-8,
/// which is what a speed mismatch or a file transfer frame looks like.
bool clean_line(const std::string &raw, std::string *out);

/// The RT4K's own name for a remote button, or POWER_ON / POWER_OFF. Takes
/// 'menu', 'MENU', 'remote menu', 'enter', '4K', 'power_on' and the other
/// aliases control.py lists. False for anything else.
bool resolve_key(const std::string &text, std::string *key);

struct ProfileState {
  bool loaded{false};
  std::string path;  ///< absolute card path, empty when none
};

struct InputState {
  int number{-1};
  std::string name;
  int chip{-1};   ///< ic=, -1 when absent
  int model{-1};  ///< model=, -1 when absent
};

struct OutputState {
  int selected{-1};
  int live{-1};
  int model{-1};
};

struct VersionInfo {
  std::string model;     ///< "RT4KPRO"
  std::string firmware;  ///< "1.99.28"
  std::string build;     ///< "b1999x", may stay empty
};

/// 'prof loaded=1 dir=/profile file=DV1/MENU.rt4' (the file name runs to the end of the line)
bool parse_profile(const std::string &line, ProfileState *out);
/// 'input=0 HDMI ic=2 model=0'
bool parse_input(const std::string &line, InputState *out);
/// 'output sel=0 live=0 model=0'
bool parse_output(const std::string &line, OutputState *out);
/// 'RT4KPRO, FW Version: 1.99.28' fills model and firmware; 'Build tag: b1999x' fills build.
/// True when the line was one of the two.
bool parse_version_line(const std::string &line, VersionInfo *out);

/// A reply that turns a command down, such as 'input err: need a number'
bool is_refusal(const std::string &line);
/// 'Bad Command: <text>', optionally only for a command starting with word
bool is_bad_command(const std::string &line, const char *word = nullptr);

/// The remote's resolution button for an output mode, or nullptr (control.py OUTPUT_KEYS)
const char *output_key(int mode);

/// A profile path as `prof load` takes it: relative to /profile, no leading slash.
/// Takes '/profile/DV1/MENU.rt4', 'DV1/MENU.rt4' or 'DV1\MENU.rt4'.
/// False, with a reason in error, for an empty path, '..', a line break or one too long.
bool profile_relative_path(const std::string &path, std::string *relative, std::string *error);

/// Clean absolute card path: '/profile//DV1/./x.rt4' -> '/profile/DV1/x.rt4'
std::string clean_path(const std::string &path);

/// A command the command action must not pass on: it changes the line speed or
/// answers in binary frames, so it needs the serial proxy.
bool is_proxy_only_command(const std::string &text);

}  // namespace rt4k
}  // namespace esphome
