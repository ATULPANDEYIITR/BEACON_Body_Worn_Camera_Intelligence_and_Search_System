# BEACON delivery plan

## Purpose

Build a controlled body-worn camera evidence catalogue and search service. BEACON manages evidence metadata, approved media ingestion, integrity checking, authorized retrieval, and audit records. It does not identify people or produce automated suspicion scores.

## Definition of done

- [x] Capture and validate evidence metadata, including case, camera, recording time, tags, and location.
- [x] Ingest allowlisted media formats with size limits, private storage, atomic finalisation, and SHA-256 integrity manifests.
- [x] Search evidence by case, camera, time range, tags, status, and text using parameterized queries.
- [x] Enforce authenticated, role-based access for viewing, investigation, and administration.
- [x] Record security-relevant actions in an append-only audit table with a verifiable hash chain.
- [x] Provide API response validation, error handling, a health endpoint, and operational limits.
- [x] Add unit and HTTP integration tests for success paths, malformed input, authorization, upload failures, and media integrity tampering.
- [x] Provide local setup, fail-closed configuration examples, container deployment configuration, and troubleshooting documentation.
- [x] Run CI for Python 3.11, 3.12, and 3.13; build the C++17 compatibility sample and container; start the container and probe its health endpoint.
- [ ] Verify a clean checkout by following only the README, including the full Docker Compose workflow and a data backup/restore rehearsal.
- [ ] Complete independent security, privacy, governance, load, recovery, and operational reviews before any real-evidence deployment.

## Prioritized milestones

1. **Foundation:** data model, storage boundaries, API contract, configuration, and threat-model documentation. **Complete.**
2. **Evidence workflows:** metadata creation, controlled media ingestion, immutable media association, and integrity manifests. **Complete.**
3. **Search and access:** validated search filters, role-based authorization, and media retrieval. **Complete.**
4. **Audit and resilience:** append-only audit events, chain verification, upload cleanup, and operational limits. **Implemented; external audit anchoring and recovery rehearsal remain outstanding.**
5. **Quality:** unit/integration tests and CI across supported Python versions. **Complete for the current prototype scope.**
6. **Operations:** local/container setup, configuration, TLS proxy guidance, backup and incident-response limitations. **Documentation and container smoke test complete; production runbooks and restore rehearsal remain outstanding.**
7. **Release readiness:** clean-checkout verification, external security review, deployment approval, release notes, and version tag. **Pending.**

## Security boundaries

- Keep evidence media private by default and avoid storing original upload filenames.
- Do not log credentials, footage, or sensitive search terms.
- Use TLS at the deployment edge; never expose the embedded development server directly to the public internet.
- Do not add facial recognition, biometric identification, person re-identification, or automated suspicion decisions.
- A SHA-256 digest and application audit chain do not independently provide legal chain-of-custody certification or tamper-proof external anchoring.
- Static API keys, local SQLite storage, and a single-host filesystem are prototype controls, not a substitute for enterprise identity, encrypted storage, protected backups, retention policy, and independent audit controls.

## Release decision

The evidence catalogue and CI implementation are in place, but the project is **not approved for production evidence**. Do not ingest real footage until the two remaining definition-of-done gates are completed by the system owner and independent reviewers.
