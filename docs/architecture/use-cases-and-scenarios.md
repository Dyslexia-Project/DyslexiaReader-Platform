# System Actors, Use-Case Catalog (`UC-01` – `UC-08`) & Sequence Scenarios

**Project:** Dyslexia Reader (`DyslexiaReader-Desktop` & `DyslexiaReader-Platform`)  
**Courses:** Management of Software Projects (MSP) & Human-Computer Interaction (HCI)  
**Baseline:** Extracted and extended from the Visual Paradigm models (`Actors.vpp`, `UseCasesDiagrams.vpp`, `Capture&OCRSequence.vpp`, `TTS_Sequence.vpp`, `Dictionary_Sequence.vpp`, `AppProcess_Sequence.vpp`).

---

## 1. System Actors & Ecosystem Boundary

| Actor | Type | Role in the Ecosystem |
| :--- | :--- | :--- |
| **Dyslexic Reader / Learner** | Primary Human | Captures inaccessible screen regions, opens documents/handwritten notes, customizes visual ergonomics, explores word meanings, and listens with bimodal highlighting in **English (`en-US`/`en-GB`)** or **Romanian (`ro-RO`)**. |
| **Therapist / Educator / Parent** | Primary Human | Calibrates evidence-based visual profiles (font, 45–65 ch column width, spacing, contrast theme) in the Web Playground and shares 8-character codes or reviews student reading/writing reconstructions. |
| **Authenticated Subscriber** | Primary Human | Links multiple devices (Windows PC, macOS, Linux, Web PWA), auto-synchronizes reading profiles via `ETag`, and utilizes monthly neural Cloud TTS and Cloud ML Handwriting allowances. |
| **Local OS Services (`Win32`/`macOS`/`Linux`)** | Secondary System | Provides DPI-aware screen capture, global hotkeys, system tray / menu-bar hooks, local Tesseract OCR (`eng`/`ron`), and offline OS speech synthesis (`WinRT`, `AVSpeech`, `speech-dispatcher`). |
| **Spring Boot API & `ml-service`** | Secondary System | Orchestrates profile presets/sync, multi-format document extraction (`PDFBox`/`POI`), custom PyTorch/ONNX dyslexic handwriting recognition (`CRNN+CTC` & `TrOCR`), L1/L2 audio caching, and atomic quota enforcement. |
| **Cloud Neural TTS Provider** | External System | Synthesizes natural English & Romanian neural speech (`Neural2` / `WaveNet`) with SSML word/sentence boundary marks when explicitly requested by the user. |

```mermaid
flowchart LR
    Learner["Actor: Dyslexic Reader / Student"]
    Educator["Actor: Therapist / Educator"]
    Sub["Actor: Authenticated Subscriber"]

    subgraph Desktop["DyslexiaReader-Desktop (Win32 Direct2D / macOS & Linux WebView)"]
        UC01["UC-01: Screen Snip & Paragraph Rebuilding (EN/RO)"]
        UC02["UC-02: Bimodal Speech & Word-Sync Highlighting"]
        UC04["UC-04: Context-Preserving Tabbed Lexical Browser"]
        UC05["UC-05: Adaptive 3-Paradigm Windows & Quick-Access Pill"]
    end

    subgraph Platform["DyslexiaReader-Platform (React + Spring Boot + Python ml-service)"]
        UC03["UC-03: Cross-Platform Profile Calibration & Share Code"]
        UC06["UC-06: Multi-Format Picture & Document Ingestion"]
        UC07["UC-07: ML Dyslexic Handwriting & Assisted Reconstruction"]
        UC08["UC-08: Freemium ETag Sync & Atomic Quota Metering"]
    end

    Learner --> UC01
    Learner --> UC02
    Learner --> UC04
    Learner --> UC05
    Learner --> UC06
    Learner --> UC07
    Educator --> UC03
    Educator --> UC07
    Sub --> UC08
    UC03 -.->|"8-Char Code / Sync"| UC05
    UC06 -->|"Handwritten Image"| UC07
```

---

## 2. Formal Cockburn Use-Case Specifications (`UC-01` – `UC-08`)

