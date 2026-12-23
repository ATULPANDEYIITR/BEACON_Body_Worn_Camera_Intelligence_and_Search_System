"""Dependency-free HTTP API for the BEACON evidence catalogue."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .config import Settings
from .store import (
    BeaconError,
    audit_events,
    audit_status,
    create_evidence,
    evidence_manifest,
    get_evidence,
    initialize_database,
    media_access,
    search_evidence,
    update_evidence,
    upload_media,
)

EVIDENCE_PATH = re.compile(r"^/api/v1/evidence/([0-9a-f]{32})(?:/(media|manifest))?$")
MAX_JSON_BYTES = 64 * 1024
ROLE_LEVEL = {"viewer": 1, "investigator": 2, "admin": 3}


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """Bound active request threads to limit connection-driven resource growth."""

    request_queue_size = 64
    daemon_threads = True

    def __init__(self, server_address, request_handler, *, max_workers: int):
        self._worker_slots = BoundedSemaphore(max_workers)
        super().__init__(server_address, request_handler)

    def process_request(self, request, client_address):
        if not self._worker_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._worker_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._worker_slots.release()


def _reject_constant(value: str):
    raise ValueError(f"Invalid JSON constant: {value}")


def _reject_duplicate_keys(pairs):
    """Reject ambiguous JSON objects instead of silently keeping the last value."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _query_parameters(raw_query: str, allowed: set[str]) -> dict[str, str]:
    try:
        parsed = parse_qs(raw_query, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise BeaconError(400, "invalid_query_string", "The query string is malformed") from exc
    unknown = sorted(set(parsed) - allowed)
    if unknown:
        raise BeaconError(400, "unknown_query_parameters", f"Unsupported query parameters: {', '.join(unknown)}")
    repeated = sorted(key for key, values in parsed.items() if len(values) != 1)
    if repeated:
        raise BeaconError(400, "duplicate_query_parameter", f"Query parameters must appear once: {', '.join(repeated)}")
    blank = sorted(key for key, values in parsed.items() if not values[0].strip())
    if blank:
        raise BeaconError(400, "empty_query_parameter", f"Query parameters cannot be empty: {', '.join(blank)}")
    return {key: values[0] for key, values in parsed.items()}


class BeaconHandler(BaseHTTPRequestHandler):
    server_version = "BEACON"
    sys_version = ""

    @property
    def settings(self) -> Settings:
        return self.server.settings  # type: ignore[attr-defined]

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(self.settings.request_timeout_seconds)

    def log_message(self, format: str, *args) -> None:
        # Avoid writing request paths, case identifiers, query strings, or credentials to logs.
        return

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._security_headers()
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")

    def _error(self, error: BeaconError) -> None:
        self.close_connection = True
        self._send_json(error.status, {"error": {"code": error.code, "message": error.message}})

    def _authenticate(self, minimum_role: str = "viewer") -> str:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise BeaconError(401, "unauthorized", "A Bearer API key is required")
        supplied = header[7:].strip()
        matched_role = None
        matched_token = None
        import hmac
        try:
            supplied_bytes = supplied.encode("utf-8")
        except UnicodeEncodeError:
            raise BeaconError(401, "unauthorized", "The supplied API key is not valid")
        for token, role in self.settings.api_keys.items():
            if hmac.compare_digest(supplied_bytes, token.encode("utf-8")):
                matched_role, matched_token = role, token
        if matched_role is None:
            raise BeaconError(401, "unauthorized", "The supplied API key is not valid")
        if ROLE_LEVEL[matched_role] < ROLE_LEVEL[minimum_role]:
            raise BeaconError(403, "forbidden", "This API key does not have permission for the requested operation")
        return hashlib.sha256(matched_token.encode("utf-8")).hexdigest()[:32]

    def _json_body(self) -> dict:
        if self.headers.get("Transfer-Encoding"):
            raise BeaconError(415, "unsupported_transfer_encoding", "Transfer-Encoding is not supported")
        content_encoding = self.headers.get("Content-Encoding", "identity").strip().lower()
        if content_encoding not in {"", "identity"}:
            raise BeaconError(415, "unsupported_content_encoding", "Compressed request bodies are not supported")
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise BeaconError(415, "unsupported_media_type", "Content-Type must be application/json")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError as exc:
            raise BeaconError(411, "length_required", "A valid Content-Length is required") from exc
        if length <= 0 or length > MAX_JSON_BYTES:
            raise BeaconError(413, "invalid_json_size", "JSON request bodies must be between 1 byte and 64 KiB")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise BeaconError(400, "incomplete_request", "The request body is incomplete")
        try:
            decoded = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant,
                                  object_pairs_hook=_reject_duplicate_keys)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise BeaconError(400, "invalid_json", "The request body must contain valid UTF-8 JSON") from exc
        if not isinstance(decoded, dict):
            raise BeaconError(400, "invalid_json", "The request body must be a JSON object")
        return decoded

    def _dispatch(self, method: str) -> None:
        try:
            parsed = urlsplit(self.path)
            path = parsed.path
            if method == "GET" and path == "/healthz":
                self._send_json(200, {"status": "ok", "service": "BEACON", "version": __version__})
                return

            if method == "GET" and path == "/api/v1/evidence":
                actor = self._authenticate("viewer")
                allowed = {"case_id", "camera_id", "q", "tag", "from", "to", "status", "limit", "offset"}
                filters = _query_parameters(parsed.query, allowed)
                self._send_json(200, search_evidence(self.settings, filters, actor))
                return

            if method == "GET" and path == "/api/v1/audit/verify":
                actor = self._authenticate("admin")
                self._send_json(200, audit_status(self.settings, actor))
                return

            if method == "GET" and path == "/api/v1/audit":
                actor = self._authenticate("admin")
                query = _query_parameters(parsed.query, {"evidence_id"})
                evidence_id = query.get("evidence_id")
                if evidence_id is not None and not re.fullmatch(r"[0-9a-f]{32}", evidence_id):
                    raise BeaconError(400, "invalid_evidence_id", "evidence_id must be a BEACON evidence identifier")
                self._send_json(200, {"items": audit_events(self.settings, evidence_id, actor)})
                return

            match = EVIDENCE_PATH.fullmatch(path)
            if match:
                evidence_id, action = match.groups()
                if method == "GET" and action is None:
                    actor = self._authenticate("viewer")
                    result = get_evidence(self.settings, evidence_id, actor)
                    if result is None:
                        raise BeaconError(404, "not_found", "Evidence record not found")
                    self._send_json(200, result)
                    return
                if method == "GET" and action == "manifest":
                    actor = self._authenticate("viewer")
                    result = evidence_manifest(self.settings, evidence_id, actor)
                    if result is None:
                        raise BeaconError(404, "not_found", "Evidence record not found")
                    self._send_json(200, result)
                    return
                if method == "GET" and action == "media":
                    actor = self._authenticate("viewer")
                    result = media_access(self.settings, evidence_id, actor)
                    if result is None:
                        raise BeaconError(404, "not_found", "Evidence record not found")
                    media_stream, metadata = result
                    self.send_response(200)
                    self.send_header("Content-Type", metadata["media_type"])
                    self.send_header("Content-Length", str(metadata["media_size"]))
                    self.send_header("Content-Disposition", "attachment; filename=\"evidence-media\"")
                    self._security_headers()
                    self.end_headers()
                    with media_stream:
                        while chunk := media_stream.read(1024 * 1024):
                            self.wfile.write(chunk)
                    return
                if method == "PATCH" and action is None:
                    actor = self._authenticate("investigator")
                    result = update_evidence(self.settings, evidence_id, self._json_body(), actor)
                    if result is None:
                        raise BeaconError(404, "not_found", "Evidence record not found")
                    self._send_json(200, result)
                    return
                if method == "PUT" and action == "media":
                    actor = self._authenticate("investigator")
                    if self.headers.get("Transfer-Encoding"):
                        raise BeaconError(415, "unsupported_transfer_encoding", "Transfer-Encoding is not supported")
                    content_encoding = self.headers.get("Content-Encoding", "identity").strip().lower()
                    if content_encoding not in {"", "identity"}:
                        raise BeaconError(415, "unsupported_content_encoding", "Compressed request bodies are not supported")
                    try:
                        length = int(self.headers.get("Content-Length", ""))
                    except ValueError as exc:
                        raise BeaconError(411, "length_required", "A valid Content-Length is required") from exc
                    if length <= 0:
                        raise BeaconError(400, "invalid_content_length", "A positive Content-Length is required")
                    result = upload_media(self.settings, evidence_id, self.headers.get("Content-Type", ""), length,
                                          self.rfile, actor)
                    self._send_json(201, result)
                    return

            if method == "POST" and path == "/api/v1/evidence":
                actor = self._authenticate("investigator")
                self._send_json(201, create_evidence(self.settings, self._json_body(), actor))
                return

            raise BeaconError(404, "not_found", "The requested endpoint does not exist")
        except BeaconError as exc:
            self._error(exc)
        except (BrokenPipeError, ConnectionResetError):
            return
        except TimeoutError:
            self.close_connection = True
            return
        except Exception:
            self.close_connection = True
            print("BEACON request failed; details withheld from client", file=sys.stderr)
            self._send_json(500, {"error": {"code": "internal_error", "message": "The request could not be completed"}})

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._send_json(405, {"error": {"code": "method_not_allowed", "message": "Evidence deletion is disabled to preserve the audit trail"}})

    def do_OPTIONS(self) -> None:
        self._send_json(405, {"error": {"code": "method_not_allowed", "message": "CORS preflight is not enabled; use the same origin or a trusted proxy"}})

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self.close_connection = True
        self._send_json(code, {"error": {"code": "http_error", "message": message or "The request could not be processed"}})


def create_server(settings: Settings) -> BoundedThreadingHTTPServer:
    initialize_database(settings)
    server = BoundedThreadingHTTPServer(
        (settings.host, settings.port), BeaconHandler, max_workers=settings.max_workers
    )
    server.settings = settings  # type: ignore[attr-defined]
    return server


def main() -> None:
    try:
        settings = Settings.from_env()
        server = create_server(settings)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"BEACON configuration/startup error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    print(f"BEACON {__version__} listening on http://{settings.host}:{settings.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping BEACON")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
