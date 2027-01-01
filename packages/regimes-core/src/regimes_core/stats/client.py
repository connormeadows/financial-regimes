from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import grpc
import httpx
from dotenv import load_dotenv
from google.protobuf import (
    descriptor_pb2,
    descriptor_pool,
    json_format,
    message_factory,
)
from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc


class StatsClientError(RuntimeError):
    """Raised when the local stats-as-a-service gRPC call fails."""


def _find_repo_dotenv() -> Path | None:
    for parent in [Path.cwd(), *Path(__file__).resolve().parents]:
        candidate = parent / ".env"
        if candidate.is_file():
            return candidate
    return None


def _normalize_bearer(raw: str | None) -> str | None:
    if not raw:
        return None
    token = raw.strip().removeprefix("Bearer ").removeprefix("bearer ").strip()
    return token or None


class StatsClient:
    """Dynamic gRPC reflection client for the local Rust stats-as-a-service."""

    def __init__(
        self,
        grpc_addr: str | None = None,
        token: str | None = None,
        health_url: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        dotenv_path = _find_repo_dotenv()
        if dotenv_path is not None:
            load_dotenv(dotenv_path, override=False)

        self.grpc_addr = grpc_addr or os.environ.get("REGIMES_STATS_GRPC_ADDR", "127.0.0.1:50051")
        self.health_url = health_url or os.environ.get(
            "REGIMES_STATS_HEALTH_URL", "http://127.0.0.1:3000/healthz"
        )
        self._token = _normalize_bearer(token or os.environ.get("REGIMES_STATS_GRPC_TOKEN"))
        self.timeout = timeout
        self._channel: grpc.Channel | None = None
        self._pool: descriptor_pool.DescriptorPool | None = None
        self._services: list[str] = []

    @property
    def _metadata(self) -> list[tuple[str, str]]:
        if not self._token:
            return []
        return [("authorization", f"Bearer {self._token}")]

    def _get_channel(self) -> grpc.Channel:
        if self._channel is None:
            self._channel = grpc.insecure_channel(self.grpc_addr)
        return self._channel

    def close(self) -> None:
        if self._channel is not None:
            self._channel.close()
            self._channel = None

    def _ensure_reflected(self) -> descriptor_pool.DescriptorPool:
        if self._pool is not None:
            return self._pool

        channel = self._get_channel()
        stub = reflection_pb2_grpc.ServerReflectionStub(channel)
        try:
            list_req = reflection_pb2.ServerReflectionRequest(list_services="")
            services = [
                svc.name
                for resp in stub.ServerReflectionInfo(
                    iter([list_req]), metadata=self._metadata, timeout=self.timeout
                )
                for svc in resp.list_services_response.service
                if "reflection" not in svc.name
            ]
        except grpc.RpcError as exc:
            raise StatsClientError(
                f"gRPC reflection failed at {self.grpc_addr}: {exc.code().name} ({exc.details()})"
            ) from None

        pool = descriptor_pool.DescriptorPool()
        added_files: set[str] = set()

        def _add_file(fd_proto: descriptor_pb2.FileDescriptorProto) -> None:
            if fd_proto.name in added_files:
                return
            for dep in fd_proto.dependency:
                if dep not in added_files:
                    dep_req = reflection_pb2.ServerReflectionRequest(file_by_filename=dep)
                    for resp in stub.ServerReflectionInfo(
                        iter([dep_req]), metadata=self._metadata, timeout=self.timeout
                    ):
                        for raw in resp.file_descriptor_response.file_descriptor_proto:
                            dep_fd = descriptor_pb2.FileDescriptorProto()
                            dep_fd.ParseFromString(raw)
                            _add_file(dep_fd)
            pool.Add(fd_proto)
            added_files.add(fd_proto.name)

        for svc in services:
            req = reflection_pb2.ServerReflectionRequest(file_containing_symbol=svc)
            for resp in stub.ServerReflectionInfo(
                iter([req]), metadata=self._metadata, timeout=self.timeout
            ):
                for raw in resp.file_descriptor_response.file_descriptor_proto:
                    fd = descriptor_pb2.FileDescriptorProto()
                    fd.ParseFromString(raw)
                    _add_file(fd)

        self._services = sorted(services)
        self._pool = pool
        return pool

    def list_methods(self) -> list[dict[str, Any]]:
        """List all unary/streaming RPCs discovered via gRPC Server Reflection."""
        pool = self._ensure_reflected()
        out: list[dict[str, Any]] = []
        for svc_name in self._services:
            svc_desc = pool.FindServiceByName(svc_name)
            for m in svc_desc.methods:
                out.append(
                    {
                        "service": svc_name,
                        "method": m.name,
                        "input_type": m.input_type.full_name,
                        "output_type": m.output_type.full_name,
                        "client_streaming": m.client_streaming,
                        "server_streaming": m.server_streaming,
                    }
                )
        return out

    def call_unary(
        self, service: str, method: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Invoke any unary RPC on the reflected gRPC server using JSON-compatible dicts."""
        pool = self._ensure_reflected()
        try:
            svc_desc = pool.FindServiceByName(service)
            method_desc = svc_desc.FindMethodByName(method)
        except KeyError as exc:
            raise StatsClientError(f"Unknown RPC {service}/{method}: {exc}") from None

        if method_desc.client_streaming or method_desc.server_streaming:
            raise StatsClientError(
                f"RPC {service}/{method} is streaming; call_unary only supports unary RPCs."
            )

        req_cls = message_factory.GetMessageClass(method_desc.input_type)
        resp_cls = message_factory.GetMessageClass(method_desc.output_type)
        req_msg = json_format.ParseDict(payload or {}, req_cls())

        rpc_path = f"/{service}/{method}"
        caller = self._get_channel().unary_unary(
            rpc_path,
            request_serializer=req_msg.SerializeToString,
            response_deserializer=resp_cls.FromString,
        )
        try:
            resp_msg = caller(req_msg, metadata=self._metadata, timeout=self.timeout)
        except grpc.RpcError as exc:
            raise StatsClientError(
                f"gRPC {rpc_path} failed: {exc.code().name} ({exc.details()})"
            ) from None

        return json_format.MessageToDict(
            resp_msg, preserving_proto_field_name=True, always_print_fields_with_no_presence=False
        )

    def health(self) -> dict[str, Any]:
        """Check HTTP health (if available) and gRPC Capabilities."""
        http_status: dict[str, Any] = {"url": self.health_url, "ok": False}
        try:
            r = httpx.get(self.health_url, timeout=3.0)
            http_status["status_code"] = r.status_code
            http_status["ok"] = r.is_success
        except httpx.HTTPError as exc:
            http_status["error"] = str(exc)

        grpc_status: dict[str, Any] = {
            "addr": self.grpc_addr,
            "token_configured": self._token is not None,
            "ok": False,
        }
        try:
            caps = self.call_unary("stats.v1.Capabilities", "GetCapabilities", {})
            grpc_status["ok"] = True
            grpc_status["services"] = self._services
            grpc_status["capabilities"] = caps
        except StatsClientError as exc:
            grpc_status["error"] = str(exc)

        return {"http": http_status, "grpc": grpc_status}

    @staticmethod
    def build_inline_data(
        columns: list[str], rows: int, values: list[float]
    ) -> dict[str, Any]:
        """Construct a stats.v1.DataInput payload from a row-major float matrix."""
        return {
            "inline": {
                "schema": {
                    "coordinates": [
                        {"measure": "CONTINUOUS", "name": col} for col in columns
                    ]
                },
                "batch": {
                    "offset": 0,
                    "dense": {
                        "rows": rows,
                        "dimensions": len(columns),
                        "values": values,
                    },
                },
            }
        }

    def profile_matrix(
        self, columns: list[str], rows: int, values: list[float]
    ) -> dict[str, Any]:
        """Run stats.v1.Distributions/Profile on a row-major float matrix."""
        payload = self.build_inline_data(columns, rows, values)
        return self.call_unary("stats.v1.Distributions", "Profile", payload)

    def fit_distribution(
        self,
        columns: list[str],
        rows: int,
        values: list[float],
        *,
        family: str = "AUTO",
    ) -> dict[str, Any]:
        """Run stats.v1.Distributions/Fit on a row-major float matrix."""
        payload = {
            "data": self.build_inline_data(columns, rows, values),
            "family": family,
        }
        return self.call_unary("stats.v1.Distributions", "Fit", payload)