### `UC-01`: Screen Text Capture & Paragraph Rebuilding (`EN` / `RO`)
- **Primary Actor:** Dyslexic Reader (Learner)
- **Secondary Actor:** Local OS Capture & Offline Tesseract OCR Engine (`eng` / `ron`)
- **Brief Description:** Allows the user to select an inaccessible text region from any desktop application using a global hotkey or Quick-Access Pill, run offline bilingual OCR (`English` or `Română`), and reconstruct broken lines into continuous paragraphs.
- **Preconditions:** `DyslexiaReader-Desktop` is running and bundled `eng.traineddata` / `ron.traineddata` resources are present.
- **Postconditions:** Cleaned UTF-16 text (preserving Romanian diacritics `ă, â, î, ș, ț`) is loaded into the Reader Window with word count and dyslexia-calibrated reading time (`130 WPM`).
- **Main Success Scenario:**
  1. The user presses `Ctrl+Shift+R` (or clicks `Snip` on the Quick-Access Edge Pill / toolbar).
  2. The system hides the reader window (if visible) and displays the `PerMonitorV2` multi-monitor Snipping Overlay.
  3. The user drags a rectangle over the target text and releases the mouse button.
  4. The system captures the DPI-scaled screen region as a raw bitmap alongside its screen coordinates (`desktopBounds`).
  5. A background worker runs local Tesseract OCR using the active language (`en-US`, `ro-RO`, or bilingual `eng+ron`).
  6. `ParagraphRebuilder` stitches hyphenated line wraps (`compre-` + `hension` $\rightarrow$ `comprehension`) and merges intra-paragraph lines while preserving paragraph breaks.
  7. The system computes reading statistics (`word count` and `~X.X min read` at `130 WPM`) and displays the reformatted passage in the active window paradigm.
- **Alternative / Exceptional Flows:**
  - *3a (Capture Cancelled):* User presses `Escape`; overlay closes and focus returns to the previous application.
  - *5a (Zero Text Detected):* OCR finds no readable tokens; system displays an actionable prompt suggesting a clearer/larger selection.
  - *7a (`In-Situ Snippet` Mode Active):* System anchors the floating snippet card directly over/adjacent to `desktopBounds` clamped within monitor work bounds.

---

### `UC-02`: Bimodal Speech Playback & Word-Sync Highlighting
- **Primary Actor:** Dyslexic Reader (Learner)
- **Secondary Actor:** Speech Synthesis Engine (Offline Local OS TTS or Neural Cloud TTS)
- **Brief Description:** Pairs natural speech output with real-time sentence tinting and active-word bounding outlines (dual-coding) to guide ocular tracking and reduce reading fatigue.
- **Preconditions:** A passage is loaded in the Reader and an audio output device is available.
- **Postconditions:** Passage (or selected range from word cursor) is spoken aloud with synchronized visual tracking.
- **Main Success Scenario:**
  1. The user clicks `Play` or presses `Spacebar` (optionally after placing the word cursor to start mid-passage).
  2. Speech synthesis starts asynchronously off the UI thread using the selected English or Romanian voice.
  3. As word and sentence timing cues fire, the renderer tints the active sentence background and draws a rounded high-contrast outline around the active word, auto-scrolling smoothly to keep the active line in view.
  4. Playback completes cleanly and temporary highlights clear while preserving scroll position.
- **Alternative / Exceptional Flows:**
  - *2a (Single-Word Pronunciation):* User double-clicks a word or presses `Enter` on the word cursor; only that word is pronounced.
  - *2b (Cloud TTS Offline / Quota Fallback):* Selected Cloud voice fails due to offline network or exhausted monthly allowance (`HTTP 402/429`); system notifies the user and falls back seamlessly to local offline OS speech.

---

### `UC-03`: Cross-Platform Profile Calibration & Code Sharing
- **Primary Actor:** Therapist / Educator / Parent, Dyslexic Student
- **Secondary Actor:** Spring Boot REST API & PostgreSQL Database
- **Brief Description:** Enables calibrating visual parameters (font, `45–65 ch` column width, spacing, contrast palette) in the Web Playground and transferring them to any Desktop client via a short share code without requiring an account.
- **Preconditions:** Web Playground and Desktop client can reach `/api/v1/profiles`.
- **Postconditions:** Validated `schemaVersion: 1` profile is persisted in PostgreSQL under a share code and applied locally on Desktop.
- **Main Success Scenario:**
  1. Educator adjusts typography, color theme, and reading aids in the React Web Playground (`GET /api/v1/profiles/presets` baseline).
  2. Educator clicks `Share Profile`, invoking `POST /api/v1/profiles/share`.
  3. Backend validates bounds against `reading-profile.schema.json`, stores the JSONB record, and returns the share code.
  4. Student opens `Platform -> Import Profile by Share Code...` on Desktop (auto-prefilled if copied to clipboard), fetches `GET /api/v1/profiles/share/{code}`, saves locally, and redraws immediately without re-running OCR.
- **Alternative / Exceptional Flows:**
  - *4a (Invalid/Offline Request):* Backend returns `404` or times out; Desktop preserves current local settings and displays a non-destructive warning.

