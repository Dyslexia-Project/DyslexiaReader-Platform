# Staging Deployment & Cost Guardrails (`<= $10/mo`)

This document describes how to promote Dyslexia Reader Platform to a hardened staging environment while enforcing strict **security** and **cloud cost (`<= $10/mo` / `€10/mo`)** boundaries (Issue `#69`).

---

## 1. Required Environment Secrets (Never Committed to Git)

Configure these secrets in your hosting provider (Render, VPS `.env` outside git, or GitHub Environments):

| Variable | Required in Staging | Notes |
| :--- | :---: | :--- |
| `POSTGRES_PASSWORD` | Yes | High-entropy random DB password (not `dyslexia`). |
| `APP_JWT_SECRET` | Yes (unless `JWT_ISSUER_URI` set) | Minimum 32 UTF-8 bytes (`openssl rand -base64 48`). App fails fast on startup if missing or short when `DEMO_MODE=false`. |
| `APP_CORS_ALLOWED_ORIGINS` | Yes | Exact HTTPS staging frontend origin (e.g. `https://staging.dyslexiareader.example`). Wildcard `*` is disabled. |
| `GOOGLE_CLOUD_API_KEY` | Optional | Leave blank to run offline/local TTS fallback with `$0` Google Cloud spend; restrict key in GCP Console to **Cloud Text-to-Speech API** only. |
| `DEMO_MODE` | Yes (`false`) | Must be `false` in staging/production. |
| `APP_BILLING_SIMULATION_ENABLED` | Yes (`false`) | Disables `/api/v1/subscriptions/simulate-tier` in staging/production so users cannot self-upgrade tiers. |

---

## 2. Deployment Options

### Option A: Single-Host Hardened Docker Compose (`docker-compose.staging.yml`)
1. Copy secrets into an untracked `.env.staging` file (`chmod 600 .env.staging`).
2. Start the stack behind a TLS reverse proxy (Caddy/Nginx/Cloudflare):
   ```bash
   docker compose --env-file .env.staging -f docker-compose.staging.yml up -d --build
   ```
3. Network isolation: `postgres` and `ml-service` reside on an `internal: true` Docker network with **no host port bindings**; only `frontend` binds to `127.0.0.1:8088` for your reverse proxy.

### Option B: Render Blueprint (`render.yaml`) + Manual GitHub Workflow
1. Import `render.yaml` into Render (`autoDeploy: false` prevents accidental deployments).
2. Populate all `sync: false` secrets in Render Dashboard.
3. To trigger deploys from GitHub Actions:
   - Set repository variable `STAGING_DEPLOY_ENABLED=true`.
   - Set repository secret `STAGING_DEPLOY_HOOK_URL=https://api.render.com/deploy/...`.
   - Manually run **Actions → Staging Deploy (Manual Opt-In)** with input `DEPLOY`.

---

## 3. Hard `<= $10/mo` Google Cloud Billing Alert & Application Caps

### Application-Layer Spending Ceilings (Already Enforced in Code)
1. **L1 + L2 SHA-256 TTS Cache (`TtsCacheRepository`)**: Repeated synthesis requests return cached MP3 audio with `0` upstream API calls.
2. **`Idempotency-Key` Deduplication (`idempotency_keys`)**: Client network retries never double-bill or re-invoke upstream APIs.
3. **Hard Input Caps**: `<= 2,500` TTS chars/request, `<= 15 MiB` upload size, `<= 20` scanned OCR pages/request.
4. **Atomic Quota Reservation + Rollback**: Free accounts are capped at `10,000` TTS chars & `10` ML pages/month; anonymous IPs are capped at `2,500` TTS chars & `3` OCR pages/hour in staging. Exhausted callers receive HTTP `402`/`429` with `fallbackRecommendation: "LOCAL_TTS"`.

### Google Cloud Console Billing Budget Setup (`<= $10/mo`)
1. Open **Google Cloud Console → Billing → Budgets & alerts → Create Budget**.
2. Scope the budget to your Dyslexia Reader GCP project and select **Cloud Text-to-Speech API**.
3. Set **Budget type = Specified amount** and **Target amount = `$10.00` (or `€10.00`) per month**.
4. Configure threshold alerts at **50% (`$5`)**, **90% (`$9`)**, and **100% (`$10`)** emailed to the project maintainer(s).
5. In **APIs & Services → Cloud Text-to-Speech API → Quotas**, also set a hard daily request cap (e.g., `1,000 requests/day` and `500,000 characters/month` — well inside Google Cloud's 1M Neural2/WaveNet free tier or `< $8` maximum monthly exposure).
