# Security policy

## Current status

The repository currently contains starter examples and engineering plans only. It is not a production evidence-management system. Do not submit real body-worn camera footage, case details, personal information, credentials, or other sensitive data through this repository.

## Reporting a vulnerability

Please do not publish exploitable vulnerabilities, secrets, or sensitive evidence in public issues. Use GitHub's private vulnerability reporting feature for this repository when it is enabled. Include a clear description, affected commit, impact, and safe reproduction steps. If private reporting is unavailable, contact the repository owner privately through the GitHub profile.

## Security expectations for the planned service

- Require authentication and role-based authorization for evidence access.
- Keep recordings in private storage and limit upload size and accepted media types.
- Verify media integrity against a SHA-256 manifest.
- Use parameterized database operations and strict input validation.
- Avoid logging credentials, footage, and sensitive search criteria.
- Deploy remote instances behind TLS and restrict network access.
- Keep audit events append-only and verify their integrity.
- Do not implement biometric identification or automated suspicion scoring.

A hash and an application audit log are not a substitute for independently protected evidence storage, legal chain-of-custody procedures, or a security assessment.
