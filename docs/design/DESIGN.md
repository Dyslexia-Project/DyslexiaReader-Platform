# Dyslexia Reader — Research-Backed UI Design System (`DESIGN.md`)

## 1. Design Philosophy: Calm by Default, Deeply Customizable Underneath

Dyslexia affects visual crowding, eye tracking (saccades), and working memory—not intelligence. An accessible reading interface must resolve a core tension:

1. **Ultra-low cognitive load by default (W3C COGA, BDA):** Few choices on screen, short 1–2 word labels always paired with familiar icons, generous breathing room, calm non-glare colors, zero decorative clutter, zero walls of explanatory text.
2. **Deep personalization on demand (Rello & Baeza-Yates, Zorzi et al., Schneps et al.):** No single font, color, or spacing fits every dyslexic reader. Every parameter in `reading-profile.schema.json` (theme, custom colors, font, text size, letter/word/line spacing, line width, line focus, bimodal read-aloud highlighting, syllables, bionic reading, voice/speed) is reachable through **progressive disclosure** via 3 clean icon+label tabs (`Look`, `Space`, `Aids`) plus an expandable `Fine-tune` section.

## 2. Empirical Foundations

| Research Source | Finding | UI Rule |
| --- | --- | --- |
| **Zorzi et al. (2012, *PNAS*)** | Extra-large letter & word spacing increased reading speed by 20% and cut errors by 50% by reducing visual crowding. | Default positive letter spacing (`+0.03em`) and word spacing (`+0.12em`), plus 1-tap `Normal / Relaxed / Wide` spacing presets and fine-tune sliders. |
| **Schneps et al. (2013, *PLOS ONE*)** | Short lines increased reading speed by 27% and halved regressive saccades. | Constrain reading canvas to `55–65ch` by default; allow narrowing down to `35ch`. |
| **Rello & Baeza-Yates (eye-tracking)** | Sans-serif & monospaced fonts outperform serif/italics; larger text (`≥18pt`) and soft cream/pastel backgrounds reduce glare and fixations; individual variance requires personalization. | Default to **Lexend** at `20pt`, offer **Atkinson Hyperlegible** & **OpenDyslexic** as 1-tap choices; avoid `#FFFFFF` glare and never use italics or ALL CAPS. |
| **BDA Style Guide** | Left-aligned ragged-right text, line height `≥1.5`, bold for emphasis only, no underlined body text, no pure white backgrounds. | Left-align all reading content, default line-height `1.7`, never justify, soft warm surfaces. |
| **W3C COGA (*Making Content Usable*)** | Manageable quantity of choices, familiar icons ALWAYS paired with visible text labels, progressive disclosure, clear affordances, forgiving reversible actions. | Never use icon-only buttons for key actions; max 3–4 visible choices per group; hide advanced sliders behind `Fine-tune`; keep current document safe during upload. |
| **Microsoft Immersive Reader / Dual-Coding** | Distraction-free canvas, Line Focus (1/3/5 lines), and bimodal TTS highlighting (sentence tint + active word outline) improve comprehension and reduce fatigue. | Default to distraction-free reading view with 1-tap `Listen`, `Line focus`, and `Customize`; bimodal highlighting enabled by default during speech. |

## 3. Color Tokens (WCAG AAA ≥ 7:1)

Never use pure stark `#FFFFFF` backgrounds or harsh `#000000` wireframe borders. Use warm, matte paper surfaces with soft organic borders and a clear accent for active states and keyboard focus.

### Theme 1: Warm Cream (Default — `warm-cream`)
- **Canvas Background:** `#FFF8E7` (soft matte warm cream; reading sheet `#FFFDD0`)
- **Panel Surface:** `#F5EEDB`
- **Primary Ink:** `#1C1915` (warm near-black, ~16.5:1 contrast)
- **Muted Ink:** `#574E40` (~7.2:1 contrast)
- **Subtle Border:** `#C8BC9F` (strong active border `#70644D`)
- **Primary Action / Focus Accent:** `#155EEF` (deep accessible blue, white label `#FFFFFF`)
- **Sentence Highlight:** `#DCEBFF`
- **Active Word Outline:** `#155EEF`
- **Reading Ruler / Line Focus Band:** `#E4E9B4`

### Theme 2: Sepia (`sepia`)
- **Canvas Background:** `#F4ECD8`
- **Panel Surface:** `#EDE1C8`
- **Primary Ink:** `#3B3026` (10.9:1 contrast)
- **Border:** `#75634F`
- **Primary Action / Focus Accent:** `#174EA6`
- **Sentence Highlight:** `#D9E7ED`
- **Reading Ruler:** `#E1D7B9`

### Theme 3: Dark High-Contrast (`dark-high-contrast`)
- **Canvas Background:** `#121212`
- **Panel Surface:** `#1E1E1E` (elevated card `#242424`)
- **Primary Ink:** `#F5F5F5` (17.2:1 contrast)
- **Muted Ink:** `#C4C4C4`
- **Border:** `#6E6E6E` (active `#A0A0A0`)
- **Primary Action / Focus Accent:** `#FFD166` (warm amber-gold with `#121212` ink — unmistakable focus ring)
- **Sentence Highlight:** `#263B53`
- **Active Word Outline:** `#FFD166`
- **Reading Ruler:** `#2D3827`

