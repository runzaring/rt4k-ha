#include "rt4k_protocol.h"

#include <cctype>
#include <cstdlib>
#include <cstring>
#include <map>
#include <vector>

namespace esphome {
namespace rt4k {

const char *const POWER_ON = "power_on";
const char *const POWER_OFF = "power_off";

const char *const REMOTE_KEYS[] = {
    "pwr",     "menu",    "up",      "down",     "left",    "right",  "ok",     "back",   "diag",   "stat",
    "input",   "output",  "scaler",  "sfx",      "adc",     "col",    "aud",    "prof",   "prof1",  "prof2",
    "prof3",   "prof4",   "prof5",   "prof6",    "prof7",   "prof8",  "prof9",  "prof10", "prof11", "prof12",
    "gain",    "phase",   "pause",   "safe",     "genlock", "buffer", "res4k",  "res1080p", "res1440p", "res480p",
    "res1",    "res2",    "res3",    "res4",     "aux1",    "aux2",   "aux3",   "aux4",   "aux5",   "aux6",
    "aux7",    "aux8",
};
const size_t REMOTE_KEY_COUNT = sizeof(REMOTE_KEYS) / sizeof(REMOTE_KEYS[0]);

const uint32_t SUPPORTED_BAUDS[] = {9600, 19200, 38400, 57600, 115200, 500000, 1000000, 2000000};
const size_t SUPPORTED_BAUD_COUNT = sizeof(SUPPORTED_BAUDS) / sizeof(SUPPORTED_BAUDS[0]);

namespace {

struct Alias {
  const char *from;
  const char *to;
};

// control.py KEY_ALIASES: hass-RT4K's names, so automations written for it keep working
const Alias KEY_ALIASES[] = {
    {"power", "pwr"},
    {"enter", "ok"},
    {"diagnostics", "diag"},
    {"statistics", "stat"},
    {"cropping", "scaler"},
    {"processing", "sfx"},
    {"effects", "sfx"},
    {"color", "col"},
    {"audio", "aud"},
    {"profiles", "prof"},
    {"profile1", "prof1"},
    {"profile2", "prof2"},
    {"profile3", "prof3"},
    {"profile4", "prof4"},
    {"profile5", "prof5"},
    {"profile6", "prof6"},
    {"profile7", "prof7"},
    {"profile8", "prof8"},
    {"profile9", "prof9"},
    {"profile10", "prof10"},
    {"profile11", "prof11"},
    {"profile12", "prof12"},
    {"auto_gain", "gain"},
    {"auto_phase", "phase"},
    {"safe_mode", "safe"},
    {"gen_lock", "genlock"},
    {"triple_buffer", "buffer"},
    {"4k", "res4k"},
    {"1080p", "res1080p"},
    {"1440p", "res1440p"},
    {"480p", "res480p"},
    {"custom1", "res1"},
    {"custom2", "res2"},
    {"custom3", "res3"},
    {"custom4", "res4"},
    {"auto_crop_vertical", "aux1"},
    {"auto_crop_4_3", "aux2"},
    {"auto_crop_16_9", "aux3"},
};

const Alias POWER_WORDS[] = {
    {"power_on", "power_on"}, {"pwr_on", "power_on"},   {"on", "power_on"},
    {"power_off", "power_off"}, {"pwr_off", "power_off"}, {"off", "power_off"},
};

struct OutputKey {
  int mode;
  const char *key;
};

// control.py OUTPUT_KEYS: the remote's resolution buttons and the modes they pick
const OutputKey OUTPUT_KEYS[] = {
    {0, "res4k"}, {2, "res1080p"}, {4, "res1440p"}, {13, "res480p"},
    {69, "res1"}, {70, "res2"},    {71, "res3"},    {72, "res4"},
};

bool is_word_char(char c) { return std::isalnum(static_cast<unsigned char>(c)) || c == '_'; }

std::string lower(const std::string &text) {
  std::string out(text);
  for (auto &c : out)
    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return out;
}

bool starts_with(const std::string &text, const char *prefix) {
  return text.compare(0, std::strlen(prefix), prefix) == 0;
}

// Python's dict(re.findall(r"(\w+)=(\S*)", text)): a later field of the same name wins
std::map<std::string, std::string> fields(const std::string &text) {
  std::map<std::string, std::string> found;
  size_t i = 0;
  const size_t n = text.size();
  while (i < n) {
    if (!is_word_char(text[i])) {
      i++;
      continue;
    }
    size_t start = i;
    while (i < n && is_word_char(text[i]))
      i++;
    if (i < n && text[i] == '=') {
      std::string name = text.substr(start, i - start);
      size_t vstart = ++i;
      while (i < n && !std::isspace(static_cast<unsigned char>(text[i])))
        i++;
      found[name] = text.substr(vstart, i - vstart);
    }
  }
  return found;
}

// Python's int(): optional sign, then digits only
bool to_int(const std::string &text, int *out) {
  if (text.empty())
    return false;
  size_t i = (text[0] == '-' || text[0] == '+') ? 1 : 0;
  if (i == text.size())
    return false;
  for (size_t j = i; j < text.size(); j++)
    if (!std::isdigit(static_cast<unsigned char>(text[j])))
      return false;
  *out = std::atoi(text.c_str());
  return true;
}

int field_int(const std::map<std::string, std::string> &found, const char *name) {
  auto it = found.find(name);
  int value;
  if (it != found.end() && to_int(it->second, &value))
    return value;
  return -1;
}

bool valid_utf8(const std::string &text) {
  size_t i = 0;
  const size_t n = text.size();
  while (i < n) {
    unsigned char c = text[i];
    size_t extra;
    if (c < 0x80) {
      extra = 0;
    } else if ((c & 0xE0) == 0xC0 && c >= 0xC2) {
      extra = 1;
    } else if ((c & 0xF0) == 0xE0) {
      extra = 2;
    } else if ((c & 0xF8) == 0xF0 && c <= 0xF4) {
      extra = 3;
    } else {
      return false;
    }
    if (i + extra >= n && extra > 0)
      return false;
    for (size_t k = 1; k <= extra; k++)
      if ((static_cast<unsigned char>(text[i + k]) & 0xC0) != 0x80)
        return false;
    i += extra + 1;
  }
  return true;
}

// ^\s*\[(?:COM|MCU)\]\s?  -- returns the length of the tag, or 0
size_t tag_length(const std::string &text) {
  size_t i = 0;
  while (i < text.size() && std::isspace(static_cast<unsigned char>(text[i])))
    i++;
  if (text.compare(i, 5, "[COM]") != 0 && text.compare(i, 5, "[MCU]") != 0)
    return 0;
  i += 5;
  if (i < text.size() && std::isspace(static_cast<unsigned char>(text[i])))
    i++;
  return i;
}

}  // namespace

bool clean_line(const std::string &raw, std::string *out) {
  std::string text = raw;
  while (!text.empty() && (text.back() == '\r' || text.back() == '\n'))
    text.pop_back();
  while (!text.empty() && (text.front() == '\r' || text.front() == '\n'))
    text.erase(0, 1);
  size_t tag = tag_length(text);
  const bool prefixed = tag > 0;
  text.erase(0, tag);
  while (!text.empty() && (text.back() == ' ' || text.back() == '\t' || text.back() == '\r'))
    text.pop_back();
  if (!prefixed) {
    if (!valid_utf8(text))
      return false;
    for (unsigned char c : text) {
      if ((c <= 0x08) || c == 0x0B || c == 0x0C || (c >= 0x0E && c <= 0x1F) || c == 0x7F)
        return false;
    }
  }
  *out = text;
  return true;
}

bool resolve_key(const std::string &text, std::string *key) {
  // " ".join(text.strip().lower().split())
  std::string word;
  {
    std::string low = lower(text);
    size_t i = 0;
    while (i < low.size()) {
      while (i < low.size() && std::isspace(static_cast<unsigned char>(low[i])))
        i++;
      size_t start = i;
      while (i < low.size() && !std::isspace(static_cast<unsigned char>(low[i])))
        i++;
      if (i > start) {
        if (!word.empty())
          word += ' ';
        word += low.substr(start, i - start);
      }
    }
  }
  if (starts_with(word, "remote ")) {
    word = word.substr(7);
    while (!word.empty() && word.front() == ' ')
      word.erase(0, 1);
  }
  for (auto &c : word) {
    if (c == '-' || c == ' ')
      c = '_';
  }
  for (const auto &alias : POWER_WORDS) {
    if (word == alias.from) {
      *key = alias.to;
      return true;
    }
  }
  for (const auto &alias : KEY_ALIASES) {
    if (word == alias.from) {
      word = alias.to;
      break;
    }
  }
  for (size_t i = 0; i < REMOTE_KEY_COUNT; i++) {
    if (word == REMOTE_KEYS[i]) {
      *key = word;
      return true;
    }
  }
  return false;
}

std::string clean_path(const std::string &path) {
  std::string out;
  size_t i = 0;
  const size_t n = path.size();
  while (i <= n) {
    size_t j = i;
    while (j < n && path[j] != '/' && path[j] != '\\')
      j++;
    std::string part = path.substr(i, j - i);
    if (!part.empty() && part != ".") {
      out += '/';
      out += part;
    }
    i = j + 1;
  }
  return out.empty() ? "/" : out;
}

bool parse_profile(const std::string &line, ProfileState *out) {
  if (!starts_with(line, "prof loaded="))
    return false;
  std::string head = line;
  std::string file;
  bool found = false;
  size_t at = line.find(" file=");
  if (at != std::string::npos) {
    head = line.substr(0, at);
    file = line.substr(at + 6);
    found = true;
  }
  auto f = fields(head);
  auto loaded = f.find("loaded");
  out->loaded = loaded != f.end() && loaded->second != "0" && !loaded->second.empty();
  // file.strip()
  while (!file.empty() && std::isspace(static_cast<unsigned char>(file.back())))
    file.pop_back();
  while (!file.empty() && std::isspace(static_cast<unsigned char>(file.front())))
    file.erase(0, 1);
  if (!found || file.empty()) {
    out->path.clear();
    return true;
  }
  if (file[0] == '/') {
    out->path = clean_path(file);
    return true;
  }
  auto dir = f.find("dir");
  std::string folder = (dir != f.end() && !dir->second.empty()) ? dir->second : "/profile";
  out->path = clean_path(folder + "/" + file);
  return true;
}

bool parse_input(const std::string &line, InputState *out) {
  // \binput=(\d+)
  size_t pos = 0;
  while ((pos = line.find("input=", pos)) != std::string::npos) {
    if (pos == 0 || !is_word_char(line[pos - 1])) {
      size_t i = pos + 6;
      size_t start = i;
      while (i < line.size() && std::isdigit(static_cast<unsigned char>(line[i])))
        i++;
      if (i > start) {
        out->number = std::atoi(line.substr(start, i - start).c_str());
        std::string rest = line.substr(i);
        // the name: words up to the first field
        std::string name;
        size_t k = 0;
        while (k < rest.size()) {
          while (k < rest.size() && std::isspace(static_cast<unsigned char>(rest[k])))
            k++;
          size_t ws = k;
          while (k < rest.size() && !std::isspace(static_cast<unsigned char>(rest[k])))
            k++;
          if (k == ws)
            break;
          std::string word = rest.substr(ws, k - ws);
          if (word.find('=') != std::string::npos)
            break;
          if (!name.empty())
            name += ' ';
          name += word;
        }
        auto f = fields(rest);
        out->name = name;
        out->chip = field_int(f, "ic");
        out->model = field_int(f, "model");
        return true;
      }
    }
    pos += 6;
  }
  return false;
}

bool parse_output(const std::string &line, OutputState *out) {
  if (!starts_with(line, "output"))
    return false;
  auto f = fields(line);
  auto sel = f.find("sel");
  int selected;
  if (sel == f.end() || !to_int(sel->second, &selected))
    return false;
  out->selected = selected;
  out->live = field_int(f, "live");
  out->model = field_int(f, "model");
  return true;
}

bool parse_version_line(const std::string &line, VersionInfo *out) {
  size_t at = line.find("FW Version:");
  if (at != std::string::npos) {
    std::string model = line.substr(0, at);
    // .strip(" ,")
    while (!model.empty() && (model.back() == ' ' || model.back() == ','))
      model.pop_back();
    while (!model.empty() && (model.front() == ' ' || model.front() == ','))
      model.erase(0, 1);
    std::string firmware = line.substr(at + 11);
    while (!firmware.empty() && std::isspace(static_cast<unsigned char>(firmware.back())))
      firmware.pop_back();
    while (!firmware.empty() && std::isspace(static_cast<unsigned char>(firmware.front())))
      firmware.erase(0, 1);
    out->model = model.empty() ? "RT4K" : model;
    out->firmware = firmware;
    return true;
  }
  if (starts_with(line, "Build tag:")) {
    std::string build = line.substr(10);
    while (!build.empty() && std::isspace(static_cast<unsigned char>(build.back())))
      build.pop_back();
    while (!build.empty() && std::isspace(static_cast<unsigned char>(build.front())))
      build.erase(0, 1);
    out->build = build;
    return true;
  }
  return false;
}

bool is_refusal(const std::string &line) {
  static const char *const WORDS[] = {"err", "error", "fail", "failed", "invalid", "bad", "usage", "unknown", "need"};
  size_t i = 0;
  while (i < line.size()) {
    if (!is_word_char(line[i])) {
      i++;
      continue;
    }
    size_t start = i;
    while (i < line.size() && is_word_char(line[i]))
      i++;
    std::string word = lower(line.substr(start, i - start));
    for (const char *w : WORDS)
      if (word == w)
        return true;
  }
  return false;
}

bool is_bad_command(const std::string &line, const char *word) {
  if (!starts_with(line, "Bad Command"))
    return false;
  return word == nullptr || line.find(word) != std::string::npos;
}

const char *output_key(int mode) {
  for (const auto &entry : OUTPUT_KEYS)
    if (entry.mode == mode)
      return entry.key;
  return nullptr;
}

bool profile_relative_path(const std::string &path, std::string *relative, std::string *error) {
  for (char c : path) {
    if (c == '\r' || c == '\n' || c == '\0') {
      *error = "The path has a line break or NUL in it";
      return false;
    }
  }
  std::string clean = clean_path(path);
  // '..' anywhere is refused, as client.py normalize_path does
  size_t i = 0;
  while (i < clean.size()) {
    size_t j = clean.find('/', i + 1);
    if (j == std::string::npos)
      j = clean.size();
    if (clean.compare(i, j - i, "/..") == 0) {
      *error = "'..' is not allowed in RT4K paths";
      return false;
    }
    i = j;
  }
  if (clean.size() > MAX_PATH_LENGTH) {
    *error = "The path is longer than 160 bytes";
    return false;
  }
  std::string low = lower(clean);
  if (low == "/profile") {
    *error = "No profile given";
    return false;
  }
  if (low.compare(0, 9, "/profile/") == 0)
    clean = clean.substr(8);
  std::string rel = clean.substr(1);
  if (rel.empty()) {
    *error = "No profile given";
    return false;
  }
  *relative = rel;
  return true;
}

bool is_proxy_only_command(const std::string &text) {
  static const char *const WORDS[] = {"baud", "get", "put", "osd", "osd2", "font", "fwup"};
  size_t i = 0;
  while (i < text.size() && std::isspace(static_cast<unsigned char>(text[i])))
    i++;
  size_t start = i;
  while (i < text.size() && !std::isspace(static_cast<unsigned char>(text[i])))
    i++;
  std::string word = lower(text.substr(start, i - start));
  for (const char *w : WORDS)
    if (word == w)
      return true;
  return false;
}

}  // namespace rt4k
}  // namespace esphome
