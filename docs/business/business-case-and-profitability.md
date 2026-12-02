# Business Case, Freemium Packaging & Cost-Profitability Model

**Project:** Dyslexia Reader (`DyslexiaReader-Desktop` & `DyslexiaReader-Platform`)  
**Course:** Management of Software Projects (MSP) — Semester 7  
**Status:** Validated Planning & Unit-Economics Baseline (Addresses Issue `#8` & `#60`)

> **Methodology Note:** Infrastructure rates, cloud provider tariffs, and conversion benchmarks below distinguish between **measured/published provider costs** and **explicitly labeled operating assumptions** to be refined through student usability and pricing interviews.

---

## 1. Problem Statement & Value Proposition

Students and professionals with dyslexia or visual crowding face three daily barriers that existing browser-only tools fail to solve together:
1. **OS-Wide Inaccessible Content:** University lecture PDFs, scanned handouts, exam portals, legacy desktop software, and DRM-protected viewers cannot be reformatted by browser extensions.
2. **Handwritten Notes & Worksheets:** Standard OCR engines (such as off-the-shelf Tesseract) fail severely on handwritten notebooks — especially **dyslexic/dysgraphic writing** featuring uneven baselines, mirror reversals (`b↔d`, `p↔q`), and letter transpositions.
3. **Language & Pricing Gaps in Eastern Europe:** Leading commercial readers (*Speechify*, *NaturalReader*) charge `€11–€19/month`, lock core features behind mandatory accounts, and lack tailored offline + neural **Romanian (`ro-RO`)** workflows alongside English.

### Ethical Core Commitment
- **100% Free, Offline, Zero-Account Assistive Baseline:** Native screen snipping, offline English & Romanian printed OCR, DirectWrite dyslexia fonts (`Lexend`, `Atkinson Hyperlegible`, `OpenDyslexic`), 3 ergonomic desktop window paradigms, tabbed dictionary, and local OS speech remain **permanently free (`€0`) without login or internet**.
- **Privacy-First Monetization:** Subscriptions fund **only hosted cloud compute** (Neural Cloud TTS, GPU/CPU ML Handwriting inference, and multi-device cloud sync). User screenshots, uploaded documents, and handwritten notes are processed transiently in memory and are **never sold or used for ad targeting**.

---

## 2. Target Customer Segments & Packaging Tiers

| Tier | Target Segment | Price | Included Capabilities & Monthly Allowances |
| :--- | :--- | :--- | :--- |
| **Free Core** | K-12 & university students, casual readers, privacy-strict users | **`€0 / mo`** | Full native Desktop app (**Windows Direct2D**, **macOS**, **Linux**) + Installable **Web PWA**; offline **EN + RO** printed OCR; 3 window layouts (`Standalone`, `Snippet`, `70/30 Sidecar`); local TTS; Web Playground & 8-char share codes; **Trial Cloud Pack:** `10,000` Neural TTS chars/mo + `10` ML Handwriting pages/mo. |
| **Student / Individual Pro** | Daily university/high-school learners, dyslexic writers, bilingual EN/RO readers | **`€5.99 / mo`**<br>*(or `€49 / yr` = `€4.08/mo`)* | Everything in Free + **Automatic Cross-Device Profile Sync (`ETag`)**, **Connected Devices** management, **`300,000` Neural Cloud TTS chars/mo** (`~5.5 hrs` of `Neural2`/`WaveNet` EN & RO audio), and **`250` Cloud ML Dyslexic Handwriting / Scanned-PDF pages/mo**. |
| **Campus / Clinic Pack** *(Horizon 2)* | University disability offices, schools, speech-language therapy clinics | **`€2.50 / seat / mo`**<br>*(min. 50 seats)* | Centralized educator preset deployment, institutional seat pool, student onboarding codes, and zero-PII compliance guarantees. |

---

## 3. Unit Economics & Contribution Margin Model (`Student Pro @ €5.99/mo`)

