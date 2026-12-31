# Proposal — Dyslexia-Friendly UI Redesign

**Status:** Proposal for review. Grounds the UI direction in published dyslexia guidance, a scan of comparable apps, and the project's existing design contracts. It proposes changes; it does not assert they are implemented.

**Scope:** The rendered interfaces — the web app (`frontend/src`) and the reader surfaces (Windows Direct2D reader; Linux/macOS WebView reader at `assets/*-reader/`). Reuses the existing [reading-profile schema](../contracts/reading-profile.schema.json), [color-theme tokens](../contracts/color-themes.json), and [keyboard conventions](../contracts/../design/keyboard-navigation-shortcuts.md) rather than replacing them.

---

## 1. Why this proposal

Dyslexia affects roughly 1 in 10 people ([Scope](https://business.scope.org.uk/how-to-write-better-website-content-for-people-with-dyslexia/)). The product already has a strong foundation: three AAA-contrast themes, three reading fonts, bionic reading, a reading ruler, bimodal highlighting, and text-to-speech. The gaps are not in features but in **defaults and consistency** — the UI chrome (forms, dashboards, upload studio) does not yet apply the same dyslexia-friendly typography and spacing that the reader does, and some research-backed defaults (off-white surfaces, constrained line length, no negative letter-spacing) are not set globally.

The goal: every screen, not just the reader, should be calm and legible by default, and every assistance feature should be discoverable, optional, and reversible.

*Content from external sources below was rephrased for compliance with licensing restrictions.*

---

## 2. What the research says (concrete numbers)

Converging guidance from the British Dyslexia Association style guide and accessibility sources:

| Parameter | Recommended value | Sources |
| --- | --- | --- |
| Font | Plain, evenly spaced sans-serif (Arial, Verdana, Open Sans, Lexend, Atkinson Hyperlegible). Offer OpenDyslexic as an **option**, not a forced default. | [BDA via FontFlex](https://fontflex.sufiyanyasa.com/blog/best-fonts-for-dyslexia/), [emboldened](https://emboldened.co.uk/dyslexia-friendly-fonts-explained/) |
| Body font size | 12–14 pt minimum; allow larger on request | [Dyslexia Style Guide](https://sensiblesenco.org.uk/wp-content/uploads/shared-files/Dyslexia_Style_Guide.pdf), [BetterEvaluation](https://www.betterevaluation.org/tools-resources/bda-dyslexia-style-guide) |
| Line spacing | ~1.5 (or double) | [Dyslexia Scotland](https://dyslexiascotland.org.uk/wp-content/uploads/2023/02/DyslexiaFriendlyFormats.pdf), [emboldened](https://emboldened.co.uk/make-websites-easier-to-read-with-dyslexia/) |
| Letter spacing | widened ~35% of average letter width | [emboldened](https://emboldened.co.uk/make-websites-easier-to-read-with-dyslexia/) |
| Word spacing | at least 3.5× the letter spacing | [emboldened](https://emboldened.co.uk/make-websites-easier-to-read-with-dyslexia/) |
| Line length | ~60–70 characters | [michaeldardol](https://www.michaeldardol.com/opendyslexic-font-installer/guides/dyslexia-friendly-text-formatting/) |
| Alignment | left-aligned, ragged right (no justification) | [michaeldardol](https://www.michaeldardol.com/opendyslexic-font-installer/guides/dyslexia-friendly-text-formatting/) |
| Background | soft off-white / cream, never bright white | [frateca](https://frateca.com/blog/fonts-for-dyslexia/) |
| Emphasis | bold for emphasis; avoid italics and underline | [BDA via FontFlex](https://fontflex.sufiyanyasa.com/blog/best-fonts-for-dyslexia/) |

**Important nuance on fonts:** the popular "OpenDyslexic is best" claim is not well supported. A 2017 peer-reviewed study found OpenDyslexic read *worse* than Arial ([ADA Compliance Pros](https://www.adacompliancepros.com/blog/dyslexia-friendly-font)). The defensible position — which this product already takes — is to default to a clean sans-serif (Lexend/Atkinson), offer OpenDyslexic as a per-user choice, and let the reader pick what they find easiest.

---

## 3. How comparable apps help dyslexic readers

A scan of widely used tools, by the capability that matters for dyslexia:

| App | Read-aloud + word highlight | Reading font / spacing control | Line focus / ruler | Syllable split | Picture / word dictionary | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| **Microsoft Immersive Reader** (free, in Edge/Word/OneNote) | Yes | Yes | **Line focus** (1/3/5 lines) | Yes | **Picture dictionary**, parts-of-speech coloring | The de-facto reference for a reading-support UI ([Speechify](https://speechify.com/blog/dyslexia-apps/)) |
| **Speechify** | Yes, natural voices, speed to 4.5× | Limited | No | No | No | Audio-first; scans printed pages ([Speechify](https://speechify.com/blog/free-text-to-speech-for-dyslexia/)) |
| **Helperbird** | Yes | Dyslexia fonts, **color overlays** | **Reading ruler** | No | No | All-in-one browser toolkit; OCR for PDFs ([tooltivity](https://tooltivity.com/extensions/compare/category/text-to-speech/chrome)) |
| **Voice Dream Reader** | Yes | Yes | Yes | No | **Pronunciation editor** | Most fine-grained control ([gitnux](https://gitnux.org/best/reading-assistance-software/)) |
| **NaturalReader / ElevenReader** | Yes, word highlight | Some | No | No | No | Strong natural narration ([elevenreader](https://elevenreader.io/blog/best-text-to-speech-tools-for-dyslexia)) |

**Where Dyslexia Reader already matches or leads:** read-aloud with bimodal (sentence + word) highlighting, full typography/spacing/theme control, a keyboard-movable reading ruler, syllable splitting, bionic reading, on-device OCR, and offline-first operation — a combination few competitors offer together.

**Capabilities worth borrowing, prioritized:**
1. **Line focus** (Immersive Reader): dim all but N lines. The reading ruler is close; a 1/3/5-line focus mode is a small extension.
2. **Picture dictionary** (Immersive Reader): show an image beside a looked-up word. The word-insights/dictionary panel already exists; images would strengthen it for weaker readers.
3. **Parts-of-speech / syllable coloring** (Immersive Reader): already have syllable split; optional color-by-syllable is a natural add.
4. **Color overlays** (Helperbird): a full-page tint layer, distinct from the ruler, that some readers prefer.

---

## 4. Current-state gaps in the UI (vs. the guidance above)

Findings from the codebase, not assumptions:

| Area | Current state | Gap vs. guidance |
| --- | --- | --- |
| Global web typography (`frontend/src/index.css`) | Body uses `system-ui`; headings use `letter-spacing: -0.02em` | Not a dyslexia font by default; **negative** letter-spacing crowds heading text (guidance wants *wider* spacing) |
| Surfaces | `--surface: #ffffff` (pure white) | Bright white causes glare; should be soft off-white |
| Line length | No `max-width`/`ch` cap on text blocks | Long lines (>70 ch) are hard to track |
| Body line-height | 1.5 globally (OK), but forms/labels inherit tighter values | Keep ≥1.5 everywhere text is read |
| Reader word-spacing (Windows) | `wordSpacingEm` is in the profile + UI but **never applied** to the layout (confirmed) | A documented, research-backed control that does nothing |
| Screen-reader access (Windows reader) | Direct2D canvas exposes **no** UIA/MSAA tree (confirmed) | Reading text invisible to NVDA/Narrator |
| Emphasis | Links/labels rely on color; some italic usage | Guidance: bold over italic; never color alone |

(The last two are tracked separately as code defects; this proposal covers the UI-design items.)

---

## 5. Proposed changes

### 5.1 Global web defaults (highest leverage, lowest risk)
Set dyslexia-friendly defaults once in `index.css` so every page inherits them:
- Default body font to **Lexend** (already imported), keeping the user's profile font as an override.
- Replace pure-white surfaces with a soft off-white token; keep the three themes as the authoritative palettes.
- Remove negative letter-spacing on headings; add a small positive body letter-spacing (~0.01–0.02em) and keep line-height ≥1.5.
- Add a reusable reading-measure utility (`max-width: 66ch`) for any block of running text.
- Enforce left-alignment for reading content; never justify.
- Keep the existing strong focus-visible ring and `prefers-reduced-motion` handling; add `prefers-contrast` support.

### 5.2 Reader surfaces
- Apply the same tokens to the Linux/macOS WebView reader CSS (`assets/*-reader/reader.css`) so the editable reader matches the Windows reader's intent.
- Wire `wordSpacingEm` through to the actual layout (fix the dead control).
- Add an optional **line-focus** mode (1/3/5 lines) building on the existing ruler.

### 5.3 Assistance discoverability
- Group the three aids (bionic, ruler, bimodal) plus font/size/spacing/theme into one clearly labeled "Reading comfort" panel, consistent between web and reader, with each control stating what it does in plain language.
- Default to **assisted** reading-comfort settings for first-run (off-white theme, Lexend, 1.5 spacing), which the user can change and which persist via the reading profile.

### 5.4 Copy and states
- Use supportive, factual microcopy (e.g. "We couldn't read this file") per the existing [upload-studio spec](upload-studio-ux.md); never judge the user's input or reading.
- Pair every status with text, not color or motion alone.

---

## 6. Acceptance / validation

- Measure contrast of final tokens: every theme's body text must stay ≥ WCAG AAA 7:1 (the current three already measure 18.2 / 10.9 / 17.2 : 1).
- Execute the project's own [accessibility checklist](../../../DyslexiaReader-Desktop/docs/design/accessibility-checklist-first-demo.md) on a real build with NVDA/Narrator.
- Run the planned [HCI usability study](hci-usability-study-plan.md) (6–8 participants) and record outcomes.
- Keep changes behind the reading profile so any default can be overridden per user.

---

## 7. Rollout (incremental, reversible)

1. Global web token + typography defaults (§5.1) — one CSS file, no behavior change to logic.
2. Reader CSS parity + `wordSpacingEm` fix (§5.2).
3. Reading-comfort panel consolidation (§5.3).
4. Line focus, picture dictionary, syllable coloring (§3 borrowed features), each independently toggleable.

Each step ships behind the existing profile system and is independently revertible.

---

## 8. Sources

British Dyslexia Association style guidance and accessibility references:
[FontFlex / BDA 2023](https://fontflex.sufiyanyasa.com/blog/best-fonts-for-dyslexia/) ·
[Dyslexia Style Guide PDF](https://sensiblesenco.org.uk/wp-content/uploads/shared-files/Dyslexia_Style_Guide.pdf) ·
[BetterEvaluation BDA guide](https://www.betterevaluation.org/tools-resources/bda-dyslexia-style-guide) ·
[Dyslexia Scotland formats PDF](https://dyslexiascotland.org.uk/wp-content/uploads/2023/02/DyslexiaFriendlyFormats.pdf) ·
[emboldened — web content](https://emboldened.co.uk/make-websites-easier-to-read-with-dyslexia/) ·
[emboldened — fonts](https://emboldened.co.uk/dyslexia-friendly-fonts-explained/) ·
[michaeldardol — text formatting](https://www.michaeldardol.com/opendyslexic-font-installer/guides/dyslexia-friendly-text-formatting/) ·
[frateca — fonts research](https://frateca.com/blog/fonts-for-dyslexia/) ·
[ADA Compliance Pros — OpenDyslexic study](https://www.adacompliancepros.com/blog/dyslexia-friendly-font) ·
[Scope — writing for dyslexia](https://business.scope.org.uk/how-to-write-better-website-content-for-people-with-dyslexia/)

App comparison:
[Speechify — dyslexia apps](https://speechify.com/blog/dyslexia-apps/) ·
[Speechify — free TTS](https://speechify.com/blog/free-text-to-speech-for-dyslexia/) ·
[tooltivity — Helperbird](https://tooltivity.com/extensions/compare/category/text-to-speech/chrome) ·
[gitnux — reading assistance](https://gitnux.org/best/reading-assistance-software/) ·
[elevenreader — TTS for dyslexia](https://elevenreader.io/blog/best-text-to-speech-tools-for-dyslexia) ·
[speak4me — reading apps](https://speak4me.io/discover/reading-apps-for-dyslexia)
