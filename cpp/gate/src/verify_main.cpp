#include "prismmanifest/canonicalize.hpp"
#include "prismmanifest/gate.hpp"

#include <iostream>
#include <string>
#include <vector>

#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#endif

namespace {

std::string arg_as_utf8(int argc, char** argv, int index) {
#ifdef _WIN32
  (void)argc;
  (void)argv;
  int wargc = 0;
  LPWSTR* wargv = CommandLineToArgvW(GetCommandLineW(), &wargc);
  if (!wargv || index >= wargc) {
    if (wargv) {
      LocalFree(wargv);
    }
    throw std::runtime_error("failed to read UTF-8 command line");
  }
  int needed = WideCharToMultiByte(CP_UTF8, 0, wargv[index], -1, nullptr, 0, nullptr, nullptr);
  std::string out(needed > 0 ? static_cast<size_t>(needed - 1) : 0, '\0');
  if (needed > 1) {
    WideCharToMultiByte(CP_UTF8, 0, wargv[index], -1, out.data(), needed, nullptr, nullptr);
  }
  LocalFree(wargv);
  return out;
#else
  return std::string(argv[index]);
#endif
}

}  // namespace

int main(int argc, char** argv) {
  if (argc < 2) {
    std::cerr << "usage: prismmanifest_canonicalize <numeric_string>\n";
    return 2;
  }
  try {
    const std::string raw = arg_as_utf8(argc, argv, 1);
    const int64_t micro = prismmanifest::canonicalize_to_micro_units(raw);
    std::cout << micro << "\n" << prismmanifest::format_fixed_from_micro(micro) << "\n";
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "error: " << ex.what() << "\n";
    return 1;
  }
}
