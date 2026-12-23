"""Runtime configuration for BEACON."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


VALID_ROLES = {"viewer", "investigator", "admin"}


def _reject_duplicate_keys(pairs):
    """Reject duplicate JSON keys in operator-supplied configuration."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate API key in BEACON_API_KEYS")
        result[key] = value
    return result


@dataclass(frozen=True)
class Settings:
    database_path: Path
    media_dir: Path
    api_keys: dict[str, str]
    max_upload_bytes: int = 2 * 1024 * 1024 * 1024
    host: str = "127.0.0.1"
    port: int = 8080
    max_workers: int = 32
    request_timeout_seconds: int = 30

    @classmethod
    def from_env(cls) -> "Settings":
        raw_keys = os.environ.get("BEACON_API_KEYS", "")
        if not raw_keys:
            raise ValueError("BEACON_API_KEYS must contain a JSON object of API keys and roles")
        try:
            decoded = json.loads(raw_keys, object_pairs_hook=_reject_duplicate_keys)
        except ValueError as exc:
            raise ValueError("BEACON_API_KEYS must be valid JSON without duplicate keys") from exc
        if not isinstance(decoded, dict) or not decoded:
            raise ValueError("BEACON_API_KEYS must be a non-empty JSON object")
        keys: dict[str, str] = {}
        for token, role in decoded.items():
            if not isinstance(token, str) or len(token) < 24 or token != token.strip() or any(ord(c) < 33 or ord(c) == 127 for c in token):
                raise ValueError("Every API key must be at least 24 characters with no surrounding whitespace or control characters")
            if not isinstance(role, str) or role not in VALID_ROLES:
                raise ValueError(f"API key roles must be one of: {', '.join(sorted(VALID_ROLES))}")
            keys[token] = role

        try:
            max_upload = int(os.environ.get("BEACON_MAX_UPLOAD_BYTES", str(2 * 1024 * 1024 * 1024)))
            port = int(os.environ.get("BEACON_PORT", "8080"))
            max_workers = int(os.environ.get("BEACON_MAX_WORKERS", "32"))
            request_timeout = int(os.environ.get("BEACON_REQUEST_TIMEOUT_SECONDS", "30"))
        except ValueError as exc:
            raise ValueError("BEACON_MAX_UPLOAD_BYTES, BEACON_PORT, BEACON_MAX_WORKERS, and BEACON_REQUEST_TIMEOUT_SECONDS must be integers") from exc
        if max_upload < 1 or max_upload > 20 * 1024 * 1024 * 1024:
            raise ValueError("BEACON_MAX_UPLOAD_BYTES must be between 1 byte and 20 GiB")
        if not 1 <= port <= 65535:
            raise ValueError("BEACON_PORT must be between 1 and 65535")
        if not 1 <= max_workers <= 256:
            raise ValueError("BEACON_MAX_WORKERS must be between 1 and 256")
        if not 1 <= request_timeout <= 300:
            raise ValueError("BEACON_REQUEST_TIMEOUT_SECONDS must be between 1 and 300")

        return cls(
            database_path=Path(os.environ.get("BEACON_DATABASE", "data/beacon.sqlite3")),
            media_dir=Path(os.environ.get("BEACON_MEDIA_DIR", "data/media")),
            api_keys=keys,
            max_upload_bytes=max_upload,
            host=os.environ.get("BEACON_HOST", "127.0.0.1"),
            port=port,
            max_workers=max_workers,
            request_timeout_seconds=request_timeout,
        )

    def prepare(self) -> None:
        """Create private storage directories and reject symlinked media roots."""
        self.database_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.media_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.media_dir.is_symlink():
            raise ValueError("BEACON_MEDIA_DIR must not be a symbolic link")
        if self.database_path.is_symlink():
            raise ValueError("BEACON_DATABASE must not be a symbolic link")
        try:
            os.chmod(self.database_path.parent, 0o700)
            os.chmod(self.media_dir, 0o700)
        except OSError:
            # Windows and restricted filesystems may not support POSIX modes.
            pass