---

### `UC-04`: Context-Preserving Tabbed Lexical Assistance
- **Primary Actor:** Dyslexic Reader (Learner)
- **Secondary Actor:** Bilingual Lexical Lookup Service (`DictionaryAPI` / `Datamuse` / `Wiktionary RO`)
- **Brief Description:** Lets readers explore definitions, phonetics, and synonyms without working-memory loss by permanently anchoring the starting word in `Tab 1` while opening clicked synonyms in `Tab 2..N` inside a non-occluding companion window.
- **Preconditions:** Text is loaded in the Desktop Reader Window.
- **Postconditions:** User inspects definitions/synonyms, optionally hears pronunciation, and returns to `Tab 1` and the reading line with zero lost context.
- **Main Success Scenario:**
  1. Reader right-clicks an unfamiliar word (or selects it with Arrow keys and presses `D`).
  2. System positions the `WordDefinitionWindow` beside the reader (never covering the active reading column) and anchors the queried word in `Tab 1`.
  3. Lookup runs asynchronously (`EN` dictionary + synonyms, with `RO` Wiktionary/DEX fallback for Romanian words and diacritics).
  4. Reader clicks a synonym pill; `Tab 2` opens for the synonym while `Tab 1` stays pinned for 1-click return.

---

### `UC-05`: Adaptive Desktop Window Paradigms, Quick-Access Pill & Bilingual (`EN`/`RO`) Switching
- **Primary Actor:** Dyslexic Reader (Learner)
- **Secondary Actor:** OS Window Manager (`Win32 DWM` / `Monitor Work Area`)
- **Brief Description:** Adapts the desktop reading surface to the user's ergonomic task (multi-monitor study, quick web snippet, or 70/30 split-screen PDF study) while keeping a 1-click Fitts's Law launcher pill available when minimized and supporting instant `EN`/`RO` switching.
- **Preconditions:** `DyslexiaReader-Desktop` is running on Windows.
- **Postconditions:** Window geometry, toolbar density (`Compact` vs. `Full`), companion tiling, and active OCR/rendering locale (`en-US` / `ro-RO`) persist in `ui-state.json`.
- **Main Success Scenario:**
  1. User switches between the 3 desktop paradigms via toolbar menu, tray, or instant shortcuts (`Alt+1` Standalone Window, `Alt+2` In-Situ Snippet Card, `Alt+3` Sidecar Reading Dock, `F11` Fullscreen Focus).
  2. When `Alt+3` (`Sidecar Dock`) is activated alongside a PDF/Browser window, the system tiles the source window to the left `~70%` of the monitor work area and docks the reader on the right `~30%` with draggable border resize grips (`WM_NCHITTEST`) for zero window overlap.
  3. User toggles `Compact Toolbar` (`Ctrl+Shift+T`) to reduce visual clutter (Hick's Law), scales text directly via `Ctrl + MouseWheel` or `Ctrl + +/-`, or presses `F1` to view the keyboard/mouse accessibility cheat-sheet.
  4. User switches language (`EN` $\leftrightarrow$ `RO` / `EN+RO`), updating OCR recognition, DirectWrite locale (`ro-RO`), UI reading stats, and preferred voice locale.
  5. When the user closes the main window, a compact edge-snapped **Quick-Access Assistive Pill** (`Snip`, `Paste`, `Reader`, `Dock`) appears on the screen edge so the reader remains 1-click accessible without hunting in the system tray.

---

### `UC-06`: Multi-Format Picture & Document Ingestion (`PDF`, `DOCX`, `TXT`, `PNG`/`JPG`)
- **Primary Actor:** Dyslexic Student / Educator
- **Secondary Actor:** Spring Boot `DocumentExtractionService` (`Apache PDFBox`, `Apache POI`, `ml-service`)
- **Brief Description:** Allows uploading digital documents, scanned handouts, or smartphone photos from either the React Upload Studio or Desktop `Open File (Ctrl+O)` and routes them automatically to native text extraction or OCR/Handwriting ML.
- **Preconditions:** User selects a supported file (`<= 15 MB`) on Web or Desktop.
- **Postconditions:** Structured pages and rebuilt paragraphs are returned transiently in memory (zero permanent server file retention) and rendered in the Dyslexia Reader.
- **Main Success Scenario:**
  1. User drags a `.pdf`, `.docx`, `.txt`, or `.png`/`.jpg` file into the Upload Studio (or presses `Ctrl+O` on Desktop).
  2. For `.txt` on Desktop, text loads immediately offline; otherwise client sends `multipart/form-data` to `POST /api/v1/documents/extract`.
  3. `DocumentExtractionService` inspects MIME type and page content:
     - Digital `.pdf` / `.docx`: extracts native paragraphs per page in `< 200 ms`.
     - Image-only scanned `.pdf` / printed photo: rasterizes via `PDFRenderer` and runs printed OCR.
     - Handwritten photo (`mode=handwriting` or auto-detected): forwards to `ml-service` (`UC-07`).
  4. Client loads the structured result (`document-extract-v1.schema.json`) into the customizable Dyslexia Reader with page navigation.

---

### `UC-07`: ML Dyslexic Handwriting Recognition & Assisted Word Reconstruction
- **Primary Actor:** Dyslexic Student / Writer, Educator
- **Secondary Actor:** Python FastAPI `ml-service` (OpenCV/CRAFT + PyTorch `CRNN+CTC` & ONNX `TrOCR` + Dyslexia Post-Processor)
- **Brief Description:** Recognizes messy or dyslexic/dysgraphic handwritten notebook photos and provides a toggle between *Literal Transcription* and *Assisted Reading Reconstruction* with supportive, non-stigmatizing word-diff tooltips.
- **Preconditions:** User uploads or snips (`Ctrl+Shift+H`) an image containing handwritten text.
- **Postconditions:** Both `rawText` and `reconstructedText` with per-word confidence and `wordSpans[]` are returned for smooth reading and TTS playback.
- **Main Success Scenario:**
  1. `ml-service` normalizes uneven smartphone lighting/shadows, deskews slanted baselines, and slices the page into ordered line crops.
  2. Selected ML recognizer (`Fine-Tuned TrOCR` quantized ONNX or `CRNN+BiLSTM+CTC` baseline) decodes raw character sequences per line.
  3. The **Dyslexia Contextual Post-Processor** evaluates candidate corrections weighted for mirror reversals (`b↔d`, `p↔q`, `u↔n`), adjacent letter transpositions (`hte` $\rightarrow$ `the`), and phonetic spellings.
  4. Reader displays *Assisted Mode* by default for smooth TTS listening, marking reconstructed words with a calm dotted underline (`Written: "dird" -> Read as: "bird"`) that the user can click to inspect or revert to literal text.

```mermaid
sequenceDiagram
    actor User as Dyslexic Student
    participant UI as Web Studio / Desktop App
    participant API as Spring Boot (/api/v1/documents/extract)
    participant ML as FastAPI ml-service (OpenCV + TrOCR/CRNN)

    User->>UI: Upload / Snip handwritten notebook photo
    UI->>API: POST /api/v1/documents/extract (mode=handwriting)
    API->>ML: POST /ml/v1/handwriting/recognize
    ML->>ML: Shadow removal, deskew & CRAFT line slicing
    ML->>ML: TrOCR (ONNX) / CRNN+CTC line recognition
    ML->>ML: Dyslexia Post-Processor (b/d, p/q, transpositions)
    ML-->>API: { rawText, reconstructedText, confidence, wordSpans[] }
    API-->>UI: 200 OK (document-extract-v1 JSON, transient memory only)
    UI-->>User: Render Dyslexia view + supportive word-diff chips + Bimodal TTS
```

---

### `UC-08`: Freemium Account Synchronization (`ETag`) & Atomic Cloud Quota Metering
- **Primary Actor:** Authenticated Subscriber
- **Secondary Actor:** Spring Security (JWT/PKCE), PostgreSQL, `QuotaEnforcementService`
- **Brief Description:** Links Web and Desktop clients via OAuth 2.0 PKCE loopback sign-in, synchronizes profiles with optimistic concurrency (`ETag`), and meters Cloud TTS characters and ML OCR pages transactionally without double-billing retries.
- **Preconditions:** User chooses to sign in (optional; local Desktop features remain active when signed out).
- **Postconditions:** Profile revisions stay consistent across devices and cloud usage is accurately metered with automatic rollback on provider errors.
- **Main Success Scenario:**
  1. Desktop opens system browser for PKCE login and receives callback on `http://127.0.0.1:<port>/callback`, storing tokens in OS-protected storage (`DPAPI` / Keychain / Secret Service).
  2. Profile saves execute `PUT /api/v1/profiles/me` with `If-Match: <ETag>`; concurrent edits return `412 Precondition Failed` prompting *Keep Local* vs. *Use Cloud*.
  3. Cloud TTS / ML requests include `Idempotency-Key`; backend atomically reserves monthly allowance before provider execution (rolling back on upstream failure) and exposes real-time consumption in `GET /api/v1/usage/summary`.