### 3.1 Measured Provider Unit Costs & Architectural Cost Reducers
1. **Cloud Neural TTS (`Google Cloud Text-to-Speech`):**
   - Published tariff after free tier: **`$16.00` (`~€14.80`) per `1,000,000` characters** for `Neural2` (`en-US`, `en-GB`) and `WaveNet` (`ro-RO-Wavenet-A`), i.e. **`€0.0148` per `1,000` characters**.
   - **Architectural Margin Booster — Dual L1/L2 SHA-256 Caching:** `SpeechSynthesisService` hashes `SHA-256(normalized_text | voiceId | speed)` in memory + PostgreSQL (`48h+` TTL) and caches audio locally on Desktop (`%TEMP%`). Re-reading paragraphs during study reduces upstream Google API calls by an estimated **`30%` cache-hit ratio**.
2. **Custom Self-Hosted ONNX `ml-service` vs. Commercial Handwriting OCR APIs:**
   - External Document/Handwriting Vision APIs charge **`€1.40 – €13.80` per `1,000` pages** (`€0.35 – €3.45` per user at `250` pages).
   - Running our own quantized **ONNX `TrOCR` + `CRNN+CTC`** inside the shared `ml-service` CPU container incurs **near-zero per-page marginal API fees**, costing only **`~€0.08 / subscriber / mo`** in amortized compute (**`>80%` variable OCR cost reduction**).
3. **Payment Processing (`Stripe EEA` Standard Blended Rate):**
   - `1.5% + €0.25` for European cards (`2.9% + €0.25` international); blended assumption: **`2.0% + €0.25 = €0.37 / transaction`** on a `€5.99` monthly charge (drops to `~€0.11/mo` amortized on annual `€49/yr` plans).
4. **Variable Database, Bandwidth & Free-Tier Spillover Reserve:**
   - Estimated **`€0.12 / paid subscriber / mo`** (covering PostgreSQL JSONB rows, egress, and trial quota consumption by free users assuming a `4%` free-to-paid conversion rate where each paid user subsidizes `25` mostly-offline free users).

### 3.2 Per-Subscriber Contribution Calculation (Expected Base Case)

Assuming an active **Student Pro** subscriber consumes **`180,000` Cloud TTS characters/month** (`60%` of their `300k` cap) with a **`30%` L1/L2 cache hit rate** (`126,000` net billable characters) and **`120` ML Handwriting/Scanned pages/month**:

```text
Net Subscription Revenue (excl. VAT / student net price)  =  €5.99 / mo
  - Net Cloud TTS Cost (126k billable chars × €0.0148/1k) = -€1.86 / mo
  - Amortized ML Handwriting Compute (120 pages ONNX CPU) = -€0.08 / mo
  - Payment Processing (Stripe blended 2.0% + €0.25)      = -€0.37 / mo
  - Variable Hosting, DB & Free-Tier Trial Reserve        = -€0.12 / mo
------------------------------------------------------------------------
Contribution Margin per Subscriber                        = +€3.56 / mo (59.4% Gross Margin)
```

---

## 4. Fixed Operating Costs, Break-Even Analysis & Sensitivity Matrix

### 4.1 Monthly Fixed Infrastructure Baselines

| Infrastructure Component | Lean Launch / University Prod (`€/mo`) | Scaled HA Production (`€/mo`) |
| :--- | :--- | :--- |
| Spring Boot API Container (`2 vCPU / 2–4 GB RAM`) | `€12.00` | `€40.00` |
| Python `ml-service` ONNX Container (`2–4 vCPU / 4–8 GB RAM`) | `€18.00` | `€55.00` |
| Managed PostgreSQL DBaaS (automated daily backups, TLS) | `€15.00` | `€45.00` |
| Domain, TLS, Frontend CDN/PWA & Cost/Uptime Monitoring | `€3.00` | `€10.00` |
| **Total Fixed Monthly Operating Cost (`F`)** | **`€48.00 / mo`** | **`€150.00 / mo`** |

### 4.2 Break-Even Subscriber Count & Usage Sensitivity

