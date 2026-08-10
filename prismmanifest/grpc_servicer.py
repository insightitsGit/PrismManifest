"""gRPC Group3Gate servicer — Python reference implementation of the binary boundary."""

from __future__ import annotations

import json
from concurrent import futures

import grpc
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from prismmanifest.attestation import KeyRing
from prismmanifest.gate import GateDecision, GateError, enforce_group3_boundary
from prismmanifest.integrations import demo_capital_gains_dag
from prismmanifest.pb2 import prismmanifest_gate_pb2, prismmanifest_gate_pb2_grpc


class Group3GateServicer(prismmanifest_gate_pb2_grpc.Group3GateServicer):
    def __init__(
        self,
        public_keys: dict[str, Ed25519PublicKey] | KeyRing,
        *,
        allow_pass_with_human: bool = False,
        expected_dag_compatibility_hash: str | None = None,
    ) -> None:
        self._public_keys = public_keys
        self._allow_pass_with_human = allow_pass_with_human
        self._expected_hash = expected_dag_compatibility_hash

    def VerifyManifest(self, request, context):  # noqa: N802
        try:
            result = enforce_group3_boundary(
                request.manifest_flatbuffer,
                public_keys=self._public_keys,
                expected_dag_id=request.expected_dag_id or None,
                expected_dag_compatibility_hash=self._expected_hash,
                allow_pass_with_human=self._allow_pass_with_human,
            )
        except GateError as exc:
            return prismmanifest_gate_pb2.VerifyManifestResponse(
                valid=False,
                gate_status="REFUSE",
                message=str(exc),
                key_id="",
            )
        valid = result.decision is not GateDecision.REJECT
        return prismmanifest_gate_pb2.VerifyManifestResponse(
            valid=valid,
            gate_status=result.gate_status.value,
            message=result.message,
            key_id=result.manifest.attestation.key_id,
        )

    def ExecuteDag(self, request, context):  # noqa: N802
        try:
            result = enforce_group3_boundary(
                request.manifest_flatbuffer,
                public_keys=self._public_keys,
                expected_dag_id=request.expected_dag_id or None,
                expected_dag_compatibility_hash=self._expected_hash,
                allow_pass_with_human=self._allow_pass_with_human,
            )
        except GateError as exc:
            return prismmanifest_gate_pb2.ExecuteDagResponse(
                accepted=False,
                gate_status="REFUSE",
                message=str(exc),
                result_receipt=b"",
            )
        if result.decision is not GateDecision.ACCEPT:
            return prismmanifest_gate_pb2.ExecuteDagResponse(
                accepted=False,
                gate_status=result.gate_status.value,
                message=result.message,
                result_receipt=b"",
            )
        receipt = demo_capital_gains_dag(result.manifest)
        return prismmanifest_gate_pb2.ExecuteDagResponse(
            accepted=True,
            gate_status=result.gate_status.value,
            message=result.message,
            result_receipt=json.dumps(receipt).encode("utf-8"),
        )


def serve(
    keyring: KeyRing,
    *,
    bind: str = "[::]:50051",
    allow_pass_with_human: bool = False,
) -> None:
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=8))
    prismmanifest_gate_pb2_grpc.add_Group3GateServicer_to_server(
        Group3GateServicer(keyring, allow_pass_with_human=allow_pass_with_human),
        server,
    )
    server.add_insecure_port(bind)
    server.start()
    print(f"PrismManifest Group3Gate listening on {bind}")
    server.wait_for_termination()
