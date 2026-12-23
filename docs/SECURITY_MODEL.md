# Security model and operational controls

## Intended deployment

BEACON is a single-host evidence catalogue for a controlled environment. The default listener binds to 127.0.0.1. Remote access should be provided only through an organisation-managed TLS reverse proxy, an approved network boundary, and authenticated operator workstations. The embedded http.server implementation is intentionally dependency-free and is not a replacement for a hardened production web server or identity provider.

## Data handled

Evidence metadata may contain case references, camera identifiers, capture times, scene descriptions, and locations. The media directory contains the original uploaded video bytes. Treat both as sensitive operational records. Do not use real footage in development or CI.

## Implemented controls

- Bearer API keys with viewer, investigator, and admin roles.
- Minimum 24-character configured keys; no default key is generated or accepted.
- Token values are not written to application audit records or request logs. Audit records use a truncated SHA-256 key fingerprint.
- Request body and upload size limits; strict metadata field validation; allowlisted media content types; initial container-signature checks; bounded upload chunks.
- Parameterised SQL queries and bounded search pagination.
- Strict JSON/query input handling, including duplicate-key and duplicate-parameter rejection.
- Server-generated evidence identifiers and storage filenames; no client-controlled filesystem paths or original filenames.
- Private data directories and best-effort restrictive POSIX file permissions; media upload through a temporary file and atomic finalisation.
- Media byte-count and SHA-256 verification before download and manifest export; media opened without following symlinks where the platform supports O_NOFOLLOW.
- Append-only audit table triggers and a SHA-256 hash chain over audit events. SQLite write transactions are serialized so concurrent audit appenders cannot race on the previous hash.
- Security response headers, no browser CORS allowance, no-store caching, generic internal errors, configurable socket timeouts, and a bounded request-worker pool.
- Evidence deletion and replacement of sealed media are disabled through the HTTP API.

## Important limitations

1. Authentication uses static shared API keys. There is no SSO, MFA, enterprise identity provider, per-user identity, device posture, or automatic key rotation/revocation. An actor fingerprint identifies a configured key, not a person.
2. The application speaks plain HTTP. Use TLS termination at a trusted proxy and prevent direct external access to the application port.
3. SQLite and media are not encrypted by BEACON. Use encrypted storage volumes and encrypted, access-controlled backups.
4. The hash chain detects accidental or unsophisticated changes when verified against a previously trusted digest. A privileged attacker with write access to the database can alter the full database and recompute the chain. The application does not sign records or anchor audit digests externally.
5. There is no built-in retention scheduler, immutable object storage, multi-site replication, backup orchestration, or disaster-recovery automation. Validate backup and restore procedures before operational use.
6. The initial container signature is checked against the declared HTTP content type, but no malware scanning, codec parsing, full container validation, transcoding, or forensic validation is performed.
7. SQLite and a single local filesystem target a modest single-host workload. The worker limit caps local request concurrency but is not horizontal scaling. No multi-node storage, distributed locking across hosts, or load-balancing protocol is included.
8. BEACON does not implement legal hold, disclosure approval, case-management integration, evidentiary admissibility rules, privacy review, or automated retention. These are organisational controls.

## Required pre-production checklist

- [ ] Security review and threat model approved by the system owner.
- [ ] Named-operator identity integration, MFA, individual credentials, and key rotation/revocation process established.
- [ ] TLS reverse proxy, network ACLs, rate limits, and monitoring configured and tested.
- [ ] Encrypted storage and encrypted backups configured; restore and integrity drills completed.
- [ ] Independent audit-log anchoring/signing established if required by evidence policy.
- [ ] Malware scanning and internal media-format validation added where required by policy.
- [ ] Retention, legal hold, disclosure, access review, and incident response procedures approved.
- [ ] Load, failure-recovery, penetration, and accessibility reviews completed for the actual deployment.

## Safe-use boundary

BEACON does not identify people from video and does not infer behaviour, emotion, intent, or risk. Any future video analytics must undergo separate legal, privacy, security, accuracy, bias, and human-review assessments and must not silently change the evidence-handling functions described here.
