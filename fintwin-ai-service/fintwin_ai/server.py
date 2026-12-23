"""Standard-library HTTP service exposing FinTwin's local tool-calling agent."""

from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from .data import Transaction, transactions_from_mappings
from .router import answer_question

MAX_BODY_BYTES = 2 * 1024 * 1024


class FinTwinAIServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], default_transactions: list[Transaction]):
        self.default_transactions = list(default_transactions)
        super().__init__(server_address, FinTwinAIRequestHandler)


class FinTwinAIRequestHandler(BaseHTTPRequestHandler):
    server: FinTwinAIServer
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        # Quiet by default; uvicorn-style access logs are not needed for a tiny service.
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path == "/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "fintwin-ai-service",
                    "mode": "local-tool-calling",
                    "default_transaction_count": len(self.server.default_transactions),
                },
            )
            return
        if path == "/":
            self._send_json(
                200,
                {
                    "service": "fintwin-ai-service",
                    "mode": "local-tool-calling",
                    "endpoints": {
                        "GET /health": "service health",
                        "POST /ask": "body: {question, transactions?, overview?}",
                    },
                },
            )
            return
        self._send_json(404, {"error": "not_found"})

    def _read_request_body(self) -> bytes:
        transfer_encoding = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in transfer_encoding:
            chunks = bytearray()
            while True:
                size_line = self.rfile.readline(65536)
                if not size_line:
                    raise ValueError("malformed_chunked_body")
                size_text = size_line.split(b";", 1)[0].strip()
                try:
                    size = int(size_text, 16)
                except ValueError as exc:
                    raise ValueError("malformed_chunked_body") from exc
                if size < 0:
                    raise ValueError("malformed_chunked_body")
                if size == 0:
                    # Consume optional trailer headers up to the terminating blank line.
                    while True:
                        trailer = self.rfile.readline(65536)
                        if trailer in (b"\r\n", b"\n", b""):
                            break
                    break
                if len(chunks) + size > MAX_BODY_BYTES:
                    raise OverflowError("body_too_large")
                chunk = self.rfile.read(size)
                if len(chunk) != size:
                    raise ValueError("malformed_chunked_body")
                chunks.extend(chunk)
                # Consume the CRLF that terminates each chunk.
                self.rfile.readline(65536)
            return bytes(chunks)

        content_length_header = self.headers.get("Content-Length", "0")
        try:
            content_length = int(content_length_header)
        except ValueError as exc:
            raise ValueError("invalid_content_length") from exc
        if content_length <= 0:
            raise ValueError("invalid_body_size")
        if content_length > MAX_BODY_BYTES:
            raise OverflowError("body_too_large")
        raw_body = self.rfile.read(content_length)
        if len(raw_body) != content_length:
            raise ValueError("incomplete_body")
        return raw_body

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path != "/ask":
            self._send_json(404, {"error": "not_found"})
            return

        started = time.perf_counter()
        try:
            raw_body = self._read_request_body()
        except OverflowError:
            self._send_json(400, {"error": "invalid_body_size"})
            return
        except ValueError as exc:
            error = "invalid_content_length" if str(exc) == "invalid_content_length" else "invalid_body"
            if str(exc) == "invalid_body_size":
                error = "invalid_body_size"
            self._send_json(400, {"error": error})
            return

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "invalid_json"})
            return

        if not isinstance(payload, dict):
            self._send_json(400, {"error": "body_must_be_object"})
            return
        question = payload.get("question")
        if not isinstance(question, str) or not question.strip():
            self._send_json(400, {"error": "question_required"})
            return

        transaction_rows = payload.get("transactions")
        if transaction_rows is None:
            transactions = self.server.default_transactions
        elif isinstance(transaction_rows, list):
            try:
                transactions = transactions_from_mappings(transaction_rows)
            except (TypeError, ValueError) as exc:
                self._send_json(400, {"error": "invalid_transactions", "detail": str(exc)})
                return
        else:
            self._send_json(400, {"error": "transactions_must_be_a_list"})
            return

        try:
            result = answer_question(question, transactions)
        except Exception as exc:  # keep errors JSON and debuggable
            self._send_json(500, {"error": "processing_error", "detail": str(exc)})
            return

        elapsed_ms = (time.perf_counter() - started) * 1000.0
        result.update(
            {
                "latency_ms": round(elapsed_ms, 3),
                "usage": {
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "cost_usd": 0.0,
                    "cost_basis": "local deterministic tool-calling; no paid LLM calls",
                },
                "transaction_count": len(transactions),
            }
        )
        self._send_json(200, result)


def create_server(
    host: str,
    port: int,
    default_transactions: list[Transaction],
) -> FinTwinAIServer:
    return FinTwinAIServer((host, int(port)), default_transactions)
