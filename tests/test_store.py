import hashlib
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from beacon.config import Settings
from beacon.store import (
    BeaconError,
    append_audit,
    audit_status,
    create_evidence,
    evidence_manifest,
    media_access,
    search_evidence,
    update_evidence,
    upload_media,
    initialize_database,
    database,
)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.settings = Settings(root / "db.sqlite3", root / "media", {"a" * 32: "admin"})
        initialize_database(self.settings)
        self.payload = {
            "case_id": "CASE-2026-001",
            "camera_id": "CAM-014",
            "recorded_at": "2026-12-22T14:05:00+05:30",
            "title": "Street interview",
            "description": "Officer statement and scene overview",
            "location": "Sector 10",
            "tags": ["Interview", "scene", "Scene"],
        }

    def tearDown(self):
        self.temp.cleanup()

    def create(self):
        return create_evidence(self.settings, self.payload, "actor-fingerprint")

    def test_create_normalizes_timestamp_and_tags(self):
        item = self.create()
        self.assertEqual(item["recorded_at"], "2026-12-22T08:35:00.000000Z")
        self.assertEqual(item["tags"], ["interview", "scene"])
        self.assertEqual(item["status"], "pending")
        self.assertNotIn("media_path", item)

    def test_preserves_fractional_capture_timestamp(self):
        payload = dict(self.payload, recorded_at="2026-12-22T14:05:00.123456+05:30")
        item = create_evidence(self.settings, payload, "actor")
        self.assertEqual(item["recorded_at"], "2026-12-22T08:35:00.123456Z")

    def test_schema_v1_timestamp_migration_is_safe(self):
        item = self.create()
        with database(self.settings) as conn:
            conn.execute("UPDATE evidence SET recorded_at = ? WHERE id = ?",
                         ("2026-12-22T08:35:00Z", item["id"]))
            conn.execute("PRAGMA user_version = 1")
        initialize_database(self.settings)
        with database(self.settings) as conn:
            row = conn.execute("SELECT recorded_at FROM evidence WHERE id = ?", (item["id"],)).fetchone()
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        self.assertEqual(row["recorded_at"], "2026-12-22T08:35:00.000000Z")
        self.assertEqual(version, 2)

    def test_concurrent_audit_writers_keep_a_valid_chain(self):
        def write_event(index):
            with database(self.settings) as conn:
                append_audit(conn, "test.concurrent", None, f"actor-{index}", {"sequence": index})

        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(write_event, range(30)))
        status = audit_status(self.settings, "admin-fingerprint")
        self.assertTrue(status["valid"])
        self.assertGreaterEqual(status["event_count"], 31)

    def test_rejects_declared_video_type_that_does_not_match_bytes(self):
        item = self.create()
        body = b"not actually a webm file"
        with self.assertRaises(BeaconError) as caught:
            upload_media(self.settings, item["id"], "video/webm", len(body), BytesIO(body), "actor")
        self.assertEqual(caught.exception.code, "media_signature_mismatch")
        self.assertEqual(list(self.settings.media_dir.iterdir()), [])

    def test_rejects_timestamp_without_timezone(self):
        payload = dict(self.payload, recorded_at="2026-12-22T14:05:00")
        with self.assertRaises(BeaconError) as caught:
            create_evidence(self.settings, payload, "actor")
        self.assertEqual(caught.exception.code, "timezone_required")

    def test_rejects_unknown_and_invalid_identifiers(self):
        with self.assertRaises(BeaconError):
            create_evidence(self.settings, dict(self.payload, file_path="/etc/passwd"), "actor")
        with self.assertRaises(BeaconError):
            create_evidence(self.settings, dict(self.payload, case_id="../private"), "actor")
        with self.assertRaises(BeaconError) as caught:
            search_evidence(self.settings, {"from": "2026-12-25T00:00:00Z", "to": "2026-12-20T00:00:00Z"}, "actor")
        self.assertEqual(caught.exception.code, "invalid_date_range")

    def test_search_and_metadata_update(self):
        item = self.create()
        result = search_evidence(self.settings, {"case_id": "CASE-2026-001", "tag": "scene"}, "actor")
        self.assertEqual(result["total"], 1)
        injection = search_evidence(self.settings, {"q": "%' OR 1=1 --"}, "actor")
        self.assertEqual(injection["total"], 0)
        updated = update_evidence(self.settings, item["id"], {"description": "Updated notes", "tags": ["reviewed"]}, "actor")
        self.assertEqual(updated["description"], "Updated notes")
        self.assertEqual(updated["tags"], ["reviewed"])
        with self.assertRaises(BeaconError):
            update_evidence(self.settings, item["id"], {"case_id": "CASE-OTHER"}, "actor")

    def test_upload_hash_manifest_and_no_replacement(self):
        item = self.create()
        body = b"\x00\x00\x00\x14ftypisom\x00\x00\x00\x00BEACON test video bytes\x00\x01"
        sealed = upload_media(self.settings, item["id"], "video/mp4", len(body), BytesIO(body), "actor")
        self.assertEqual(sealed["status"], "available")
        self.assertEqual(sealed["media_sha256"], hashlib.sha256(body).hexdigest())
        path, info = media_access(self.settings, item["id"], "actor")
        with path:
            self.assertEqual(path.read(), body)
        self.assertEqual(info["media_size"], len(body))
        with self.assertRaises(BeaconError) as caught:
            upload_media(self.settings, item["id"], "video/mp4", len(body), BytesIO(body), "actor")
        self.assertEqual(caught.exception.code, "media_already_attached")
        manifest = evidence_manifest(self.settings, item["id"], "actor")
        self.assertTrue(manifest["audit_chain_valid"])
        self.assertGreaterEqual(manifest["audit_event_count"], 4)

    def test_rejects_media_type_and_detects_tampering(self):
        item = self.create()
        with self.assertRaises(BeaconError):
            upload_media(self.settings, item["id"], "application/octet-stream", 4, BytesIO(b"data"), "actor")
        body = b"\x1a\x45\xdf\xa3\x00\x00\x00\x00\x42\x82\x84webm"
        upload_media(self.settings, item["id"], "video/webm", len(body), BytesIO(body), "actor")
        path = next(self.settings.media_dir.glob("*.webm"))
        path.write_bytes(b"tampered")
        with self.assertRaises(BeaconError) as caught:
            media_access(self.settings, item["id"], "actor")
        self.assertEqual(caught.exception.code, "integrity_check_failed")
        with self.assertRaises(BeaconError) as manifest_error:
            evidence_manifest(self.settings, item["id"], "actor")
        self.assertEqual(manifest_error.exception.code, "integrity_check_failed")

    def test_rejects_incomplete_upload_and_cleans_temporary_file(self):
        item = self.create()
        with self.assertRaises(BeaconError) as caught:
            upload_media(self.settings, item["id"], "video/mp4", 8, BytesIO(b"short"), "actor")
        self.assertEqual(caught.exception.code, "incomplete_upload")
        self.assertEqual(list(self.settings.media_dir.iterdir()), [])

    def test_audit_chain_verifies_and_is_append_only(self):
        self.create()
        status = audit_status(self.settings, "admin-fingerprint")
        self.assertTrue(status["valid"])
        import sqlite3
        with database(self.settings) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE audit_log SET event_type = 'changed' WHERE id = 1")


if __name__ == "__main__":
    unittest.main()
