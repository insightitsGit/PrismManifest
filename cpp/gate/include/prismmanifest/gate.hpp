#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace prismmanifest {

enum class GateStatus : int8_t {
  REFUSE = 0,
  PASS_WITH_HUMAN = 1,
  PASS = 2,
};

enum class GateDecision {
  ACCEPT,
  ACCEPT_PENDING_HUMAN,
  REJECT,
};

struct GateResult {
  GateDecision decision;
  GateStatus gate_status;
  std::string message;
};

/**
 * Hard Group 3 binary boundary over pre-decoded signing material.
 *
 * Verifies Ed25519 signature over the UTF-8 JSON signing payload, then enforces
 * gate status. Prefer enforce_group3_boundary_flatbuffer() (manifest.hpp) at the
 * binary entrypoint — that path decodes ParameterManifest FlatBuffers first.
 *
 * OpenSSL is required for Ed25519 verify (PRISMMANIFEST_HAVE_OPENSSL).
 */
GateResult enforce_group3_boundary_openssl(
    const std::string& canonical_signing_utf8,
    const std::string& signature_raw,
    const std::string& public_key_pem,
    GateStatus gate_status,
    bool allow_pass_with_human = false);

GateStatus decide_gate_status(
    int64_t disagreement_micro,
    double ocr_confidence,
    bool span_grounded,
    bool anchors_verified,
    bool plausibility_ok = true);

}  // namespace prismmanifest
