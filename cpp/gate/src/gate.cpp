#include "prismmanifest/gate.hpp"

#include <sstream>

#if defined(PRISMMANIFEST_HAVE_OPENSSL)
#include <openssl/evp.h>
#include <openssl/pem.h>
#endif

namespace prismmanifest {

constexpr int64_t kImmaterialDisagreementMicro = 1000LL * 1000000LL;
constexpr double kOcrFloor = 0.98;

GateStatus decide_gate_status(
    int64_t disagreement_micro,
    double ocr_confidence,
    bool span_grounded,
    bool anchors_verified,
    bool plausibility_ok) {
  if (!span_grounded || !plausibility_ok) {
    return GateStatus::REFUSE;
  }
  if (disagreement_micro > kImmaterialDisagreementMicro) {
    return GateStatus::REFUSE;
  }
  if (disagreement_micro > 0 || ocr_confidence < kOcrFloor || !anchors_verified) {
    return GateStatus::PASS_WITH_HUMAN;
  }
  return GateStatus::PASS;
}

#if defined(PRISMMANIFEST_HAVE_OPENSSL)

static bool verify_ed25519(
    const std::string& message,
    const std::string& signature,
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
    ok = EVP_DigestVerify(
             ctx,
             reinterpret_cast<const unsigned char*>(signature.data()),
             signature.size(),
             reinterpret_cast<const unsigned char*>(message.data()),
             message.size()) == 1;
  }
  EVP_MD_CTX_free(ctx);
  EVP_PKEY_free(pkey);
  return ok;
}

GateResult enforce_group3_boundary_openssl(
    const std::string& canonical_signing_utf8,
    const std::string& signature_raw,
    const std::string& public_key_pem,
    GateStatus gate_status,
    bool allow_pass_with_human) {
  if (!verify_ed25519(canonical_signing_utf8, signature_raw, public_key_pem)) {
    return GateResult{GateDecision::REJECT, GateStatus::REFUSE, "attestation failed: bad Ed25519 signature"};
  }
  if (gate_status == GateStatus::REFUSE) {
    return GateResult{GateDecision::REJECT, gate_status, "gate=REFUSE: Group 3 execution blocked"};
  }
  if (gate_status == GateStatus::PASS_WITH_HUMAN) {
    if (!allow_pass_with_human) {
      return GateResult{
          GateDecision::ACCEPT_PENDING_HUMAN,
          gate_status,
          "gate=PASS_WITH_HUMAN: awaiting human review clearance"};
    }
    return GateResult{GateDecision::ACCEPT, gate_status, "gate=PASS_WITH_HUMAN: human clearance granted"};
  }
  return GateResult{GateDecision::ACCEPT, gate_status, "gate=PASS: execution allowed"};
}

#else

GateResult enforce_group3_boundary_openssl(
    const std::string&,
    const std::string&,
    const std::string&,
    GateStatus,
    bool) {
  return GateResult{
      GateDecision::REJECT,
      GateStatus::REFUSE,
      "OpenSSL not available at build time (PRISMMANIFEST_HAVE_OPENSSL undefined)"};
}

#endif

}  // namespace prismmanifest
