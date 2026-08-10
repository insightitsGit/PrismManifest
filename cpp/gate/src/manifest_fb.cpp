#include "prismmanifest/manifest.hpp"

#include "prismmanifest/flatbuffer_reader.hpp"

#include <cmath>
#include <iomanip>
#include <sstream>
#include <stdexcept>

#if defined(PRISMMANIFEST_HAVE_OPENSSL)
#include <openssl/evp.h>
#include <openssl/pem.h>
#endif

namespace prismmanifest {
namespace {

std::string json_escape(const std::string& s) {
  std::string out;
  out.reserve(s.size() + 8);
  for (unsigned char ch : s) {
    switch (ch) {
      case '"':
        out += "\\\"";
        break;
      case '\\':
        out += "\\\\";
        break;
      case '\b':
        out += "\\b";
        break;
      case '\f':
        out += "\\f";
        break;
      case '\n':
        out += "\\n";
        break;
      case '\r':
        out += "\\r";
        break;
      case '\t':
        out += "\\t";
        break;
      default:
        if (ch < 0x20) {
          std::ostringstream oss;
          oss << "\\u" << std::hex << std::setw(4) << std::setfill('0') << static_cast<int>(ch);
          out += oss.str();
        } else {
          out.push_back(static_cast<char>(ch));
        }
    }
  }
  return out;
}

std::string json_string(const std::string& s) { return "\"" + json_escape(s) + "\""; }

// Match Python json.dumps for rounded float values used in manifests.
std::string json_number(double v) {
  // Values are round(..., 6) in Python before dump.
  double r = std::round(v * 1e6) / 1e6;
  std::ostringstream oss;
  oss << std::setprecision(15) << r;
  std::string s = oss.str();
  // Trim trailing zeros after decimal for Python-like shortest form.
  auto dot = s.find('.');
  if (dot != std::string::npos) {
    while (!s.empty() && s.back() == '0') {
      s.pop_back();
    }
    if (!s.empty() && s.back() == '.') {
      s.pop_back();
    }
  }
  if (s.empty() || s == "-") {
    return "0";
  }
  return s;
}

std::string json_bool(bool v) { return v ? "true" : "false"; }

ProvenanceSpanView decode_prov(const fb::Table& t) {
  ProvenanceSpanView p;
  p.doc_id = t.string_field(0);
  p.page = t.u32_field(1);
  p.form_anchor = t.string_field(2);
  p.tax_year = t.i32_field(3);
  p.char_start = t.u32_field(4);
  p.char_end = t.u32_field(5);
  p.raw_text = t.string_field(6);
  p.ocr_confidence = t.f64_field(7);
  return p;
}

VerifyFlagsView decode_verify(const fb::Table& t) {
  VerifyFlagsView v;
  if (!t.valid()) {
    return v;
  }
  v.span_match = t.bool_field(0);
  v.anchor_match = t.bool_field(1);
  v.digit_match = t.bool_field(2);
  v.dual_ocr_consensus = t.bool_field(3);
  v.rule_ok = t.bool_field(4);
  return v;
}

FieldClaimView decode_field(const fb::Table& t) {
  FieldClaimView f;
  f.name = t.string_field(0);
  f.value_fixed = t.string_field(1);
  f.value_fixed_micro = t.i64_field(2);
  f.unit = t.string_field(3);
  uint32_t nprov = t.vector_len(4);
  for (uint32_t i = 0; i < nprov; ++i) {
    f.provenance.push_back(decode_prov(t.table_vector_at(4, i)));
  }
  f.digit_fingerprint = t.string_field(5);
  uint32_t nv = t.vector_len(6);
  for (uint32_t i = 0; i < nv; ++i) {
    f.method_votes.push_back(t.string_vector_at(6, i));
  }
  f.verify = decode_verify(t.table_field(7));
  return f;
}

#if defined(PRISMMANIFEST_HAVE_OPENSSL)
bool verify_ed25519(const std::string& message, const std::vector<uint8_t>& signature,
                    const std::string& public_key_pem) {
  BIO* bio = BIO_new_mem_buf(public_key_pem.data(), static_cast<int>(public_key_pem.size()));
  if (!bio) {
    return false;
  }
  EVP_PKEY* pkey = PEM_read_bio_PUBKEY(bio, nullptr, nullptr, nullptr);
  BIO_free(bio);
  if (!pkey) {
    return false;
  }
  EVP_MD_CTX* ctx = EVP_MD_CTX_new();
  bool ok = false;
  if (ctx && EVP_DigestVerifyInit(ctx, nullptr, nullptr, nullptr, pkey) == 1) {
    ok = EVP_DigestVerify(ctx, signature.data(), signature.size(),
                          reinterpret_cast<const unsigned char*>(message.data()), message.size()) == 1;
  }
  EVP_MD_CTX_free(ctx);
  EVP_PKEY_free(pkey);
  return ok;
}
#endif

}  // namespace

DecodedManifest decode_parameter_manifest(const uint8_t* buf, size_t size) {
  fb::Table root = fb::Table::from_root(buf, size);
  DecodedManifest m;
  m.schema_version = root.string_field(0);
  m.dag_id = root.string_field(1);
  m.dag_compatibility_hash = root.string_field(2);
  uint32_t nf = root.vector_len(3);
  for (uint32_t i = 0; i < nf; ++i) {
    m.fields.push_back(decode_field(root.table_vector_at(3, i)));
  }
  fb::Table quorum = root.table_field(4);
  if (quorum.valid()) {
    m.quorum.required_votes = quorum.u16_field(0);
    m.quorum.obtained_votes = quorum.u16_field(1);
    uint32_t nd = quorum.vector_len(2);
    for (uint32_t i = 0; i < nd; ++i) {
      m.quorum.disagreements.push_back(quorum.string_vector_at(2, i));
    }
  }
  m.gate = static_cast<GateStatus>(root.i8_field(5));
  fb::Table att = root.table_field(6);
  if (att.valid()) {
    m.attestation.algorithm = att.string_field(0);
    m.attestation.key_id = att.string_field(1);
    m.attestation.signature_base64 = att.string_field(2);
    m.attestation.signed_at_unix = att.i64_field(3);
  }
  return m;
}

std::string canonical_signing_json(const DecodedManifest& m) {
  // Keys sorted to match Python json.dumps(..., sort_keys=True, separators=(",", ":")).
  std::ostringstream o;
  o << "{";
  o << json_string("dag_compatibility_hash") << ":" << json_string(m.dag_compatibility_hash) << ",";
  o << json_string("dag_id") << ":" << json_string(m.dag_id) << ",";
  o << json_string("fields") << ":[";
  for (size_t i = 0; i < m.fields.size(); ++i) {
    const auto& f = m.fields[i];
    if (i) {
      o << ",";
    }
    o << "{";
    o << json_string("digit_fingerprint") << ":" << json_string(f.digit_fingerprint) << ",";
    o << json_string("method_votes") << ":[";
    for (size_t j = 0; j < f.method_votes.size(); ++j) {
      if (j) {
        o << ",";
      }
      o << json_string(f.method_votes[j]);
    }
    o << "],";
    o << json_string("name") << ":" << json_string(f.name) << ",";
    o << json_string("provenance") << ":[";
    for (size_t j = 0; j < f.provenance.size(); ++j) {
      const auto& p = f.provenance[j];
      if (j) {
        o << ",";
      }
      o << "{";
      o << json_string("char_end") << ":" << p.char_end << ",";
      o << json_string("char_start") << ":" << p.char_start << ",";
      o << json_string("doc_id") << ":" << json_string(p.doc_id) << ",";
      o << json_string("form_anchor") << ":" << json_string(p.form_anchor) << ",";
      o << json_string("ocr_confidence") << ":" << json_number(p.ocr_confidence) << ",";
      o << json_string("page") << ":" << p.page << ",";
      o << json_string("raw_text") << ":" << json_string(p.raw_text) << ",";
      o << json_string("tax_year") << ":" << p.tax_year;
      o << "}";
    }
    o << "],";
    o << json_string("unit") << ":" << json_string(f.unit) << ",";
    o << json_string("value_fixed") << ":" << json_string(f.value_fixed) << ",";
    o << json_string("value_fixed_micro") << ":" << f.value_fixed_micro << ",";
    o << json_string("verify") << ":{";
    o << json_string("anchor_match") << ":" << json_bool(f.verify.anchor_match) << ",";
    o << json_string("digit_match") << ":" << json_bool(f.verify.digit_match) << ",";
    o << json_string("dual_ocr_consensus") << ":" << json_bool(f.verify.dual_ocr_consensus) << ",";
    o << json_string("rule_ok") << ":" << json_bool(f.verify.rule_ok) << ",";
    o << json_string("span_match") << ":" << json_bool(f.verify.span_match);
    o << "}";
    o << "}";
  }
  o << "],";
  std::string gate_s = "REFUSE";
  if (m.gate == GateStatus::PASS) {
    gate_s = "PASS";
  } else if (m.gate == GateStatus::PASS_WITH_HUMAN) {
    gate_s = "PASS_WITH_HUMAN";
  }
  o << json_string("gate") << ":" << json_string(gate_s) << ",";
  o << json_string("quorum") << ":{";
  o << json_string("disagreements") << ":[";
  for (size_t i = 0; i < m.quorum.disagreements.size(); ++i) {
    if (i) {
      o << ",";
    }
    o << json_string(m.quorum.disagreements[i]);
  }
  o << "],";
  o << json_string("obtained_votes") << ":" << m.quorum.obtained_votes << ",";
  o << json_string("required_votes") << ":" << m.quorum.required_votes;
  o << "},";
  o << json_string("schema_version") << ":" << json_string(m.schema_version);
  o << "}";
  return o.str();
}

std::vector<uint8_t> base64_decode(const std::string& b64) {
  static const int8_t T[256] = {
      -1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,
      -1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,62,-1,-1,-1,63,52,53,54,55,56,57,58,59,60,61,-1,-1,-1,-1,-1,-1,
      -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,-1,-1,-1,-1,-1,
      -1,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,-1,-1,-1,-1,-1};
  std::vector<uint8_t> out;
  out.reserve(b64.size() * 3 / 4);
  int val = 0;
  int valb = -8;
  for (unsigned char c : b64) {
    if (c == '=' || c == '\n' || c == '\r' || c == ' ') {
      continue;
    }
    int8_t d = T[c];
    if (d < 0) {
      throw std::invalid_argument("invalid base64");
    }
    val = (val << 6) + d;
    valb += 6;
    if (valb >= 0) {
      out.push_back(static_cast<uint8_t>((val >> valb) & 0xFF));
      valb -= 8;
    }
  }
  return out;
}

GateResult enforce_group3_boundary_flatbuffer(
    const uint8_t* manifest_fb,
    size_t manifest_size,
    const std::string& public_key_pem,
    const std::string& expected_key_id,
    const std::string& expected_dag_id,
    const std::string& expected_dag_compatibility_hash,
    bool allow_pass_with_human) {
  DecodedManifest m;
  try {
    m = decode_parameter_manifest(manifest_fb, manifest_size);
  } catch (const std::exception& exc) {
    return GateResult{GateDecision::REJECT, GateStatus::REFUSE,
                      std::string("invalid FlatBuffer ParameterManifest: ") + exc.what()};
  }

  if (m.attestation.algorithm != "Ed25519") {
    return GateResult{GateDecision::REJECT, GateStatus::REFUSE, "attestation failed: unsupported algorithm"};
  }
  if (m.attestation.signature_base64.empty()) {
    return GateResult{GateDecision::REJECT, GateStatus::REFUSE, "attestation failed: missing signature"};
  }
  if (m.attestation.key_id.empty() ||
      (!expected_key_id.empty() && m.attestation.key_id != expected_key_id)) {
    return GateResult{GateDecision::REJECT, GateStatus::REFUSE, "attestation failed: unknown key_id"};
  }

  std::string message = canonical_signing_json(m);
  std::vector<uint8_t> sig;
  try {
    sig = base64_decode(m.attestation.signature_base64);
  } catch (...) {
    return GateResult{GateDecision::REJECT, GateStatus::REFUSE, "attestation failed: invalid signature_base64"};
  }

#if defined(PRISMMANIFEST_HAVE_OPENSSL)
  if (!verify_ed25519(message, sig, public_key_pem)) {
    return GateResult{GateDecision::REJECT, GateStatus::REFUSE, "attestation failed: bad Ed25519 signature"};
  }
#else
  (void)public_key_pem;
  (void)sig;
  (void)message;
  return GateResult{GateDecision::REJECT, GateStatus::REFUSE,
                    "OpenSSL not available at build time (PRISMMANIFEST_HAVE_OPENSSL undefined)"};
#endif

  if (!expected_dag_id.empty() && m.dag_id != expected_dag_id) {
    return GateResult{GateDecision::REJECT, m.gate, "dag_id mismatch"};
  }
  if (!expected_dag_compatibility_hash.empty() &&
      m.dag_compatibility_hash != expected_dag_compatibility_hash) {
    return GateResult{GateDecision::REJECT, m.gate, "dag_compatibility_hash mismatch; stale manifest rejected"};
  }

  if (m.gate == GateStatus::REFUSE) {
    return GateResult{GateDecision::REJECT, m.gate, "gate=REFUSE: Group 3 execution blocked"};
  }
  if (m.gate == GateStatus::PASS_WITH_HUMAN) {
    if (!allow_pass_with_human) {
      return GateResult{GateDecision::ACCEPT_PENDING_HUMAN, m.gate,
                        "gate=PASS_WITH_HUMAN: awaiting human review clearance"};
    }
    // C++ Phase-0: allow_pass_with_human clears pending (Python requires HMAC token).
    return GateResult{GateDecision::ACCEPT, m.gate, "gate=PASS_WITH_HUMAN: human clearance granted"};
  }
  return GateResult{GateDecision::ACCEPT, m.gate, "gate=PASS: execution allowed"};
}

}  // namespace prismmanifest
