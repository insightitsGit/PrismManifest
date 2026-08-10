#pragma once

#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

namespace prismmanifest {
namespace fb {

/** Minimal FlatBuffers table reader (enough for ParameterManifest decode). */
class Table {
 public:
  Table() = default;
  Table(const uint8_t* buf, size_t size, uint32_t pos) : buf_(buf), size_(size), pos_(pos) {}

  static Table from_root(const uint8_t* buf, size_t size) {
    if (size < 4) {
      throw std::runtime_error("flatbuffer too small");
    }
    uint32_t root = read_u32(buf, 0);
    if (root + 4 > size) {
      throw std::runtime_error("flatbuffer root out of range");
    }
    return Table(buf, size, root);
  }

  uint16_t offset(uint16_t vtable_offset) const {
    int32_t vtable_rel = read_i32(buf_, pos_);
    uint32_t vtable = static_cast<uint32_t>(static_cast<int32_t>(pos_) - vtable_rel);
    uint16_t vsize = read_u16(buf_, vtable);
    if (vtable_offset >= vsize) {
      return 0;
    }
    return read_u16(buf_, vtable + vtable_offset);
  }

  bool has(uint16_t field_id) const { return offset(static_cast<uint16_t>(4 + field_id * 2)) != 0; }

  // field_id is 0-based slot index (matches flatc Prepend*Slot index).
  uint32_t field_pos(uint16_t field_id) const {
    uint16_t off = offset(static_cast<uint16_t>(4 + field_id * 2));
    return off ? pos_ + off : 0;
  }

  std::string string_field(uint16_t field_id) const {
    uint32_t p = field_pos(field_id);
    if (!p) {
      return {};
    }
    uint32_t str_pos = p + read_u32(buf_, p);
    uint32_t len = read_u32(buf_, str_pos);
    const char* s = reinterpret_cast<const char*>(buf_ + str_pos + 4);
    return std::string(s, s + len);
  }

  int32_t i32_field(uint16_t field_id, int32_t def = 0) const {
    uint32_t p = field_pos(field_id);
    return p ? read_i32(buf_, p) : def;
  }

  uint32_t u32_field(uint16_t field_id, uint32_t def = 0) const {
    uint32_t p = field_pos(field_id);
    return p ? read_u32(buf_, p) : def;
  }

  int64_t i64_field(uint16_t field_id, int64_t def = 0) const {
    uint32_t p = field_pos(field_id);
    return p ? read_i64(buf_, p) : def;
  }

  uint16_t u16_field(uint16_t field_id, uint16_t def = 0) const {
    uint32_t p = field_pos(field_id);
    return p ? read_u16(buf_, p) : def;
  }

  double f64_field(uint16_t field_id, double def = 0.0) const {
    uint32_t p = field_pos(field_id);
    return p ? read_f64(buf_, p) : def;
  }

  bool bool_field(uint16_t field_id, bool def = false) const {
    uint32_t p = field_pos(field_id);
    return p ? buf_[p] != 0 : def;
  }

  int8_t i8_field(uint16_t field_id, int8_t def = 0) const {
    uint32_t p = field_pos(field_id);
    return p ? static_cast<int8_t>(buf_[p]) : def;
  }

  Table table_field(uint16_t field_id) const {
    uint32_t p = field_pos(field_id);
    if (!p) {
      return {};
    }
    uint32_t obj = p + read_u32(buf_, p);
    return Table(buf_, size_, obj);
  }

  uint32_t vector_len(uint16_t field_id) const {
    uint32_t p = field_pos(field_id);
    if (!p) {
      return 0;
    }
    uint32_t vec = p + read_u32(buf_, p);
    return read_u32(buf_, vec);
  }

  Table table_vector_at(uint16_t field_id, uint32_t index) const {
    uint32_t p = field_pos(field_id);
    if (!p) {
      return {};
    }
    uint32_t vec = p + read_u32(buf_, p);
    uint32_t len = read_u32(buf_, vec);
    if (index >= len) {
      throw std::out_of_range("flatbuffer vector index");
    }
    uint32_t elem_off = vec + 4 + index * 4;
    uint32_t obj = elem_off + read_u32(buf_, elem_off);
    return Table(buf_, size_, obj);
  }

  std::string string_vector_at(uint16_t field_id, uint32_t index) const {
    uint32_t p = field_pos(field_id);
    if (!p) {
      return {};
    }
    uint32_t vec = p + read_u32(buf_, p);
    uint32_t len = read_u32(buf_, vec);
    if (index >= len) {
      throw std::out_of_range("flatbuffer vector index");
    }
    uint32_t elem_off = vec + 4 + index * 4;
    uint32_t str_pos = elem_off + read_u32(buf_, elem_off);
    uint32_t slen = read_u32(buf_, str_pos);
    const char* s = reinterpret_cast<const char*>(buf_ + str_pos + 4);
    return std::string(s, s + slen);
  }

  bool valid() const { return buf_ != nullptr && size_ > 0; }

 private:
  const uint8_t* buf_ = nullptr;
  size_t size_ = 0;
  uint32_t pos_ = 0;

  static uint16_t read_u16(const uint8_t* b, uint32_t off) {
    uint16_t v;
    std::memcpy(&v, b + off, 2);
    return v;
  }
  static uint32_t read_u32(const uint8_t* b, uint32_t off) {
    uint32_t v;
    std::memcpy(&v, b + off, 4);
    return v;
  }
  static int32_t read_i32(const uint8_t* b, uint32_t off) {
    int32_t v;
    std::memcpy(&v, b + off, 4);
    return v;
  }
  static int64_t read_i64(const uint8_t* b, uint32_t off) {
    int64_t v;
    std::memcpy(&v, b + off, 8);
    return v;
  }
  static double read_f64(const uint8_t* b, uint32_t off) {
    double v;
    std::memcpy(&v, b + off, 8);
    return v;
  }
};

}  // namespace fb
}  // namespace prismmanifest
