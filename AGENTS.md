# DyslexiaReader-Platform — Agent Instructions

## 1. Repository & Companion Overview
- **This repository (`Dyslexia-Project/DyslexiaReader-Platform`)**:
  - `backend/`: Java 21 Spring Boot 3 API, Flyway PostgreSQL migrations, 15-minute JWTs + SHA-256 hashed rotating refresh tokens + device revocation, PKCE OAuth loopback exchange, atomic quota metering, and layout-aware PDF extraction (`PdfLayoutCleaner`).
  - `frontend/`: React + TypeScript + Vite web app (Playground with EN/RO syllable breakdown, opt-in anonymous local Usability Study Mode, Account & Device Management).
  - `ml-service/`: Python 3.12 FastAPI bilingual EN/RO OCR post-processor with diacritic restoration and pinned lexicon SHA-256 checks (`ro_core.txt`).
  - `contracts/`: Shared OpenAPI & JSON schemas kept in sync with the desktop client.
- **Companion repository (`Dyslexia-Project/DyslexiaReader-Desktop`)**:
  - Native C++17 assistive reader for Windows (Direct2D/DPAPI), macOS (WKWebView/Keychain), and Linux (WebKitGTK/`libsecret-1`). When both repositories are attached to the same Antigravity Remote Project, `DyslexiaReader-Desktop` is available as a sibling directory (`../DyslexiaReader-Desktop`).

## 2. Build, Lint & Test Commands (Cloud / Linux)
- **Frontend:**
  ```bash
  cd frontend && npm run lint && npm run build
  ```
- **ML Service (CPU-only — skips heavy CUDA wheels):**
  ```bash
  bash scripts/test-ml.sh
  ```
  *(Or `cd ml-service && uv run --no-sync pytest` once synced.)*
- **Backend (Java 21 Gradle):**
  ```bash
  cd backend && ./gradlew test --no-daemon
  ```
  *(Full Postgres 16 + Testcontainers suite `./gradlew test postgresIntegrationTest --no-daemon` runs when Docker/Postgres is available and automatically in GitHub Actions `Platform delivery CI`.)*
- **Cross-repository contract validation (when Desktop repo is mounted):**
  ```bash
  python3 scripts/validate_contracts.py --desktop-root ../DyslexiaReader-Desktop
  ```

## 3. Mandatory Project Guardrails

### Zero Surprise Cloud / CI Costs
- Use free public-repo GitHub Actions only.
- Do **not** enable paid cloud APIs or paid Neural TTS services without explicit user approval and a hard spend circuit breaker.
- Keep `.github/workflows/security.yml` using the open-source MIT `gitleaks` CLI binary directly (never `gitleaks/gitleaks-action`, which requires a paid license on GitHub Organizations).

### Zero Security Threats (Public Repository)
- **Never commit secrets:** Do not commit `.env`, API keys, tokens, or certificates. Configure runtime secrets only in Antigravity **Project Settings > Environment** (**Network secrets** or **Environment variables**).
- **Preserve Auth Invariants:** Keep 15-minute access JWTs with `did` revoked-device verification, SHA-256 hashed rotating refresh tokens with reuse-detection family revocation, and `REQUIRES_NEW` revocation commits.
- **Privacy-First Telemetry:** Usability Study Mode must remain strictly opt-in (default OFF), 100% local, with zero PII and zero document text stored or transmitted.

### Git & Pull Request Workflow
- `main` is protected by `Protect Main Branch`. Make changes on feature/fix/chore branches (`feat/...`, `fix/...`, `chore/...`), open a PR targeting `main`, verify `Platform delivery CI` and `Security Scan (CodeQL & Gitleaks)` pass, and then merge.