$$\text{Break-Even Subscribers} = \left\lceil \frac{\text{Fixed Monthly Operating Cost}}{\text{Contribution per Subscriber}} \right\rceil$$

| Scenario | Monthly TTS Usage (Gross $\rightarrow$ Net after Cache) | Variable Cost / User | Contribution / User | Gross Margin | Break-Even (Lean `€48/mo`) | Break-Even (HA `€150/mo`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Light Study User** | `80k` $\rightarrow$ `52k` chars (`35%` cache) | `€1.32` | **`+€4.67`** | `78.0%` | **`11` subscribers** | **`33` subscribers** |
| **Expected Base Case** | `180k` $\rightarrow$ `126k` chars (`30%` cache) | `€2.43` | **`+€3.56`** | `59.4%` | **`14` subscribers** | **`43` subscribers** |
| **Heavy Power User (100% Cap)** | `300k` $\rightarrow$ `240k` chars (`20%` cache) | `€4.16` | **`+€1.83`** | `30.6%` | **`27` subscribers** | **`82` subscribers** |

> **Key Takeaway:** Because `Atomic Quota Reservation` (`#68`) caps `Student Pro` at `300,000` characters/month, **even a 100%-utilization power user remains contribution-positive (`+€1.83/mo`)** — structurally eliminating negative-margin "unlimited TTS" risk.

---

## 5. Competitive Differentiation Matrix

| Capability | **Dyslexia Reader (Ours)** | **Speechify** | **MS Immersive Reader** | **Helperbird** | **NaturalReader** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **OS-Wide Screen Snipping (Any App / Protected PDF)** | **Yes (Native Global Hotkey)** | Partial (Mac/iOS; limited Win) | No (Edge / Office apps only) | No (Browser extension only) | Partial (Floating bar) |
| **3 Ergonomic Desktop Window Paradigms** | **Standalone, Snippet & 70/30 Sidecar** | Single player | Fullscreen only | Browser sidebar | Single floating player |
| **100% Offline Core Without Mandatory Account** | **Yes (`€0` Forever)** | No (Account wall) | Partial (Requires Edge/M365) | Partial | No (Account wall) |
| **Custom Dyslexic Handwriting ML (`Literal` vs `Assisted`)** | **Yes (`TrOCR` + `CRNN` + Reversal Fix)** | Generic OCR (Paid) | No | Generic OCR | Generic OCR |
| **Native Bilingual Romanian (`ro-RO`) Offline OCR + Neural TTS** | **Yes (`ron` OCR + `WaveNet` RO)** | Limited | Limited | Limited | Limited |
| **Context-Preserving Tabbed Dictionary (`Tab 1` Anchor)** | **Yes** | No | Single-word picture card | Basic dictionary | No |
| **Cross-Platform Reach** | **Win Native + Mac/Linux + Offline PWA** | Web / Mobile / Mac | M365 / Edge | Browser | Web / Mobile / Win |
| **Student Monthly Price** | **`€0` Free / `€5.99` Pro** | `~€11.50–€19/mo` | Bundled w/ M365 | `~€6.99/mo` | `~€9.99–€19/mo` |

---

## 6. Key Performance Indicators (KPIs) & Validation Plan

1. **Product & Cost Health Metrics (Tracked Server-Side without PII):**
   - **Cache Efficiency Ratio:** `Cached Characters / Total Requested Characters` (target `>= 30%`).
   - **Unit Gross Margin:** `(Net Revenue - Google TTS Bill - Stripe Fees) / Net Revenue` (target `>= 55%`).
   - **Graceful Fallback Rate:** `%` of offline/quota-exhausted sessions smoothly completed via local OS TTS (`target: 0` unhandled playback crashes).
2. **Validation Interviews (Sprint 2–3):**
   - Conduct 5–8 structured student/educator walkthroughs testing willingness-to-pay (`€4.99–€5.99/mo` vs. `€49/yr`) and validating that keeping basic profile share codes free while bundling automatic multi-device `ETag` sync + `300k` Neural TTS + `250` ML Handwriting pages maximizes perceived fairness and conversion.
