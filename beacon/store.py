"""SQLite persistence, evidence operations, and tamper-evident audit events."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Any

from .config import Settings

SCHEMA_VERSION = 2
ZERO_HASH = "0" * 64
MEDIA_TYPES = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
}
ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
TAG_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,31}$")


class BeaconError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def connect(settings: Settings) -> sqlite3.Connection:
    conn = sqlite3.connect(settings.database_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def database(settings: Settings, *, immediate: bool = True):
    """Open a transaction; serialize writers that append to the global audit chain."""
    conn = connect(settings)
    try:
        if immediate:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database(settings: Settings) -> None:
    settings.prepare()
    with database(settings, immediate=False) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        current = conn.execute("PRAGMA user_version").fetchone()[0]
        if current not in (0, 1, SCHEMA_VERSION):
            raise RuntimeError(f"Database schema {current} is not supported by this version")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS evidence (
                id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                camera_id TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                location TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK (status IN ('pending', 'available')),
                media_sha256 TEXT,
                media_size INTEGER,
                media_type TEXT,
                media_path TEXT,
                uploaded_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK ((status = 'pending' AND media_sha256 IS NULL AND media_path IS NULL)
                    OR (status = 'available' AND media_sha256 IS NOT NULL AND media_path IS NOT NULL))
            );
            CREATE TABLE IF NOT EXISTS evidence_tags (
                evidence_id TEXT NOT NULL REFERENCES evidence(id) ON DELETE RESTRICT,
                tag TEXT NOT NULL,
                PRIMARY KEY (evidence_id, tag)
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                happened_at TEXT NOT NULL,
                event_type TEXT NOT NULL,
                evidence_id TEXT,
                actor_fingerprint TEXT NOT NULL,
                details_json TEXT NOT NULL,
                previous_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL UNIQUE
            );
            CREATE INDEX IF NOT EXISTS idx_evidence_case ON evidence(case_id);
            CREATE INDEX IF NOT EXISTS idx_evidence_camera ON evidence(camera_id);
            CREATE INDEX IF NOT EXISTS idx_evidence_recorded ON evidence(recorded_at DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_evidence ON audit_log(evidence_id, id);
            CREATE TRIGGER IF NOT EXISTS audit_log_no_update
            BEFORE UPDATE ON audit_log BEGIN
                SELECT RAISE(ABORT, 'audit log is append-only');
            END;
            CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
            BEFORE DELETE ON audit_log BEGIN
                SELECT RAISE(ABORT, 'audit log is append-only');
            END;
            """
        )
        # Schema v2 uses fixed microsecond precision so ISO-8601 text order is chronological.
        if current < 2:
            legacy_rows = conn.execute("SELECT id, recorded_at FROM evidence").fetchall()
            for legacy in legacy_rows:
                normalized = canonical_timestamp(legacy["recorded_at"])
                conn.execute("UPDATE evidence SET recorded_at = ? WHERE id = ?",
                             (normalized, legacy["id"]))
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    try:
        os.chmod(settings.database_path, 0o600)
    except OSError:
        pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def canonical_timestamp(value: Any, field: str = "recorded_at") -> str:
    if not isinstance(value, str) or not value.strip():
        raise BeaconError(400, "invalid_timestamp", f"{field} must be an ISO 8601 timestamp with a timezone")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise BeaconError(400, "invalid_timestamp", f"{field} must be a valid ISO 8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise BeaconError(400, "timezone_required", f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _clean_text(value: Any, field: str, maximum: int, *, required: bool = False) -> str:
    if not isinstance(value, str):
        raise BeaconError(400, "invalid_field", f"{field} must be a string")
    value = value.strip()
    if required and not value:
        raise BeaconError(400, "required_field", f"{field} is required")
    if len(value) > maximum:
        raise BeaconError(400, "field_too_long", f"{field} must be at most {maximum} characters")
    if any(ord(char) < 32 and char not in "\t\n\r" for char in value):
        raise BeaconError(400, "invalid_field", f"{field} contains unsupported control characters")
    return value


def _identifier(value: Any, field: str) -> str:
    cleaned = _clean_text(value, field, 64, required=True)
    if not IDENTIFIER_PATTERN.fullmatch(cleaned):
        raise BeaconError(400, "invalid_identifier", f"{field} may contain letters, numbers, dot, underscore, and hyphen")
    return cleaned


def _tags(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 20:
        raise BeaconError(400, "invalid_tags", "tags must be a list containing at most 20 strings")
    result: set[str] = set()
    for item in value:
        tag = _clean_text(item, "tag", 32, required=True)
        if not TAG_PATTERN.fullmatch(tag):
            raise BeaconError(400, "invalid_tag", "tags may contain letters, numbers, spaces, dot, underscore, and hyphen")
        result.add(tag.lower())
    return sorted(result)


def append_audit(
    conn: sqlite3.Connection,
    event_type: str,
    evidence_id: str | None,
    actor_fingerprint: str,
    details: dict[str, Any],
) -> dict[str, Any]:
    previous = conn.execute("SELECT event_hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    previous_hash = previous[0] if previous else ZERO_HASH
    payload = {
        "happened_at": utc_now(),
        "event_type": event_type,
        "evidence_id": evidence_id,
        "actor_fingerprint": actor_fingerprint,
        "details": details,
        "previous_hash": previous_hash,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    event_hash = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    cursor = conn.execute(
        """INSERT INTO audit_log
        (happened_at, event_type, evidence_id, actor_fingerprint, details_json, previous_hash, event_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (payload["happened_at"], event_type, evidence_id, actor_fingerprint,
         json.dumps(details, sort_keys=True, separators=(",", ":")), previous_hash, event_hash),
    )
    return {"id": cursor.lastrowid, **payload, "event_hash": event_hash}


def _row_to_evidence(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item.pop("media_path", None)
    item["tags"] = [r[0] for r in conn.execute(
        "SELECT tag FROM evidence_tags WHERE evidence_id = ? ORDER BY tag", (row["id"],)
    )]
    return item


def create_evidence(settings: Settings, payload: Any, actor: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise BeaconError(400, "invalid_json", "The request body must be a JSON object")
    allowed = {"case_id", "camera_id", "recorded_at", "title", "description", "location", "tags"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise BeaconError(400, "unknown_fields", f"Unsupported fields: {', '.join(unknown)}")
    case_id = _identifier(payload.get("case_id"), "case_id")
    camera_id = _identifier(payload.get("camera_id"), "camera_id")
    recorded_at = canonical_timestamp(payload.get("recorded_at"))
    title = _clean_text(payload.get("title", ""), "title", 160)
    description = _clean_text(payload.get("description", ""), "description", 2000)
    location = _clean_text(payload.get("location", ""), "location", 256)
    tags = _tags(payload.get("tags", []))
    evidence_id = uuid.uuid4().hex
    now = utc_now()
    with database(settings) as conn:
        conn.execute(
            """INSERT INTO evidence
            (id, case_id, camera_id, recorded_at, title, description, location, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
            (evidence_id, case_id, camera_id, recorded_at, title, description, location, now, now),
        )
        conn.executemany("INSERT INTO evidence_tags (evidence_id, tag) VALUES (?, ?)",
                         [(evidence_id, tag) for tag in tags])
        append_audit(conn, "evidence.created", evidence_id, actor,
                     {"case_id": case_id, "camera_id": camera_id, "status": "pending"})
        row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        return _row_to_evidence(conn, row)


def get_evidence(settings: Settings, evidence_id: str, actor: str) -> dict[str, Any] | None:
    with database(settings) as conn:
        row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        if row is None:
            return None
        append_audit(conn, "evidence.viewed", evidence_id, actor, {})
        return _row_to_evidence(conn, row)


def search_evidence(settings: Settings, filters: dict[str, str], actor: str) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    for key in ("case_id", "camera_id"):
        if filters.get(key):
            clauses.append(f"{key} = ?")
            params.append(_identifier(filters[key], key))
    if filters.get("q"):
        query = _clean_text(filters["q"], "q", 128, required=True).lower()
        pattern = f"%{query}%"
        clauses.append("(lower(id) LIKE ? OR lower(case_id) LIKE ? OR lower(camera_id) LIKE ? OR lower(title) LIKE ? OR lower(description) LIKE ? OR lower(location) LIKE ?)")
        params.extend([pattern] * 6)
    if filters.get("tag"):
        tag = _clean_text(filters["tag"], "tag", 32, required=True).lower()
        clauses.append("EXISTS (SELECT 1 FROM evidence_tags t WHERE t.evidence_id = evidence.id AND t.tag = ?)")
        params.append(tag)
    start_time = canonical_timestamp(filters["from"], "from") if filters.get("from") else None
    end_time = canonical_timestamp(filters["to"], "to") if filters.get("to") else None
    if start_time and end_time and start_time > end_time:
        raise BeaconError(400, "invalid_date_range", "from must be earlier than or equal to to")
    if start_time:
        clauses.append("recorded_at >= ?")
        params.append(start_time)
    if end_time:
        clauses.append("recorded_at <= ?")
        params.append(end_time)
    if filters.get("status"):
        status = filters["status"]
        if status not in {"pending", "available"}:
            raise BeaconError(400, "invalid_status", "status must be pending or available")
        clauses.append("status = ?")
        params.append(status)
    try:
        limit = int(filters.get("limit", "50"))
        offset = int(filters.get("offset", "0"))
    except ValueError as exc:
        raise BeaconError(400, "invalid_pagination", "limit and offset must be integers") from exc
    if not 1 <= limit <= 100 or not 0 <= offset <= 1_000_000:
        raise BeaconError(400, "invalid_pagination", "limit must be 1-100 and offset must be 0-1000000")
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with database(settings) as conn:
        total = conn.execute("SELECT COUNT(*) FROM evidence" + where, params).fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM evidence" + where + " ORDER BY recorded_at DESC, created_at DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        items = [_row_to_evidence(conn, row) for row in rows]
        append_audit(conn, "evidence.searched", None, actor,
                     {"filter_fields": sorted(k for k in filters if filters[k]), "result_count": total})
        return {"items": items, "total": total, "limit": limit, "offset": offset}


def update_evidence(settings: Settings, evidence_id: str, payload: Any, actor: str) -> dict[str, Any] | None:
    if not isinstance(payload, dict) or not payload:
        raise BeaconError(400, "invalid_json", "The request body must be a non-empty JSON object")
    allowed = {"title", "description", "location", "tags"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise BeaconError(400, "immutable_or_unknown_fields", f"Only title, description, location, and tags may be updated; rejected: {', '.join(unknown)}")
    values: dict[str, Any] = {}
    for key, maximum in (("title", 160), ("description", 2000), ("location", 256)):
        if key in payload:
            values[key] = _clean_text(payload[key], key, maximum)
    tags = _tags(payload["tags"]) if "tags" in payload else None
    with database(settings) as conn:
        row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        if row is None:
            return None
        if values:
            assignments = ", ".join(f"{key} = ?" for key in values)
            conn.execute(f"UPDATE evidence SET {assignments}, updated_at = ? WHERE id = ?",
                         [*values.values(), utc_now(), evidence_id])
        if tags is not None:
            conn.execute("DELETE FROM evidence_tags WHERE evidence_id = ?", (evidence_id,))
            conn.executemany("INSERT INTO evidence_tags (evidence_id, tag) VALUES (?, ?)",
                             [(evidence_id, tag) for tag in tags])
        append_audit(conn, "evidence.metadata_updated", evidence_id, actor,
                     {"changed_fields": sorted(payload)})
        updated = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        return _row_to_evidence(conn, updated)


def _validate_media_signature(content_type: str, prefix: bytes) -> None:
    """Reject obvious media-type mismatches without pretending to decode video."""
    if content_type == "video/webm":
        valid = prefix.startswith(b"\\x1a\\x45\\xdf\\xa3") and b"webm" in prefix[:128]
    elif content_type == "video/quicktime":
        valid = len(prefix) >= 12 and prefix[4:8] == b"ftyp" and prefix[8:12] == b"qt  "
    else:  # video/mp4
        valid = len(prefix) >= 12 and prefix[4:8] == b"ftyp" and prefix[8:12] != b"qt  "
    if not valid:
        raise BeaconError(415, "media_signature_mismatch",
                          "The uploaded bytes do not match the declared video container type")


def upload_media(
    settings: Settings,
    evidence_id: str,
    content_type: str,
    content_length: int,
    stream: BinaryIO,
    actor: str,
) -> dict[str, Any]:
    extension = MEDIA_TYPES.get(content_type.lower().split(";", 1)[0].strip())
    if extension is None:
        raise BeaconError(415, "unsupported_media_type", f"Content-Type must be one of: {', '.join(MEDIA_TYPES)}")
    if not isinstance(content_length, int) or content_length <= 0:
        raise BeaconError(400, "invalid_content_length", "A positive Content-Length is required")
    if content_length > settings.max_upload_bytes:
        raise BeaconError(413, "upload_too_large", "The media upload exceeds BEACON_MAX_UPLOAD_BYTES")
    with database(settings, immediate=False) as conn:
        existing = conn.execute("SELECT status FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
    if existing is None:
        raise BeaconError(404, "not_found", "Evidence record not found")
    if existing["status"] != "pending":
        raise BeaconError(409, "media_already_attached", "Media cannot be replaced after evidence is sealed")

    descriptor, temporary_name = tempfile.mkstemp(prefix=".beacon-upload-", dir=settings.media_dir)
    digest = hashlib.sha256()
    prefix = bytearray()
    written = 0
    try:
        try:
            os.fchmod(descriptor, 0o600)
        except OSError:
            pass
        with os.fdopen(descriptor, "wb") as output:
            while written < content_length:
                chunk = stream.read(min(1024 * 1024, content_length - written))
                if not chunk:
                    raise BeaconError(400, "incomplete_upload", "The request body ended before Content-Length bytes were received")
                output.write(chunk)
                digest.update(chunk)
                if len(prefix) < 128:
                    prefix.extend(chunk[:128 - len(prefix)])
                written += len(chunk)
            _validate_media_signature(content_type.lower().split(";", 1)[0].strip(), bytes(prefix))
            output.flush()
            os.fsync(output.fileno())
        media_hash = digest.hexdigest()
        final_name = f"{evidence_id}{extension}"
        final_path = settings.media_dir / final_name
        installed = False
        try:
            with database(settings) as conn:
                current = conn.execute("SELECT status FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
                if current is None:
                    raise BeaconError(404, "not_found", "Evidence record not found")
                if current["status"] != "pending":
                    raise BeaconError(409, "media_already_attached", "Media cannot be replaced after evidence is sealed")
                os.replace(temporary_name, final_path)
                installed = True
                conn.execute(
                    """UPDATE evidence SET status = 'available', media_sha256 = ?, media_size = ?,
                    media_type = ?, media_path = ?, uploaded_at = ?, updated_at = ? WHERE id = ?""",
                    (media_hash, written, content_type.lower().split(";", 1)[0].strip(), final_name,
                     utc_now(), utc_now(), evidence_id),
                )
                append_audit(conn, "evidence.media_ingested", evidence_id, actor,
                             {"sha256": media_hash, "size_bytes": written,
                              "content_type": content_type.lower().split(";", 1)[0].strip()})
                row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
                result = _row_to_evidence(conn, row)
            return result
        except Exception:
            if installed:
                final_path.unlink(missing_ok=True)
            raise
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _open_verified_media(settings: Settings, row: sqlite3.Row):
    evidence_id = row["id"]
    stored_name = row["media_path"]
    if not stored_name or Path(stored_name).name != stored_name or not stored_name.startswith(evidence_id + "."):
        raise BeaconError(500, "media_missing", "The stored media reference is invalid")
    path = settings.media_dir / stored_name
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        media = os.fdopen(descriptor, "rb")
    except OSError as exc:
        raise BeaconError(500, "media_missing", "The stored media object is unavailable") from exc
    try:
        if not stat.S_ISREG(os.fstat(media.fileno()).st_mode):
            raise BeaconError(500, "media_missing", "The stored media object is not a regular file")
        digest = hashlib.sha256()
        actual_size = 0
        while chunk := media.read(1024 * 1024):
            digest.update(chunk)
            actual_size += len(chunk)
        if actual_size != row["media_size"] or digest.hexdigest() != row["media_sha256"]:
            raise BeaconError(500, "integrity_check_failed", "The stored media does not match its sealed integrity hash")
        media.seek(0)
        return media
    except Exception:
        media.close()
        raise


def media_access(settings: Settings, evidence_id: str, actor: str):
    with database(settings) as conn:
        row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        if row is None:
            return None
        if row["status"] != "available":
            raise BeaconError(409, "media_not_available", "Media has not been ingested for this record")
        media = _open_verified_media(settings, row)
        try:
            append_audit(conn, "evidence.media_accessed", evidence_id, actor, {})
            return media, {"media_type": row["media_type"], "media_size": row["media_size"],
                           "media_sha256": row["media_sha256"]}
        except Exception:
            media.close()
            raise


def evidence_manifest(settings: Settings, evidence_id: str, actor: str) -> dict[str, Any] | None:
    with database(settings) as conn:
        row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        if row is None:
            return None
        if row["status"] == "available":
            with _open_verified_media(settings, row):
                pass
        append_audit(conn, "evidence.manifest_exported", evidence_id, actor, {})
        record = _row_to_evidence(conn, row)
        events = [dict(event) for event in conn.execute(
            "SELECT * FROM audit_log WHERE evidence_id = ? ORDER BY id", (evidence_id,)
        ).fetchall()]
        valid, event_count = verify_audit_chain(conn)
        return {"format": "BEACON-EVIDENCE-MANIFEST-1", "evidence": record,
                "audit_events": events, "audit_chain_valid": valid, "audit_event_count": event_count}


def verify_audit_chain(conn: sqlite3.Connection) -> tuple[bool, int]:
    previous_hash = ZERO_HASH
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    for row in rows:
        try:
            details = json.loads(row["details_json"])
        except (TypeError, json.JSONDecodeError):
            return False, len(rows)
        payload = {
            "happened_at": row["happened_at"],
            "event_type": row["event_type"],
            "evidence_id": row["evidence_id"],
            "actor_fingerprint": row["actor_fingerprint"],
            "details": details,
            "previous_hash": previous_hash,
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        calculated = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        if row["previous_hash"] != previous_hash or row["event_hash"] != calculated:
            return False, len(rows)
        previous_hash = row["event_hash"]
    return True, len(rows)


def audit_events(settings: Settings, evidence_id: str | None, actor: str) -> list[dict[str, Any]]:
    with database(settings) as conn:
        append_audit(conn, "audit.events_viewed", evidence_id, actor, {})
        if evidence_id:
            rows = conn.execute("SELECT * FROM audit_log WHERE evidence_id = ? ORDER BY id", (evidence_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 500").fetchall()
        return [dict(row) for row in rows]


def audit_status(settings: Settings, actor: str) -> dict[str, Any]:
    with database(settings) as conn:
        append_audit(conn, "audit.chain_verified", None, actor, {})
        valid, count = verify_audit_chain(conn)
        return {"valid": valid, "event_count": count}
