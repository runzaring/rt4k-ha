// The rt4k component's parsers, with the cases of tests/test_control.py.
//
//   g++ -std=c++17 -Wall -I esphome/components/rt4k tests/esphome/test_protocol.cpp
//       esphome/components/rt4k/rt4k_protocol.cpp -o /tmp/test_protocol
//   /tmp/test_protocol
//
// run_host_tests.sh does this first.

#include <cstdio>
#include <set>
#include <string>

#include "rt4k_protocol.h"

using namespace esphome::rt4k;

static int failures = 0;
static int checks = 0;

#define CHECK(cond) \
  do { \
    checks++; \
    if (!(cond)) { \
      failures++; \
      std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); \
    } \
  } while (0)

static std::string key_of(const char *given) {
  std::string key;
  return resolve_key(given, &key) ? key : std::string("<refused>");
}

static void test_remote_keys() {
  std::set<std::string> keys(REMOTE_KEYS, REMOTE_KEYS + REMOTE_KEY_COUNT);
  CHECK(REMOTE_KEY_COUNT == 52);
  CHECK(keys.size() == 52);
  for (const char *k : {"menu", "pwr", "prof12", "res4", "aux5", "aux6", "aux8", "safe"})
    CHECK(keys.count(k) == 1);
}

static void test_resolve_key() {
  CHECK(key_of("menu") == "menu");
  CHECK(key_of("MENU") == "menu");
  CHECK(key_of("  remote   down ") == "down");
  CHECK(key_of("enter") == "ok");
  CHECK(key_of("4K") == "res4k");
  CHECK(key_of("1080p") == "res1080p");
  CHECK(key_of("profile3") == "prof3");
  CHECK(key_of("custom2") == "res2");
  CHECK(key_of("auto_crop_4_3") == "aux2");
  CHECK(key_of("auto-crop-16-9") == "aux3");
  CHECK(key_of("safe_mode") == "safe");
  CHECK(key_of("power") == "pwr");
  CHECK(key_of("pwr") == "pwr");
  CHECK(key_of("power_on") == POWER_ON);
  CHECK(key_of("pwr on") == POWER_ON);
  CHECK(key_of("power_off") == POWER_OFF);
  for (const char *bad : {"", "jump", "prof13", "res5", "aux9", "remote", "rm /"})
    CHECK(key_of(bad) == "<refused>");
}

static void test_parse_input_names() {
  struct Case {
    const char *line;
    int number;
    const char *name;
  } cases[] = {
      {"input=0 HDMI ic=2 model=0", 0, "HDMI"},
      {"input=23 HD15 YPbPr ic=1 model=0", 23, "HD15 YPbPr"},
      {"input=12 SCART RGBS", 12, "SCART RGBS"},
      {"input=7 RCA YPbPr ic=0", 7, "RCA YPbPr"},
  };
  for (const auto &c : cases) {
    InputState state;
    CHECK(parse_input(c.line, &state));
    CHECK(state.number == c.number);
    CHECK(state.name == c.name);
  }
}

static void test_parse_profile() {
  ProfileState p;
  CHECK(parse_profile("prof loaded=1 dir=/profile file=DV1/MENU.rt4", &p));
  CHECK(p.loaded && p.path == "/profile/DV1/MENU.rt4");
  CHECK(parse_profile("prof loaded=1 dir=/profile file=_CRT Emulation/JVC D200.rt4", &p));
  CHECK(p.loaded && p.path == "/profile/_CRT Emulation/JVC D200.rt4");
  CHECK(parse_profile("prof loaded=0 dir=/profile file=", &p));
  CHECK(!p.loaded && p.path.empty());
  CHECK(parse_profile("prof loaded=1 file=/profile/x.rt4", &p));
  CHECK(p.path == "/profile/x.rt4");
  CHECK(!parse_profile("prof load ok", &p));
}

static void test_parse_input_and_output() {
  InputState i;
  CHECK(parse_input("input=0 ic=2 model=0", &i));
  CHECK(i.number == 0 && i.name.empty() && i.chip == 2 && i.model == 0);
  CHECK(!parse_input("input err: need a number", &i));
  OutputState o;
  CHECK(parse_output("output sel=0 live=0 model=0", &o));
  CHECK(o.selected == 0 && o.live == 0 && o.model == 0);
  CHECK(parse_output("output sel=13", &o));
  CHECK(o.selected == 13 && o.live == -1 && o.model == -1);
  CHECK(!parse_output("output err: no mode 77", &o));
  CHECK(!parse_output("input=0 HDMI", &o));
}

static void test_refusals() {
  CHECK(is_refusal("input err: need a number"));
  CHECK(is_refusal("output: bad mode"));
  CHECK(!is_refusal("input=12 SCART RGBS ic=1 model=0"));
  CHECK(!is_refusal("output sel=2 live=2 model=0"));
  CHECK(is_bad_command("Bad Command: remote jump", "remote"));
  CHECK(!is_bad_command("Bad Command: remote jump", "prof"));
  CHECK(!is_bad_command("Serial Remote: menu"));
}

static void test_clean_line() {
  std::string out;
  CHECK(clean_line("[COM] prof loaded=1 dir=/profile file=DV1/MENU.rt4\r\n", &out));
  CHECK(out == "prof loaded=1 dir=/profile file=DV1/MENU.rt4");
  CHECK(clean_line("[MCU] Powering Up", &out) && out == "Powering Up");
  CHECK(clean_line("  [COM]Serial Remote: menu  ", &out) && out == "Serial Remote: menu");
  CHECK(clean_line("plain text", &out) && out == "plain text");
  CHECK(!clean_line(std::string("\x01\x02garbage", 9), &out));
  CHECK(!clean_line("\xff\xfe noise", &out));
  CHECK(clean_line("caf\xc3\xa9", &out));
}

static void test_version() {
  VersionInfo v;
  CHECK(parse_version_line("RT4KPRO, FW Version: 1.99.28", &v));
  CHECK(v.model == "RT4KPRO" && v.firmware == "1.99.28");
  CHECK(parse_version_line("Build tag: b1999x", &v) && v.build == "b1999x");
  CHECK(!parse_version_line("prof load ok", &v));
}

static void test_paths() {
  std::string rel, err;
  CHECK(profile_relative_path("/profile/DV1/MENU.rt4", &rel, &err) && rel == "DV1/MENU.rt4");
  CHECK(profile_relative_path("Consoles/SNES 240p.rt4", &rel, &err) && rel == "Consoles/SNES 240p.rt4");
  CHECK(profile_relative_path("Consoles\\N64 (Smooth).rt4", &rel, &err) && rel == "Consoles/N64 (Smooth).rt4");
  CHECK(!profile_relative_path("../x.rt4", &rel, &err));
  CHECK(!profile_relative_path("", &rel, &err));
  CHECK(!profile_relative_path("/profile/", &rel, &err));
  CHECK(!profile_relative_path("a\nb", &rel, &err));
  CHECK(output_key(13) != nullptr && std::string(output_key(13)) == "res480p");
  CHECK(output_key(1) == nullptr);
  CHECK(is_proxy_only_command("baud 500000"));
  CHECK(is_proxy_only_command("  GET /x"));
  CHECK(!is_proxy_only_command("ver"));
  CHECK(!is_proxy_only_command("getter"));
}

int main() {
  test_remote_keys();
  test_resolve_key();
  test_parse_input_names();
  test_parse_profile();
  test_parse_input_and_output();
  test_refusals();
  test_clean_line();
  test_version();
  test_paths();
  std::printf("%d checks, %d failed\n", checks, failures);
  return failures == 0 ? 0 : 1;
}
