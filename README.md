# BEACON | Body-Worn Camera Intelligence and Search System

BEACON is intended to become a controlled evidence catalogue and search system for body-worn camera recordings. Its planned scope is evidence metadata, secure media ingestion, integrity manifests, authorized search, and auditable access.

> **Current repository status: scaffold only.** The default branch currently contains the initial C++ console sample and Python startup sample, together with the delivery plan and progress log. The complete evidence service is not yet published to this repository. Do not use this scaffold to store or process real evidence.

## Project direction

The delivery plan is in [PLAN.md](PLAN.md), and the engineering record is in [PROGRESS.md](PROGRESS.md).

The intended service will support:
- Structured evidence metadata, including case, camera, recording time, tags, and location.
- Controlled media ingestion with upload limits and SHA-256 integrity manifests.
- Search by case, camera, date range, tags, status, and text.
- Role-based access and an append-only audit record.
- Reproducible local and container-based operation.

The design explicitly excludes facial recognition, biometric identification, person re-identification, and automated suspicion scoring.

## Current starter setup

### Requirements

- Python 3.11 or newer.
- CMake 3.20 or newer.
- A C++17 compiler.

### Run the Python starter

**Windows PowerShell**
```powershell
python .\main.py
```

**Linux or macOS**
```bash
python3 main.py
```

### Build the C++ starter

From the repository root:

```bash
cmake -S . -B build
cmake --build build --config Release
```

Run the generated executable from the build output directory. On Linux and macOS:

```bash
./build/main
```

On Windows with a multi-configuration generator:

```powershell
.\build\Release\main.exe
```

## Development checks

Run the Python syntax and startup smoke checks:

```bash
python -m compileall -q main.py
python main.py
```

Run the CMake configure and build commands shown above. GitHub Actions runs these baseline checks for Python 3.11, 3.12, and 3.13.

## Configuration and deployment

The current scaffold has no application secrets, database, media store, API server, or deployment target. No production deployment is available. Configuration and deployment documentation will be added with the service implementation.

Do not place evidence files, API credentials, or personal information in the repository. Do not expose the current console samples as a network service.

## Security and evidence handling

The future service must be deployed behind TLS, use private media storage, restrict access by role, and record access to evidence. A SHA-256 digest detects changes relative to a trusted manifest, but does not by itself establish legal chain of custody or provide tamper-proof external storage.

Report security concerns through the repository's private vulnerability reporting workflow where available. Do not publish real footage, credentials, or sensitive case information in issues.

## License

No license has been added. All rights remain with the respective rights holders.
