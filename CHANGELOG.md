# Changelog

All notable repository changes are documented here.

## Unreleased

- Added the BEACON evidence catalogue service with SQLite metadata storage and a versioned HTTP API.
- Added bearer API keys with viewer, investigator, and admin roles.
- Added media ingestion, SHA-256 integrity manifests, immutable sealed media, and audit-chain verification.
- Added strict JSON and query parameter validation, including duplicate input rejection.
- Preserved capture timestamps to microsecond precision and added a schema-v1 to schema-v2 timestamp migration.
- Serialized SQLite write transactions to protect the global audit hash chain under concurrent requests.
- Added MP4, WebM, and QuickTime container-signature checks before media is sealed.
- Added a bounded request-worker pool and configurable socket read timeouts.
- Added fail-closed API key configuration and validation for duplicate, short, or malformed secrets.
- Added storage and HTTP integration tests.
- Added a non-root container image, hardened local Compose configuration, and environment example.
- Expanded README, API, security, and progress documentation.
- Updated CI to validate Docker Compose, test Python 3.11-3.13, build the C++17 compatibility sample, build the container image, and launch it for an HTTP health probe.
- Expanded the automated suite to 22 tests across the API, configuration, and evidence store.

## Initial repository state

- Added a C++17 CMake console starter.
- Added a Python initialization script.