## 4. Typography & Spatial Rules

- **UI & Reading Font:** `Lexend` (default), with `Atkinson Hyperlegible` and `OpenDyslexic` options.
- **No Italics, No ALL CAPS, No Justified Text.**
- **Body Reading Text:** `20pt–24pt` (`24–28px`), line-height `1.7`, letter-spacing `+0.03em`, word-spacing `+0.10em`, max-width `58ch`, left-aligned.
- **UI Labels:** `15px–16px`, medium weight (`500`), letter-spacing `+0.01em`, short 1–2 word labels (`Listen`, `Line focus`, `Customize`, `Add file`, `Look`, `Space`, `Aids`).
- **Touch Targets:** Minimum `48×48px` for all primary controls, minimum `12px` gap between adjacent buttons.
- **Corners & Elevation:** Gentle rounded corners (`12px` cards, `10px` buttons, `999px` pills), flat/matte surfaces with soft tonal separation rather than heavy drop shadows or harsh black boxes.

## 5. Iconography Rules

- Clean, uniform `24×24` line icons (`2px` stroke, rounded caps/joins, `currentColor`).
- **Every icon sits directly beside its visible 1–2 word text label** (never icon-only for core controls).
- **Zero duplicate controls:** Each action lives in one predictable place (e.g., `A− / A+` only in Customize; `Listen / Pause / Stop` only in the Reader bar).

## 6. Core Screens (Generated in Google Stitch)

Stitch Project ID: `9129152665806650203` · Compiled Design System: `assets/b0c44385aa40420586f84eec5491d671`

1. **Calm Reading View** ([01-calm-reader.png](mockups/v2-research/01-calm-reader.png) · [HTML](mockups/v2-research/01-calm-reader.html)): Distraction-free centered text column (`58ch`), minimal single top bar (`Add file` | `Listen`, `Line focus`, `Customize`), bimodal sentence+word highlight, quiet bottom pagination (`Previous · Page 1 of 4 · Next`).
2. **Customize Drawer — `Look` Tab** ([02-customize-look.png](mockups/v2-research/02-customize-look.png) · [HTML](mockups/v2-research/02-customize-look.html)): Slide-over right panel with 3 icon+label tabs (`Look`, `Space`, `Aids`). `Look` shows only: 4 visual theme cards (`Warm Cream`, `Sepia`, `Dark`, `Custom`) with single clean check indicator, 3 font buttons, and `A− / A+` text size stepper.
3. **Dark High-Contrast + `Aids` Tab** ([03-dark-aids-custom.png](mockups/v2-research/03-dark-aids-custom.png) · [HTML](mockups/v2-research/03-dark-aids-custom.html)): Demonstrates WCAG AAA dark theme (`#121212` / `#FFD166`) with 3-line focus dimming and the `Aids` tab (`Line focus: Off / 1 / 3 / 5`, `Word highlight`, `Syllables`, `Bionic`, `Voice & speed`, collapsed `More options`).
4. **Calm Upload Studio** ([04-upload-studio.png](mockups/v2-research/04-upload-studio.png) · [HTML](mockups/v2-research/04-upload-studio.html)): Single-focus import flow (`Back to reader` safety bar, accessible non-drag `Rotate / Crop / Reset` controls, 3 mode cards `Auto / Printed / Handwriting`, collapsed `Advanced options`, primary `Read document` CTA).
5. **Sepia Theme + `Space` Tab** ([05-sepia-space-custom.png](mockups/v2-research/05-sepia-space-custom.png) · [HTML](mockups/v2-research/05-sepia-space-custom.html)): Demonstrates WCAG AAA Sepia theme (`#F4ECD8` / `#3B3026`) with 1-tap `Spacing preset` cards (`Normal / Relaxed / Wide`) and expanded `Fine-tune` sliders (`Letter spacing`, `Word spacing`, `Line height`, `Line width`).
6. **Desktop Mode — On Top (Raycast-Style Quick Card)** ([06-desktop-ontop-raycast.png](mockups/v2-research/06-desktop-ontop-raycast.png) · [HTML](mockups/v2-research/06-desktop-ontop-raycast.html)): Frameless floating overlay with 100% opaque Warm Cream interior over softly dimmed desktop content, `On top | Side | Full` 1-tap mode switcher, `Pin`, inline syllable/meaning Word Helper popover, and Raycast-style bottom action bar (`Listen [Space]`, `Focus`, `Snip`, `Customize`, `Esc Close`).
7. **Desktop Mode — Side View (60/40 Sidecar Dock)** ([07-desktop-sidecar-dock.png](mockups/v2-research/07-desktop-sidecar-dock.png) · [HTML](mockups/v2-research/07-desktop-sidecar-dock.html)): Edge-pinned 60/40 split dock next to a source PDF, sharing the same `On top | Side | Full` switcher, clean top-bar `> Hide` collapse, single-row 4-button action strip, and bimodal highlight.
