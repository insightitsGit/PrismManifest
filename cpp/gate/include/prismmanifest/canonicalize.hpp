#pragma once

#include <cstdint>
#include <stdexcept>
#include <string>

namespace prismmanifest {

constexpr int64_t kMicroUnits = 1000000LL;

/// Canonicalize a monetary/numeric string to a Decimal-like scaled int64 micro-units.
/// Handles currency symbols, thousands separators, (negatives), and trailing minus.
int64_t canonicalize_to_micro_units(const std::string& raw);

/// Format micro-units as fixed 2-decimal string (e.g. 450000000000 -> "450000.00").
std::string format_fixed_from_micro(int64_t micro, int places = 2);

}  // namespace prismmanifest
