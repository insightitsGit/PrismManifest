#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "prismmanifest/gate.hpp"

namespace prismmanifest {

struct ProvenanceSpanView {
  std::string doc_id;
  uint32_t page = 0;
  std::string form_anchor;
  int32_t tax_year = 0;
  uint32_t char_start = 0;
  uint32_t char_end = 0;
  std::string raw_text;
  double ocr_confidence = 0.0;
};

struct VerifyFlagsView {
  bool span_match = false;
  bool anchor_match = false;
  bool digit_match = false;
  bool dual_ocr_consensus = false;
  bool rule_ok = false;
};

struct FieldClaimView {
  std::string name;
  std::string value_fixed;
  int64_t value_fixed_micro = 0;
  std::string unit;
  std::vector<ProvenanceSpanView> provenance;
  std::string digit_fingerprint;
  std::vector<std::string> method_votes;
  VerifyFlagsView verify;
};

struct QuorumProofView {
  uint16_t required_votes = 0;
  uint16_t obtained_votes = 0;
  std::vector<std::string> disagreements;
};

struct AttestationView {
  std::string algorithm;
  std::string key_id;
  std::string signature_base64;
  int64_t signed_at_unix = 0;
};

struct DecodedManifest {
  std::string schema_version;
  std::string dag_id;
  std::string dag_compatibility_hash;
  std::vector<FieldClaimView> fields;
  QuorumProofView quorum;
  GateStatus gate = GateStatus::REFUSE;
  AttestationView attestation;
};

/** Decode ParameterManifest FlatBuffer (schemas/prismmanifest.fbs). */
DecodedManifest decode_parameter_manifest(const uint8_t* buf, size_t size);

/** Rebuild Python-compatible canonical signing UTF-8 JSON (attestation excluded). */
std::string canonical_signing_json(const DecodedManifest& m);

/** Standard base64 decode (RFC 4648). */
std::vector<uint8_t> base64_decode(const std::string& b64);

/**
 * Full Group 3 boundary on FlatBuffer bytes.
 * Rejects unsigned / bad-sig / REFUSE before any DAG compute.
 */
GateResult enforce_group3_boundary_flatbuffer(
    const uint8_t* manifest_fb,
    size_t manifest_size,
    const std::string& public_key_pem,
    const std::string& expected_key_id,
    const std::string& expected_dag_id = "",
    const std::string& expected_dag_compatibility_hash = "",
    bool allow_pass_with_human = false);

}  // namespace prismmanifest
