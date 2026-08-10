#include "prismmanifest/c_api.h"

#include "prismmanifest/manifest.hpp"

#include <cstring>
#include <stdexcept>
#include <string>

#if defined(PRISMMANIFEST_HAVE_OPENSSL)
#include <openssl/sha.h>
#endif

namespace {

void copy_msg(char* out, size_t cap, const std::string& msg) {
  if (!out || cap == 0) {
    return;
  }
  std::strncpy(out, msg.c_str(), cap - 1);
  out[cap - 1] = '\0';
}

}  // namespace

extern "C" {

PRISMMANIFEST_C_API int prismmanifest_enforce_fb(
    const uint8_t* manifest_fb,
    size_t manifest_size,
    const char* public_key_pem,
    const char* expected_key_id,
    const char* expected_dag_id,
    int allow_pass_with_human,
    char* message_out,
    size_t message_cap) {
  if (!manifest_fb || manifest_size == 0 || !public_key_pem) {
    copy_msg(message_out, message_cap, "invalid arguments");
    return 1;
  }
  try {
    std::string pem(public_key_pem);
    std::string key_id = expected_key_id ? expected_key_id : "";
    std::string dag_id = expected_dag_id ? expected_dag_id : "";
    auto result = prismmanifest::enforce_group3_boundary_flatbuffer(
        manifest_fb,
        manifest_size,
        pem,
        key_id,
        dag_id,
        "",
        allow_pass_with_human != 0);
    copy_msg(message_out, message_cap, result.message);
    if (result.decision == prismmanifest::GateDecision::ACCEPT) {
      return 0;
    }
    if (result.decision == prismmanifest::GateDecision::ACCEPT_PENDING_HUMAN) {
      return 2;
    }
    return 1;
  } catch (const std::exception& exc) {
    copy_msg(message_out, message_cap, std::string("error: ") + exc.what());
    return 1;
  }
}

PRISMMANIFEST_C_API int prismmanifest_canonical_signing_sha256(
    const uint8_t* manifest_fb,
    size_t manifest_size,
    uint8_t out_hash32[32]) {
  if (!manifest_fb || manifest_size == 0 || !out_hash32) {
    return 1;
  }
#if !defined(PRISMMANIFEST_HAVE_OPENSSL)
  return 1;
#else
  try {
    auto decoded = prismmanifest::decode_parameter_manifest(manifest_fb, manifest_size);
    std::string canon = prismmanifest::canonical_signing_json(decoded);
    SHA256(
        reinterpret_cast<const unsigned char*>(canon.data()),
        canon.size(),
        out_hash32);
    return 0;
  } catch (...) {
    return 1;
  }
#endif
}

PRISMMANIFEST_C_API const char* prismmanifest_c_version(void) {
  return "prismmanifest_c/0.2.3";
}

}  // extern "C"
