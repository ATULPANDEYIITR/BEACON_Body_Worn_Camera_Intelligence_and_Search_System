# Security policy

## Current status

BEACON is a pre-production prototype, not a certified digital-evidence management platform. Do not submit real body-worn camera footage, operational case records, personal information, or credentials through public repository issues or pull requests.

## Reporting a vulnerability

Do not publish exploitable vulnerabilities, secrets, or sensitive evidence in public issues. Use GitHub's private vulnerability reporting feature for this repository when it is enabled. Include the affected commit, impact, and safe reproduction steps. If private reporting is unavailable, contact the repository owner privately through the GitHub profile.

## Security expectations

- Use only synthetic footage and metadata in development and CI.
- Require role-based authorization for evidence access.
- Keep media storage private and set upload limits.
- Verify media against a SHA-256 manifest.
- Use parameterized database operations and strict input validation.
- Avoid logging credentials, footage, and sensitive search criteria.
- Deploy remote instances behind TLS and restrict network access.
- Establish encrypted backups, restore drills, retention policies, and incident response procedures.
- Do not implement biometric identification or automated suspicion scoring.

A hash and an application audit log are not a substitute for independently protected evidence storage, legal chain-of-custody procedures, or a security assessment.
