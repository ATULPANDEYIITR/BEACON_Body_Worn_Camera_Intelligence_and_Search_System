import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from beacon.config import Settings
from beacon.server import create_server

ADMIN = "admin-test-token-000000000000000000"
INVESTIGATOR = "investigator-test-token-0000000000"
VIEWER = "viewer-test-token-000000000000000"


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        settings = Settings(root / "db.sqlite3", root / "media",
                            {ADMIN: "admin", INVESTIGATOR: "investigator", VIEWER: "viewer"},
                            host="127.0.0.1", port=0)
        self.server = create_server(settings)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.temp.cleanup()

    def request(self, method, path, token=None, body=None, content_type="application/json"):
        data = body
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if data is not None:
            headers["Content-Type"] = content_type
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers, exc.read()

    def test_health_and_auth(self):
        status, _, body = self.request("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ok")
        status, _, _ = self.request("GET", "/api/v1/evidence")
        self.assertEqual(status, 401)

    def test_end_to_end_record_upload_search_and_access_control(self):
        payload = {
            "case_id": "CASE-2026-002",
            "camera_id": "CAM-002",
            "recorded_at": "2026-12-22T10:00:00Z",
            "title": "Incident overview",
            "tags": ["incident"],
        }
        status, _, body = self.request("POST", "/api/v1/evidence", INVESTIGATOR,
                                       json.dumps(payload).encode())
        self.assertEqual(status, 201, body)
        evidence_id = json.loads(body)["id"]

        status, _, body = self.request("PUT", f"/api/v1/evidence/{evidence_id}/media", INVESTIGATOR,
                                       b"\x00\x00\x00\x14ftypisom\x00\x00\x00\x00test-mp4-bytes", "video/mp4")
        self.assertEqual(status, 201, body)
        self.assertEqual(json.loads(body)["status"], "available")

        status, _, body = self.request("GET", "/api/v1/evidence?case_id=CASE-2026-002", VIEWER)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["total"], 1)

        status, headers, body = self.request("GET", f"/api/v1/evidence/{evidence_id}/media", VIEWER)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "video/mp4")
        self.assertEqual(body, b"\x00\x00\x00\x14ftypisom\x00\x00\x00\x00test-mp4-bytes")

        status, _, body = self.request("POST", "/api/v1/evidence", VIEWER,
                                       json.dumps(payload).encode())
        self.assertEqual(status, 403)

        status, _, body = self.request("GET", "/api/v1/audit/verify", ADMIN)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["valid"])

        status, _, body = self.request("DELETE", f"/api/v1/evidence/{evidence_id}", ADMIN)
        self.assertEqual(status, 405)

    def test_validation_returns_json_error(self):
        status, _, body = self.request("POST", "/api/v1/evidence", INVESTIGATOR, b"{invalid")
        self.assertEqual(status, 400)
        self.assertIn("invalid_json", json.loads(body)["error"]["code"])

    def test_duplicate_query_parameters_are_rejected(self):
        status, _, body = self.request(
            "GET", "/api/v1/evidence?case_id=CASE-ONE&case_id=CASE-TWO", VIEWER
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "duplicate_query_parameter")

    def test_duplicate_json_keys_are_rejected(self):
        body = (b'{"case_id":"CASE-ONE","case_id":"CASE-TWO",'
                b'"camera_id":"CAM-001","recorded_at":"2026-12-22T10:00:00Z"}')
        status, _, response = self.request("POST", "/api/v1/evidence", INVESTIGATOR, body)
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(response)["error"]["code"], "invalid_json")


if __name__ == "__main__":
    unittest.main()
