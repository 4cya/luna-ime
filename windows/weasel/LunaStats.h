#pragma once
// Luna 上屏统计：在 Weasel 提交文本时追加 JSONL 事件到
// %APPDATA%\Rime\devices\<installation_id>\stats\<YYYY-MM-DD>.jsonl，
// 字段与 tools/stats.py 保持一致。
#include <windows.h>

#include <chrono>
#include <cstdio>
#include <ctime>
#include <mutex>
#include <random>
#include <string>

namespace luna {

inline std::wstring UserDataDir() {
  wchar_t* buf = nullptr;
  size_t len = 0;
  if (_wdupenv_s(&buf, &len, L"APPDATA") == 0 && buf) {
    std::wstring dir(buf);
    free(buf);
    return dir + L"\\Rime";
  }
  return L".";
}

inline std::string Trim(std::string s) {
  while (!s.empty() && (s.back() == '\r' || s.back() == '\n' || s.back() == ' '))
    s.pop_back();
  size_t start = 0;
  while (start < s.size() && s[start] == ' ') ++start;
  return s.substr(start);
}

inline std::string ReadFirstLine(const std::wstring& path) {
  FILE* fp = nullptr;
  if (_wfopen_s(&fp, path.c_str(), L"rb") != 0 || !fp) return "";
  char buf[256] = {0};
  size_t n = fread(buf, 1, sizeof(buf) - 1, fp);
  fclose(fp);
  std::string s(buf, n);
  size_t nl = s.find('\n');
  if (nl != std::string::npos) s.resize(nl);
  return Trim(s);
}

inline std::string InstallationId() {
  FILE* fp = nullptr;
  std::wstring path = UserDataDir() + L"\\installation.yaml";
  if (_wfopen_s(&fp, path.c_str(), L"rb") != 0 || !fp) return "win-unknown";
  char line[512];
  std::string id;
  while (fgets(line, sizeof(line), fp)) {
    std::string s(line);
    size_t pos = s.find("installation_id:");
    if (pos == std::string::npos) continue;
    id = Trim(s.substr(pos + 16));
    if (!id.empty() && id.front() == '"') id.erase(0, 1);
    if (!id.empty() && id.back() == '"') id.pop_back();
    break;
  }
  fclose(fp);
  return id.empty() ? "win-unknown" : id;
}

inline std::string CurrentScene() {
  std::string scene = ReadFirstLine(UserDataDir() + L"\\luna_scene.txt");
  if (scene == "chat" || scene == "work" || scene == "code" || scene == "default")
    return scene;
  return "default";
}

inline void EnsureDir(const std::wstring& path) {
  std::wstring cur;
  for (size_t i = 0; i < path.size(); ++i) {
    cur.push_back(path[i]);
    if (path[i] == L'\\' || path[i] == L'/') {
      if (cur.size() > 3) CreateDirectoryW(cur.c_str(), nullptr);
    }
  }
  CreateDirectoryW(path.c_str(), nullptr);
}

inline std::string Today() {
  time_t now = time(nullptr);
  tm local = {};
  localtime_s(&local, &now);
  char buf[16];
  strftime(buf, sizeof(buf), "%Y-%m-%d", &local);
  return buf;
}

inline std::string NewUuid() {
  static std::mutex mu;
  static std::mt19937_64 rng(std::random_device{}());
  uint64_t a, b;
  {
    std::lock_guard<std::mutex> lock(mu);
    a = rng();
    b = rng();
  }
  char buf[40];
  snprintf(buf, sizeof(buf), "%08x-%04x-4%03x-%04x-%012llx",
           (unsigned)(a >> 32), (unsigned)((a >> 16) & 0xFFFF),
           (unsigned)(a & 0x0FFF), (unsigned)((b >> 48) & 0x0FFF) | 0x8000,
           (unsigned long long)(b & 0xFFFFFFFFFFFFULL));
  return buf;
}

inline int Utf8Chars(const std::string& s) {
  int count = 0;
  for (unsigned char c : s) {
    if ((c & 0xC0) != 0x80) ++count;
  }
  return count;
}

inline std::string JsonEscape(const std::string& s) {
  std::string out;
  for (char c : s) {
    if (c == '"' || c == '\\') out.push_back('\\');
    out.push_back(c);
  }
  return out;
}

struct StatsState {
  std::mutex mu;
  std::string date;
  int session_seq = 0;
};

inline StatsState& State() {
  static StatsState state;
  return state;
}

inline void NewSession() {
  auto& st = State();
  std::lock_guard<std::mutex> lock(st.mu);
  std::string today = Today();
  if (today != st.date) {
    st.date = today;
    st.session_seq = 0;
  }
  ++st.session_seq;
}

inline void RecordCommit(const char* text) {
  if (!text || !*text) return;
  std::string body(text);
  int chars = Utf8Chars(body);
  if (chars <= 0) return;
  auto& st = State();
  std::lock_guard<std::mutex> lock(st.mu);
  std::string date = Today();
  int seq = (st.date == date) ? st.session_seq : 0;
  long long ts = std::chrono::duration_cast<std::chrono::seconds>(
                     std::chrono::system_clock::now().time_since_epoch())
                     .count();
  std::string id = InstallationId();
  std::string scene = CurrentScene();
  char line[512];
  snprintf(line, sizeof(line),
           "{\"event_id\":\"%s\",\"date\":\"%s\",\"device_id\":\"%s\","
           "\"ts\":%lld,\"source\":\"pinyin\",\"chars\":%d,"
           "\"session_seq\":%d,\"scene\":\"%s\"}\n",
           NewUuid().c_str(), date.c_str(), JsonEscape(id).c_str(), ts, chars,
           seq, JsonEscape(scene).c_str());
  std::wstring dir = UserDataDir() + L"\\devices\\" +
                     std::wstring(id.begin(), id.end()) + L"\\stats";
  EnsureDir(dir);
  std::wstring path = dir + L"\\" + std::wstring(date.begin(), date.end()) +
                      L".jsonl";
  FILE* fp = nullptr;
  if (_wfopen_s(&fp, path.c_str(), L"ab") == 0 && fp) {
    fwrite(line, 1, strlen(line), fp);
    fclose(fp);
  }
}

}  // namespace luna
