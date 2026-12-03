# Project Governance, Multi-OS Strategy, WBS, RACI & Risk Register

**Project:** Dyslexia Reader (`DyslexiaReader-Desktop` & `DyslexiaReader-Platform`)  
**Course:** Management of Software Projects (MSP) — Semester 7  
**Board:** [GitHub Project #1](https://github.com/orgs/Dyslexia-Project/projects/1) (`Issues #45–#72`)

---

## 1. Three-Tier Cross-Platform Delivery Strategy

To maximize both **native desktop performance** and **team velocity across Windows, macOS, and Linux laptops**, the architecture separates portable C++ domain logic from OS shells:

| Tier | Target Platforms | Technical Stack | Strategic Rationale |
| :--- | :--- | :--- | :--- |
| **Tier 1: Hardware-Accelerated Native Flagship** | **Windows 10/11 PC** (`#61`, `#63`, `#65`, `#72`) | C++17, `Win32`, `Direct2D`, `DirectWrite`, `WinRT` TTS, `Tesseract` (`eng`+`ron`), `Inno Setup` installer | Zero-dependency `< 15 ms` overlay rendering, hardware font subpixel antialiasing, `PerMonitorV2` DPI snipping, and true 70/30 desktop window tiling. |
| **Tier 2: Hybrid C++ Core + System WebView Ports** | **macOS (`arm64`/`x64`) & Linux (`X11`/`Wayland`)** (`#70`, `#71`) | Shared C++ `TesseractOcrEngine` + `ParagraphRebuilder` + `libcurl` + `webview.h` (`WKWebView` / `WebKitGTK`) + native snip/TTS (`screencapture`/`AVSpeech`, `grim`/`espeak-ng`) | Reuses 100% of the C++ OCR/paragraph engine and 100% of the React Dyslexia Reader visual aids without rewriting 4,100 lines of `Direct2D` twice or bundling a 150 MB GUI framework. |
| **Tier 3: Zero-Install Offline-Capable Web Studio** | **Any Browser, Chromebook & iPad/Tablet** (`#66`, `#72`) | React + TypeScript + Vite **Progressive Web App (`PWA`)** with font/preset caching Service Worker | Instant zero-install onboarding for educators/therapists and seamless mobile/tablet reading + photo upload. |

---

## 2. Work Breakdown Structure (WBS) & Iteration Schedule

```mermaid
flowchart TD
    Root["Dyslexia Reader Program (Sprints 1 - 3)"]
    S1["1.0 Sprint 1: Offline Desktop & Stateless Cloud Baseline (#45-#53) — COMPLETED"]
    CP["2.0 Dec 3 & Dec 7 Checkpoints: HCI Windows, RO Support & MSP Business Pack (#60, #61)"]
    S2["3.0 Sprint 2: AI Handwriting ML, Multi-Format Upload & Multi-OS Ports (#62-#72)"]
    S3["4.0 Sprint 3: Auth/PKCE Sync, Atomic Quotas, Benchmarks, HCI Study & Staging"]

    Root --> S1
    Root --> CP
    CP --> S2
    S2 --> S3
```

| WBS ID | Work Package | GitHub Issues | Milestone Window | Deliverable / Exit Gate |
| :--- | :--- | :--- | :--- | :--- |
| **`1.1–1.9`** | Offline C++ Reader, Presets API, Cloud TTS & Web Playground | `#45` – `#53` | **Sprint 1 (Nov 2–15)** | **Done:** All 9 baseline tasks merged and verified. |
| **`2.1`** | MSP Business Case, Unit Economics, WBS/RACI/Risks & `UC-01..08` | `#60` | **Dec 3 – Dec 7** | Documented business model, break-even calculator, use cases, and frozen v1 JSON schemas. |
| **`2.2`** | Bilingual `EN`/`RO` Desktop OCR/Locale & HCI Window Ergonomics | `#61` | **Dec 3 – Dec 7** | `ron.traineddata`, `EN`/`RO` switcher, Snippet anchor, 70/30 Sidecar tile, Edge Pill, Compact bar, `Ctrl+Wheel` zoom, `F1` help. |
| **`3.1`** | UX Upload Studio Specs, Supportive Diff Badges & Dyslexic Taxonomy | `#62` | **Sprint 2 (Dec 4–13)** | Wireframes + EN/RO reversal/transposition rules (`docs/design/`). |
| **`3.2`** | Single-Owner Python `ml-service` (`OpenCV` + `CRNN+CTC` + `TrOCR` ONNX) | `#64` | **Sprint 2 (Dec 4–13)** | Containerized FastAPI `/ml/v1/handwriting/recognize` with dyslexia post-processor. |
| **`3.3`** | Multi-Format Document Ingestion (`PDFBox`, `POI`, Scanned PDF, Photos) | `#63`, `#66`, `#67` | **Sprint 2 (Dec 4–13)** | Web Upload Studio + Spring Boot `/api/v1/documents/extract` + Desktop `Ctrl+O`. |
| **`3.4`** | Desktop Neural Cloud TTS Wiring & Linux / macOS Desktop Ports | `#65`, `#70`, `#71` | **Sprint 2 (Dec 4–13)** | Cloud MP3/WAV bimodal playback + native Linux & macOS C++/`WebView` builds. |
| **`3.5`** | Cloud Quotas (`Idempotency-Key`), Packaging (`Inno Setup`, PWA) & 3-OS CI | `#68`, `#69`, `#72` | **Sprint 2–3** | Atomic quota rollback, `Setup.exe`, offline PWA, and `win`/`mac`/`linux` CI artifacts. |
| **`4.1`** | JWT + Desktop Loopback PKCE, `ETag` Sync, `CER`/`WER` & HCI Reports, Staging | `#62`–`#69` *(Phase 2)* | **Sprint 3 (Dec 14–27)** | Live Staging URL, Testcontainers isolation suite, ML ablation & HCI usability reports. |

---

## 3. Nine-Role Responsibility Assignment Matrix (RACI)

*Legend:* **R** = Responsible (implements), **A** = Accountable (approves/owns quality gate), **C** = Consulted, **I** = Informed.

| Deliverable / Workstream | R1: Product & MSP (`#60`,`#61`) | R2: UX & HCI (`#62`) | R3: Win Shell (`#63`) | R4: ML Engine (`#64`) | R5: Reader & TTS (`#65`) | R6: React & PWA (`#66`) | R7: Core API (`#67`) | R8: Quotas & Billing (`#68`) | R9: DevOps & QA (`#69`,`#72`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **MSP Business Case, Governance & Schemas (`#60`)** | **R/A** | C | I | C | C | C | C | C | I |
| **HCI Windows Ergonomics & `EN`/`RO` Support (`#61`)** | **R/A** | C | C | I | C | I | I | I | C |
| **Upload UX, Dyslexic Taxonomy & HCI Study (`#62`)** | A | **R** | I | C | I | C | I | I | I |
| **Desktop `Ctrl+O` Import & Loopback PKCE (`#63`)** | A | C | **R** | I | C | I | C | I | C |
| **Python `ml-service` (`CRNN+CTC` & `TrOCR`) (`#64`)** | A | C | I | **R** | I | I | C | I | C |
| **Desktop Cloud TTS Playback & Fallback (`#65`)** | A | I | C | I | **R** | I | I | C | C |
| **React Upload Studio, Diff Chips & PWA (`#66`)** | A | C | I | I | I | **R** | C | C | C |
| **Spring Boot Document Router & JWT Sync (`#67`)** | A | I | C | C | I | C | **R** | C | C |
| **Atomic Quotas, `Idempotency-Key` & Usage (`#68`)** | A | I | I | I | C | C | C | **R** | C |
| **Three-OS CI, packaging and staging (#69, #72)** | A | I | C | C | C | C | C | I | **R** |

---

### Named owners for the next iteration

These assignments take precedence over the generic role numbers above. Keep one assignee per work item on the project board and link the implementation PR from either repository.

| Work item | Owner | Review and acceptance |
| --- | --- | --- |
| `#62` Upload Studio UX & HCI Study | Diana (`@dianabuzescu`) | Deliver upload studio wireframes, EN/RO dyslexic error rules, and 6–8 participant usability notes alongside Lucian. |
| `#63` Win32 File Import & PKCE | Juan/Pedro (`@26juan12`) | Deliver Desktop `Ctrl+O` (`.txt`/`.pdf`/`.docx`), `Ctrl+Shift+H` handwriting snip hook, and local loopback PKCE auth callback. |
| `#64` Handwriting ML | Andrei (`@andrei833`) | Agree one example response with the API owner first. Demonstrate literal transcription and report error rate, latency and cost on held-out English and Romanian samples. |
| `#66` React Studio & Quota Views | `@Batval05` | Deliver React Document & Handwriting Upload Studio UI, interactive word-diff chips, and account/quota views aligned with `document-extract-v1`. |
| `#67` Spring Boot Router & Sync | `@ciuii` | Deliver `/api/v1/documents/extract` (`PDFBox`/`POI`/`ml-service` proxy), JWT auth validation, and `ETag` profile sync (`412` conflict handling). |
| `#69` Multi-Service CI & Staging | Arthur (`@Andreescu-Arthur`) | Wire multi-service Docker Compose (`ml-service`), cross-repo JSON schema checks, Testcontainers isolation, and staging deployment. |
| `#70` Linux port | Apor (`@AporSz`) | QA installs a build on the declared distribution and display server. Demonstrate offline region capture, OCR and reading. |
| `#71` macOS port | Maria (`@alle13`) | Build on the existing English capture/OCR implementation. QA checks permission handling, cancellation and offline reading of Romanian text with diacritics on a Mac. |
| `#60`/`#61` Done + Pilot validation | Lucian (`@lucianpopescu688`) | `#60` and `#61` merged. With Diana (`#62`), record repeat use, a campus buyer's or clinic's response to a priced pilot, and verified unit costs. Ask the faculty sponsor about the Erasmus+ consortium. |

**Wave 2 unassigned follow-ups (assign after Day-1 items integrate):**
- `#65` Desktop Cloud TTS wiring (Windows lead follow-up after `#63` or Lucian)
- `#68` Cloud TTS & OCR Quota Metering / `Idempotency-Key` (Backend follow-up after `#67` by `@ciuii` or `@andrei833`)
- `#72` Windows `Inno Setup` installer, Web PWA & 3-OS release matrix (QA & Web follow-up by `@Andreescu-Arthur` + `@Batval05`)

## 4. Quantified Project Risk Register & Mitigation Plan

*Scale:* Probability (`1–5`) × Impact (`1–5`) = **Severity (`1–25`)**.

| ID | Category | Risk Description | P | I | Score | Concrete Mitigation Strategy |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| **`R-01`** | **Cloud Cost** | Unauthenticated or looping client requests exhaust Google Cloud Neural TTS budget or university credits. | 4 | 5 | **20 (High)** | L1 in-memory + L2 PostgreSQL SHA-256 caching (`#52`), `2,500` char request cap, transactional Atomic Quota Reservation + anonymous IP rate-limiting (`#68`), and a hard `<= €10/mo` cloud billing alert (`#69`). |
| **`R-02`** | **ML Accuracy** | Severely dysgraphic or low-light smartphone handwriting yields errors that disrupt comprehension if auto-corrected silently. | 4 | 4 | **16 (High)** | OpenCV shadow removal + line slicing before `TrOCR` inference (`#64`), paired with explicit *Literal vs. Assisted* toggle and non-stigmatizing hover/click word-diff chips (`#62`, `#66`). |
| **`R-03`** | **Team Velocity / OS Heterogeneity** | Teammates on Linux-only or macOS-only laptops get blocked if assigned `Win32`/`Direct2D` tasks. | 4 | 4 | **16 (High)** | Decoupled all 13 Sprint 2 tickets via mock/interface boundaries and created standalone Linux (`#70`) and macOS (`#71`) C++/`WebView` tracks so every developer builds natively on their own OS from Day 1. |
| **`R-04`** | **Contract Drift** | Desktop C++ client and Spring Boot API diverge on JSON field names (observed in Sprint 1 provisional speech schema). | 3 | 4 | **12 (Med)** | Froze canonical `speech-synthesis.schema.json` and `document-extract-v1.schema.json` across both repos (`#60`) and added automated CI schema checks (`#69`). |
| **`R-05`** | **Availability / Offline UX** | Cloud backend, Wi-Fi, or `ml-service` outage breaks reading during an exam or study session. | 3 | 5 | **15 (High)** | Strict offline-first architecture: local screen capture, bilingual `eng`/`ron` Tesseract OCR, DirectWrite aids, `.txt` import, and local OS TTS never depend on network connectivity; Cloud TTS auto-falls back to `LOCAL_TTS` (`#65`). |
| **`R-06`** | **HCI / Window Ergonomics** | Always-on-top reader windows obscure the PDF/browser being studied, or tray-hidden app becomes hard to find on Windows 11. | 3 | 4 | **12 (Med)** | Implemented 70/30 Sidecar companion auto-tiling, context-anchored Snippet placement, non-occluding Dictionary docking, and the Floating Quick-Access Edge Pill (`#61`). |
| **`R-07`** | **Privacy & GDPR** | Uploaded student documents or screenshots accidentally persist in server logs or disk volumes. | 2 | 5 | **10 (Med)** | Transient in-memory stream processing (`#67`), SHA-256 hash-only cache keys without plaintext storage (`#52`), and zero logging of captured text/tokens. |
| **`R-08`** | **Sync Concurrency** | Editing a profile offline on Desktop while also editing on the Web overwrites user preferences upon reconnect. | 3 | 3 | **9 (Med)** | `ETag` / `If-Match` optimistic concurrency control returning `412 Precondition Failed` (`#67`) with an explicit *Keep Local vs. Use Cloud* prompt (`#63`). |
