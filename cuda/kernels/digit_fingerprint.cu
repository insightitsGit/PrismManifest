// PrismManifest Phase 3 — BLAKE3 digit-fingerprint search kernel (experimental)
// Build with: nvcc -O3 -shared -Xcompiler -fPIC digit_fingerprint.cu -o libprismmanifest_cuda.so
//
// Parity invariant: must match prismmanifest.cuda.verify_core.verify_gate_host decisions.

#include <cstdint>
#include <cuda_runtime.h>

static constexpr int64_t kImmaterialMicro = 1000LL * 1000000LL;
static constexpr double kOcrFloor = 0.98;

extern "C" __global__ void prismmanifest_field_gate_kernel(
    const int64_t* __restrict__ disagreement_micro,
    const double* __restrict__ ocr_confidence,
    const uint8_t* __restrict__ span_grounded,
    const uint8_t* __restrict__ anchors_verified,
    const uint8_t* __restrict__ plausibility_ok,
    const int64_t* __restrict__ evidence_micro,
    const uint64_t* __restrict__ evidence_fp_prefix,
    const int64_t* __restrict__ query_micro,
    const uint64_t* __restrict__ query_fp_prefix,
    int32_t* __restrict__ hits,
    int8_t* __restrict__ field_gates,
    int n_fields,
    int n_evidence) {
  int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i >= n_fields) return;

  int hit = 0;
  int digit_ok = 0;
  for (int j = 0; j < n_evidence; ++j) {
    if (evidence_fp_prefix[j] == query_fp_prefix[i]) {
      ++hit;
      if (evidence_micro[j] == query_micro[i]) digit_ok = 1;
    }
  }
  hits[i] = hit;

  if (!span_grounded[i] || !plausibility_ok[i] || !digit_ok) {
    field_gates[i] = 0;  // REFUSE
    return;
  }
  if (disagreement_micro[i] > kImmaterialMicro) {
    field_gates[i] = 0;
    return;
  }
  if (disagreement_micro[i] > 0 || ocr_confidence[i] < kOcrFloor || !anchors_verified[i]) {
    field_gates[i] = 1;  // PASS_WITH_HUMAN
    return;
  }
  field_gates[i] = 2;  // PASS
}
