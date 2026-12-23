# BEACON delivery plan

## Purpose

Build a controlled body-worn camera evidence catalogue and search service. BEACON manages evidence metadata and media integrity. It is not a facial-recognition, biometric-identification, person re-identification, or automated suspicion-scoring system.

## Definition of done

- [ ] Capture and validate evidence metadata, including case, camera, recording time, tags, and location.
- [ ] Ingest approved media formats with size limits, private storage, atomic writes, and SHA-256 integrity manifests.
- [ ] Search evidence by case, camera, time range, tags, status, and text using parameterized queries.
- [ ] Enforce authenticated, role-based access for viewing, investigation, and administration.
- [ ] Record security-relevant actions in an append-only, verifiable audit chain.
- [ ] Provide stable API responses, validation errors, health checks, and operational limits.
- [ ] Add unit and HTTP integration tests for success paths, malformed input, authorization, upload failures, and integrity tampering.
- [ ] Provide reproducible local setup, secure configuration examples, container deployment, and troubleshooting guidance.
- [ ] Run CI for supported Python versions, tests, and container/build validation.
- [ ] Verify a clean checkout can be installed, tested, and run using only the README.
- [ ] Review secrets, dependencies, file permissions, and deployment assumptions before release.

## Prioritized milestones

1. **Foundation:** define the data model, storage boundaries, API contract, configuration, and threat model.
2. **Evidence workflows:** implement metadata creation, controlled media ingestion, immutable media identity, and integrity manifests.
3. **Search and access:** implement validated filters, role-based authorization, and safe media retrieval.
4. **Audit and resilience:** add append-only audit events, chain verification, failure cleanup, and operational limits.
5. **Quality:** add unit/integration tests, static checks, and CI.
6. **Operations:** document configuration, backup/restore, TLS proxy requirements, container deployment, and incident response.
7. **Release readiness:** clean-checkout verification, CI confirmation, release notes, and version tag.

## Security boundaries

- Keep evidence media private by default and avoid storing original upload filenames.
- Do not log credentials, evidence payloads, or sensitive search terms.
- Use TLS at the deployment edge; never expose the development server directly to the public internet.
- Do not add biometric identification or automated decisions about people.
- Document limitations honestly. Hashing and an application audit log do not by themselves provide legal chain-of-custody certification or tamper-proof external anchoring.
