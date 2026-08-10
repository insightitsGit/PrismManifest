/**
 * C ABI for in-process Group 3 FlatBuffer enforce (ctypes / FFI).
 *
 * Decision codes match CLI exit codes:
 *   0 = ACCEPT
 *   2 = ACCEPT_PENDING_HUMAN
 *   1 = REJECT / error
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef _WIN32
#ifdef PRISMMANIFEST_C_EXPORTS
#define PRISMMANIFEST_C_API __declspec(dllexport)
#else
#define PRISMMANIFEST_C_API __declspec(dllimport)
#endif
#else
#define PRISMMANIFEST_C_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

/** Enforce Group 3 boundary on ParameterManifest FlatBuffer bytes. */
PRISMMANIFEST_C_API int prismmanifest_enforce_fb(
    const uint8_t* manifest_fb,
    size_t manifest_size,
    const char* public_key_pem,
    const char* expected_key_id,
    const char* expected_dag_id,
    int allow_pass_with_human,
    char* message_out,
    size_t message_cap);

/**
 * SHA-256 of C++ canonical_signing_json (attestation excluded).
 * Returns 0 on success, 1 on decode/error. Writes 32 bytes to out_hash32.
 */
PRISMMANIFEST_C_API int prismmanifest_canonical_signing_sha256(
    const uint8_t* manifest_fb,
    size_t manifest_size,
    uint8_t out_hash32[32]);

/** Library version string (static). */
PRISMMANIFEST_C_API const char* prismmanifest_c_version(void);

#ifdef __cplusplus
}
#endif
