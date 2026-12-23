# BEACON API reference

Base URL: http://127.0.0.1:8080 by default. Except /healthz, every endpoint requires Authorization: Bearer API_KEY.

## Evidence record

The server creates the evidence ID. Clients cannot choose IDs or submit storage paths, media hashes, upload status, or filesystem names.

~~~json
{
  "case_id": "CASE-2026-001",
  "camera_id": "CAM-014",
  "recorded_at": "2026-12-22T14:05:00+05:30",
  "title": "Incident overview",
  "description": "Optional narrative metadata",
  "location": "Optional location",
  "tags": ["incident", "scene"]
}
~~~

A successful creation returns HTTP 201 and a record with a 32-character lowercase hexadecimal id and status pending. Timestamps are normalised to UTC and stored at fixed microsecond precision. Existing schema-v1 timestamps are migrated to that format to preserve chronological string ordering. The following fields cannot be changed after creation: case_id, camera_id, and recorded_at.

## Routes and permissions

| Method | Path | Minimum role | Success |
|---|---|---|---|
| GET | /healthz | None | 200 |
| POST | /api/v1/evidence | investigator | 201 |
| GET | /api/v1/evidence | viewer | 200 |
| GET | /api/v1/evidence/{id} | viewer | 200 |
| PUT | /api/v1/evidence/{id}/media | investigator | 201 |
| GET | /api/v1/evidence/{id}/media | viewer | 200 media bytes |
| PATCH | /api/v1/evidence/{id} | investigator | 200 |
| GET | /api/v1/evidence/{id}/manifest | viewer | 200 |
| GET | /api/v1/audit | admin | 200 |
| GET | /api/v1/audit?evidence_id={id} | admin | 200 |
| GET | /api/v1/audit/verify | admin | 200 |

Unknown endpoints return 404. DELETE is explicitly disabled and returns 405. CORS is not enabled.

## Search parameters

| Parameter | Meaning | Validation |
|---|---|---|
| case_id | Exact case identifier | Identifier format, maximum 64 characters |
| camera_id | Exact camera identifier | Identifier format, maximum 64 characters |
| q | Text query | Maximum 128 characters |
| tag | Exact tag | Maximum 32 characters |
| from | Earliest capture time | ISO 8601 with timezone |
| to | Latest capture time | ISO 8601 with timezone, not before from |
| status | Ingestion state | pending or available |
| limit | Page size | Integer 1-100; default 50 |
| offset | Page offset | Integer 0-1,000,000; default 0 |

Search values are passed as SQL parameters. Text search covers the record ID, case ID, camera ID, title, description, and location. Results are ordered by capture time descending. Unknown, blank, malformed, and repeated query parameters are rejected.

## Media ingestion contract

PUT /api/v1/evidence/{id}/media accepts a raw request body. Supply Content-Length and one exact media content type: video/mp4, video/webm, or video/quicktime. Chunked transfer encoding and compressed request bodies are not supported. The configured maximum applies before the file is written. The server streams the body in bounded chunks, checks for premature EOF, verifies the initial MP4/WebM/QuickTime container signature against the declared type, calculates SHA-256, writes a private temporary file, then atomically finalises the media object and seals the record. Signature checks reject obvious mismatches; they do not parse codecs, validate the complete container, scan for malware, or provide forensic validation.

## Error response

All application errors have this shape:

~~~json
{
  "error": {
    "code": "invalid_timestamp",
    "message": "recorded_at must be a valid ISO 8601 timestamp"
  }
}
~~~

Common statuses are 400 (validation), 401 (missing/invalid key), 403 (role restriction), 404 (missing route or evidence), 409 (evidence state conflict), 411 (missing content length), 413 (size limit), 415 (unsupported media type or encoding), and 500 (internal or integrity failure). Detailed exception data and secrets are not returned to API clients.
