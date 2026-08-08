#include "paramgate/canonicalize.hpp"
#include "paramgate/gate.hpp"

#include <iostream>
#include <string>

int main(int argc, char** argv) {
  if (argc < 2) {
    std::cerr << "usage: paramgate_canonicalize <numeric_string>\n";
    return 2;
  }
  try {
    const int64_t micro = paramgate::canonicalize_to_micro_units(argv[1]);
    std::cout << micro << "\n" << paramgate::format_fixed_from_micro(micro) << "\n";
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "error: " << ex.what() << "\n";
    return 1;
  }
}
