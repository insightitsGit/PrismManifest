#include "prismmanifest/canonicalize.hpp"

#include <algorithm>
#include <cctype>
#include <climits>
#include <cstdint>
#include <stdexcept>
#include <string>

namespace prismmanifest {
namespace {

std::string strip_noise(std::string text) {
  text.erase(std::remove_if(text.begin(), text.end(),
                            [](unsigned char ch) { return std::isspace(ch) != 0; }),
             text.end());

  std::string out;
  out.reserve(text.size());
  for (size_t i = 0; i < text.size();) {
    unsigned char c = static_cast<unsigned char>(text[i]);
    if (c == '$' || c == '\xA3' || c == '\xA5') {
      ++i;
      continue;
    }
    // UTF-8 euro: E2 82 AC
    if (c == 0xE2 && i + 2 < text.size() &&
        static_cast<unsigned char>(text[i + 1]) == 0x82 &&
        static_cast<unsigned char>(text[i + 2]) == 0xAC) {
      i += 3;
      continue;
    }
    if (c == ',') {
      ++i;
      continue;
    }
    out.push_back(static_cast<char>(c));
    ++i;
  }
  return out;
}

// Half-even (banker's) rounding on the digit after micro-units.
int64_t round_half_even(int64_t abs_scaled, int rem_digit, bool more_nonzero) {
  if (rem_digit > 5 || (rem_digit == 5 && more_nonzero)) {
    if (abs_scaled == INT64_MAX) {
      throw std::overflow_error("micro-units overflow int64");
    }
    return abs_scaled + 1;
  }
  if (rem_digit == 5 && !more_nonzero && (abs_scaled & 1) != 0) {
    if (abs_scaled == INT64_MAX) {
      throw std::overflow_error("micro-units overflow int64");
    }
    return abs_scaled + 1;
  }
  return abs_scaled;
}

bool mul_add_overflow(uint64_t& acc, uint64_t digit) {
  if (acc > (UINT64_MAX - digit) / 10ULL) {
    return true;
  }
  acc = acc * 10ULL + digit;
  return false;
}

}  // namespace

int64_t canonicalize_to_micro_units(const std::string& raw) {
  std::string text = strip_noise(raw);
  if (text.empty()) {
    throw std::invalid_argument("cannot canonicalize empty numeric claim");
  }

  bool negative = false;
  if (text.front() == '(' && text.back() == ')') {
    negative = true;
    text = text.substr(1, text.size() - 2);
  } else if (!text.empty() && text.back() == '-' && text.front() != '-') {
    negative = true;
    text.pop_back();
  } else if (!text.empty() && text.front() == '-') {
    negative = true;
    text.erase(text.begin());
  } else if (!text.empty() && text.front() == '+') {
    text.erase(text.begin());
  }

  if (text.empty() || text == ".") {
    throw std::invalid_argument("cannot canonicalize empty numeric claim");
  }

  size_t dot = text.find('.');
  std::string whole = (dot == std::string::npos) ? text : text.substr(0, dot);
  std::string frac = (dot == std::string::npos) ? "" : text.substr(dot + 1);
  if (whole.empty() && frac.empty()) {
    throw std::invalid_argument("cannot canonicalize numeric claim: " + raw);
  }
  if (whole.empty()) {
    whole = "0";
  }
  for (char ch : whole) {
    if (!std::isdigit(static_cast<unsigned char>(ch))) {
      throw std::invalid_argument("cannot canonicalize numeric claim: " + raw);
    }
  }
  for (char ch : frac) {
    if (!std::isdigit(static_cast<unsigned char>(ch))) {
      throw std::invalid_argument("cannot canonicalize numeric claim: " + raw);
    }
  }

  while (frac.size() < 6) {
    frac.push_back('0');
  }
  int rem_digit = 0;
  bool more_nonzero = false;
  if (frac.size() > 6) {
    rem_digit = frac[6] - '0';
    for (size_t i = 7; i < frac.size(); ++i) {
      if (frac[i] != '0') {
        more_nonzero = true;
        break;
      }
    }
    frac.resize(6);
  }

  // Exact fixed-point: whole * 1_000_000 + frac_digits (no floating point).
  uint64_t whole_u = 0;
  for (char ch : whole) {
    if (mul_add_overflow(whole_u, static_cast<uint64_t>(ch - '0'))) {
      throw std::overflow_error("micro-units overflow int64");
    }
  }
  if (whole_u > static_cast<uint64_t>(INT64_MAX) / 1000000ULL) {
    throw std::overflow_error("micro-units overflow int64");
  }
  uint64_t micro_u = whole_u * 1000000ULL;
  uint64_t frac_u = 0;
  for (char ch : frac) {
    frac_u = frac_u * 10ULL + static_cast<uint64_t>(ch - '0');
  }
  if (micro_u > static_cast<uint64_t>(INT64_MAX) - frac_u) {
    throw std::overflow_error("micro-units overflow int64");
  }
  int64_t abs_micro = round_half_even(static_cast<int64_t>(micro_u + frac_u), rem_digit, more_nonzero);
  return negative ? -abs_micro : abs_micro;
}

std::string format_fixed_from_micro(int64_t micro, int places) {
  bool neg = micro < 0;
  uint64_t abs_micro = neg ? static_cast<uint64_t>(-micro) : static_cast<uint64_t>(micro);
  uint64_t scale = 1;
  for (int i = 0; i < places; ++i) {
    scale *= 10ULL;
  }
  uint64_t as_places = abs_micro;
  if (places < 6) {
    uint64_t div = 1;
    for (int i = 0; i < (6 - places); ++i) {
      div *= 10ULL;
    }
    as_places = (abs_micro + div / 2) / div;
  } else if (places > 6) {
    for (int i = 0; i < (places - 6); ++i) {
      as_places *= 10ULL;
    }
  }
  uint64_t whole = as_places / scale;
  uint64_t frac = as_places % scale;
  std::string frac_s = std::to_string(frac);
  if (static_cast<int>(frac_s.size()) < places) {
    frac_s = std::string(static_cast<size_t>(places - frac_s.size()), '0') + frac_s;
  }
  return (neg ? "-" : "") + std::to_string(whole) + "." + frac_s;
}

}  // namespace prismmanifest
