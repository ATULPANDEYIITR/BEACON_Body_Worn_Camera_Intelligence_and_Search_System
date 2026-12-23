# BEACON
## Body-Worn Camera Intelligence and Search System

BEACON is a controlled evidence catalogue for body-worn camera recordings. It stores evidence metadata, accepts approved media uploads, verifies media against SHA-256 manifests, supports authorized search, and records access in an append-only audit chain.

> **Status: pre-production prototype.** BEACON is not a certified digital-evidence management platform. Do not use real footage, live investigations, or operational case records until the security, identity, governance, backup, and deployment controls in the security model have been independently reviewed and implemented.

## Scope and safety boundary

BEACON focuses on evidence handling and retrieval. It does not provide facial recognition, biometric identification, person re-identification, emotion inference, intent inference, or automated suspicion/risk scoring. Uploads receive a basic container-signature check and SHA-256 integrity hashing; BEACON does not decode, transcode, scan, or forensic-validate video.

## Current capabilities

- Create evidence records with case ID, camera ID, capture time, title, description, location, and tags.
- Normalize timezone-aware capture timestamps to UTC while preserving fractional seconds to microsecond precision. Existing schema-v1 databases are migrated to fixed microsecond timestamps.
- Upload MP4, WebM, or QuickTime media with configurable size limits and basic container-signature matching.
- Stream uploads to private temporary files, calculate SHA-256, and atomically seal the evidence record.
- Prevent media replacement and evidence deletion through the API.
- Search by case, camera, date range, tag, status, and text.
- Enforce viewer, investigator, and administrator roles using configured bearer API keys.
- Verify media size and SHA-256 before download or manifest export.
- Record evidence access and changes in an append-only audit table with a SHA-256 hash chain; serialized SQLite writer transactions prevent concurrent audit-chain append races.
- Bound active request threads and socket read timeouts to limit resource growth from idle or excessive connections.
- Run locally with Python or as a non-root Docker container.

## Architecture

- **HTTP API:** Python standard-library HTTP server in beacon/server.py.
- **Persistence:** SQLite metadata and audit tables in beacon/store.py.
- **Media storage:** Local filesystem, separate from the metadata database.
- **Authentication:** Static API keys mapped to viewer, investigator, or admin roles.
- **Audit:** Append-only SQL triggers plus a chained event digest.
- **Runtime:** Python 3.11 or newer. No third-party Python runtime dependencies.

See [API reference](docs/API.md), [security model](docs/SECURITY_MODEL.md), [delivery plan](PLAN.md), and [progress log](PROGRESS.md).

## Quick start: local Python

### Requirements

- Python 3.11 or newer.
- No package installation is required.

### Windows PowerShell

Generate fresh keys and start the API:

~~~powershell
$keys = @{}
$keys[[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)) -replace '[+/=]', ''] = "admin"
$keys[[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)) -replace '[+/=]', ''] = "investigator"
$keys[[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)) -replace '[+/=]', ''] = "viewer"
$env:BEACON_API_KEYS = $keys | ConvertTo-Json -Compress
$env:BEACON_DATABASE = "data/beacon.sqlite3"
$env:BEACON_MEDIA_DIR = "data/media"
python -m beacon
~~~

### Linux or macOS

~~~bash
export BEACON_API_KEYS="$(python3 -c 'import json,secrets; print(json.dumps({secrets.token_urlsafe(32): role for role in ["admin", "investigator", "viewer"]}))')"
export BEACON_DATABASE="data/beacon.sqlite3"
export BEACON_MEDIA_DIR="data/media"
python3 -m beacon
~~~

By default, the server listens only on 127.0.0.1:8080. Stop it with Ctrl+C. The database and media directories are created automatically.

## Quick start: Docker Compose

1. Copy the example environment file to .env.
2. Generate distinct random keys and replace the empty BEACON_API_KEYS value in .env with the generated line.
3. Build and start the service:

~~~powershell
Copy-Item .env.example .env
python -c "import json,secrets; print('BEACON_API_KEYS='+json.dumps({secrets.token_urlsafe(32):r for r in ['admin','investigator','viewer']}))"
# Paste the generated BEACON_API_KEYS=... line into .env using a text editor.
docker compose up --build -d
~~~

The example file intentionally contains an empty key map. BEACON will refuse to start until you configure real random keys. Do not copy known or example credentials into a deployed environment.

Check service health:

~~~powershell
curl.exe http://127.0.0.1:8080/healthz
docker compose ps
docker compose logs -f beacon
~~~

The container runs as a non-root user, has a read-only root filesystem, drops Linux capabilities, and uses a persistent named volume for its database and media. The host port is bound to 127.0.0.1 by default. No public network exposure is configured.

Stop the container with:

~~~powershell
docker compose down
~~~

The named data volume is retained when the service is stopped. Do not use volume-removal commands unless you deliberately intend to delete stored records and media.

## API examples

Replace the example token with a configured investigator key.

Create an evidence record:

~~~bash
curl -X POST http://127.0.0.1:8080/api/v1/evidence \
  -H "Authorization: Bearer YOUR_INVESTIGATOR_KEY" \
  -H "Content-Type: application/json" \
  --data '{"case_id":"CASE-2026-001","camera_id":"CAM-014","recorded_at":"2026-12-22T14:05:00+05:30","title":"Incident overview","tags":["incident","scene"]}'
~~~

Search:

~~~bash
curl "http://127.0.0.1:8080/api/v1/evidence?case_id=CASE-2026-001&limit=20" \
  -H "Authorization: Bearer YOUR_VIEWER_KEY"
~~~

Upload media using the returned evidence ID:

~~~bash
curl -X PUT "http://127.0.0.1:8080/api/v1/evidence/YOUR_EVIDENCE_ID/media" \
  -H "Authorization: Bearer YOUR_INVESTIGATOR_KEY" \
  -H "Content-Type: video/mp4" \
  --data-binary @sample.mp4
~~~

Download the sealed media or request its integrity manifest:

~~~bash
curl -o evidence.mp4 "http://127.0.0.1:8080/api/v1/evidence/YOUR_EVIDENCE_ID/media" \
  -H "Authorization: Bearer YOUR_VIEWER_KEY"

curl "http://127.0.0.1:8080/api/v1/evidence/YOUR_EVIDENCE_ID/manifest" \
  -H "Authorization: Bearer YOUR_VIEWER_KEY"
~~~

Full endpoint details, permissions, query filters, limits, and error responses are in [docs/API.md](docs/API.md).

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| BEACON_API_KEYS | Required | JSON object mapping unique API keys to viewer, investigator, or admin |
| BEACON_HOST | 127.0.0.1 | Bind address. Use 0.0.0.0 only behind a controlled container/network boundary |
| BEACON_PORT | 8080 | API listening port |
| BEACON_DATABASE | data/beacon.sqlite3 | SQLite database path |
| BEACON_MEDIA_DIR | data/media | Private media directory |
| BEACON_MAX_UPLOAD_BYTES | 2147483648 | Maximum upload size, from 1 byte to 20 GiB |
| BEACON_MAX_WORKERS | 32 | Maximum simultaneous request threads, from 1 to 256. Excess connections are closed. |
| BEACON_REQUEST_TIMEOUT_SECONDS | 30 | Socket read timeout, from 1 to 300 seconds. |

Generate distinct random API keys:

~~~bash
python -c "import json,secrets; print(json.dumps({secrets.token_urlsafe(32):role for role in ['admin','investigator','viewer']}))"
~~~

Set the resulting JSON as BEACON_API_KEYS. Never commit .env or real credentials. Rotate keys through your environment configuration and restart the service; there is no built-in key rotation workflow.

## Roles

| Role | Permissions |
|---|---|
| viewer | Search, view evidence, download sealed media, export manifests |
| investigator | Viewer permissions plus create evidence, upload media, and update mutable metadata |
| admin | Audit event access and audit-chain verification |

The audit actor fingerprint identifies a configured API key, not an individual human operator. Do not treat it as personal attribution.

## Tests and development

Run the standard-library unit and HTTP integration tests:

~~~bash
python -m compileall -q beacon tests main.py
python -m unittest discover -s tests -v
~~~

The 22-test suite covers evidence creation, validation, microsecond timestamp preservation and schema migration, search, role enforcement, media ingestion and signature matching, integrity verification, tampering detection, upload cleanup, concurrent audit-chain writes, worker configuration, duplicate query parameters, and duplicate JSON keys.

GitHub Actions runs the suite on Python 3.11, 3.12, and 3.13, builds the C++17 compatibility sample, and builds the Docker image.

## Data management

The SQLite database and original media are stored separately under the configured paths. The Compose deployment uses the persistent volume named beacon-data. Establish encrypted backups and a tested restore process before operational use. Stop BEACON before making a filesystem-level copy of its SQLite database and media directory so that database and media snapshots remain consistent.

Evidence deletion and media replacement are disabled through the API. Retention, legal hold, disclosure approval, and authorized disposal must be governed by organisational policy and are not automated by this prototype.

## Security and deployment limitations

- The application speaks plain HTTP. Remote access requires a trusted TLS reverse proxy and network access controls.
- Static API keys do not provide SSO, MFA, named-user identity, device posture, or automated rotation.
- SQLite and stored media are not encrypted by the application.
- The audit hash chain is not a tamper-proof external ledger. A privileged database attacker can rewrite the database and recompute the chain.
- Initial media container signatures are checked against the declared content type, but video codecs and full container structures are not decoded, scanned, or forensically validated.
- The request worker count and socket timeout are bounded, but this does not replace rate limiting or an upstream reverse proxy.
- No malware scanning, retention automation, immutable object storage, distributed deployment, or disaster-recovery orchestration is included.
- The embedded Python HTTP server is suitable for controlled development and evaluation, not direct public production exposure.

Read [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md) before deploying. A SHA-256 digest and application audit log do not independently establish legal chain of custody or admissibility.

## Troubleshooting

- **BEACON_API_KEYS error:** Provide a valid JSON object with at least one key, a key length of 24 characters or more, and a supported role.
- **Address already in use:** Change BEACON_PORT and restart the service.
- **401 Unauthorized:** Check the bearer token and ensure it exactly matches a configured key.
- **403 Forbidden:** Use a key with the investigator or admin role required by the endpoint.
- **413 Upload too large:** Increase BEACON_MAX_UPLOAD_BYTES only after reviewing storage capacity and operational policy.
- **415 Unsupported media type:** Use video/mp4, video/webm, or video/quicktime and ensure the file begins with the matching container signature.
- **500 Integrity error:** Treat this as an evidence integrity incident. Preserve the database and media files for investigation; do not overwrite or re-upload the sealed object.
- **Docker cannot start:** Confirm .env exists and Docker Compose is available. Inspect docker compose logs beacon.

## License

No license has been added. All rights remain with their respective rights holders.
