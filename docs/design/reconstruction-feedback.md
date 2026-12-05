# Issue #62 — Supportive Reconstruction Feedback

**Status:** Sprint 2 design specification; runtime behavior is proposed and NOT TESTED.

**Baseline:** Platform `0c505f5b62d06d9c4e909a729385191c38aed516`, 2026-12-05.

**Owners:** UX #62; implementation consumers [#66 web](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/66), [#63 desktop](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/63), [#64 ML](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/64), [#67 API](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/67), [#68 usage](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/68). Native reader/speech coordination also involves its existing owner; this package changes no playback implementation.

## 1. Evidence and design intent

[UC-07](../architecture/use-cases-and-scenarios.md) already documents Assisted Mode by default and a dotted reconstruction underline. [Extraction v1](../contracts/document-extract-v1.schema.json) exposes literal/reconstructed strings and spans. Neither proves that review controls are implemented. The baseline [web reader](../../frontend/src/App.tsx) has text rendering and speech, but no reconstruction review workflow.

This specification extends that documented direction. It does not redefine the existing [reading profile](../contracts/reading-profile.schema.json), [theme palettes](../contracts/color-themes.json), or [reading aids](dyslexia-aids-visual-parameters.md). New decisions below use “must” as design acceptance language. Data alignment questions remain open in section 6.

The purpose is transparent assistance with user control. A suggestion is an interpretation, not a grade. Do not call writing “bad,” show error scores, use red spellcheck squiggles, or imply that a machine knows the writer's intent.

## 2. Presentation and visual tokens

### 2.1 Reading surface

Use the selected reading profile unchanged. A reconstructed word has a subtle dotted underline and an accessible description that a suggestion is available. The underline uses no animation. An optional **Suggested reading** chip belongs beside the active review item or in the review list, not after every word in continuous prose. This limits clutter and avoids changing sentence spacing.

The mode selector uses two clearly labeled radio choices: **Literal Transcription** and **Assisted Reading Mode**. A short persistent explanation says “Assisted reading includes suggested words. You can review or keep the transcription.” The result summary offers **Review suggestions (N)**, where N counts reviewable changed annotations rather than model errors or a score.

| State | Visible text and marker | Non-color meaning / accessible exposure |
| --- | --- | --- |
| Literal | Machine transcription, e.g. `dird` | Mode label and “Machine transcription” explanation; candidate details remain available in review. |
| Assisted, unreviewed | Suggested `bird`, dotted underline | “Suggested reading” in review; changed-word affordance is described. |
| Explicitly accepted | `bird`, dotted underline retained | Review state “Using suggested reading”; provenance stays inspectable. |
| Explicitly reverted | `dird`; ordinary reading text | Review state “Using transcription”; suggestion remains available to restore. |
| Uncertain but unchanged | Original token; optional neutral “Review transcription” entry | “Transcription may need review”; never pretend a changed candidate exists. |
| Focused annotation/control | Same word plus a solid offset focus outline | Focus ring is distinct from the dotted provenance marker and playback border. |

Suggested rendering defaults are a 2 px dotted underline with enough offset to clear descenders, no underline across spaces, and a 3 px solid focus outline with 2 px offset. Implementers must test those values at the full profile size/spacing range; they are design starting points, not proof of contrast or usability.

### 2.2 Existing palette reuse

Use existing semantic colors; no shared token addition is required. The neutral `border` token is proposed for provenance markers, `text` for labels, `surface` for explanation/review surfaces, and `focus` solely for keyboard focus in this feature. This keeps reconstruction distinguishable from the existing speech highlight.

| Theme | Reader background / text | Review surface / marker (`border`) | Focus |
| --- | --- | --- | --- |
| Warm Cream | `#FFFDD0` / `#111111` | `#FFF8E7` / `#70644D` | `#155EEF` |
| Sepia | `#F4ECD8` / `#3B3026` | `#EDE1C8` / `#75634F` | `#174EA6` |
| Dark High-Contrast | `#121212` / `#F5F5F5` | `#242424` / `#A0A0A0` | `#FFD166` |

Verify actual rendered text, essential markers and focus against adjacent surfaces, including sentence highlighting and reading ruler overlays. Dots, text labels, and focus geometry carry meaning independently of hue. In Windows forced-colors mode use system text/background colors and a visible system focus outline; retain the dotted/solid distinction. Do not disable forced-color adjustment just to preserve a brand color.

Reconstruction underlines, speech borders, and focus outlines may coexist. Keep the keyboard outline outermost and unobscured; do not let an overlay erase the marker. In reduced-motion mode remove fades/sliding review panels and avoid animated auto-scroll. A suggestion never pulses or shakes.

## 3. Explanation and interactive review

### 3.1 Passive explanation

Required example: **Written: dird → Read as: bird**.

Add the explanation “Written means the machine transcription here; check the image if it seems different.” It prevents a false claim that OCR/HTR output is verified handwriting. Keep source preview reachable when retained; if no image remains, state that it is unavailable rather than generating one.

Pointer hover and keyboard focus reveal the same passive explanation. On web, use a tooltip with `role="tooltip"` and `aria-describedby` from its trigger, without duplicating the trigger's accessible name. Focus remains on the trigger. Escape dismisses; the explanation remains while hovering it or its trigger and while the trigger stays focused unless dismissed. It must not cover the active word or essential actions. Do not use the HTML `title` attribute as the sole explanation.

The [WAI-ARIA tooltip pattern](https://www.w3.org/WAI/ARIA/apg/patterns/tooltip/) is informative and marked work in progress. It distinguishes passive tooltips from focusable interactive content. Accept/revert controls must not be placed inside a tooltip. Native clients expose equivalent help/description through their accessibility API.

### 3.2 Review dialog and touch

Click/tap a marked word, activate its keyboard review entry, or choose **Review suggestions (N)** to open the same review dialog. Touch does not depend on hover. The dialog has a visible title **Review suggested reading**, an accessible name from that title, and the following order:

1. Focused dialog heading (programmatically focusable), followed by static explanation.
2. “Written: dird” and “Read as: bird,” with the machine-transcription caveat.
3. Optional source-preview action and current decision in plain text.
4. **Use suggested reading**, **Keep transcription**, **Reset decision**, **Previous suggestion**, **Next suggestion**, **Close**.

Initial focus goes to the heading, not an accepting action. Trap Tab within this modal only while it is open; Escape and Close dismiss without changing decisions. Backdrop dismissal, if provided, has the same no-change behavior. Previous/Next do not implicitly accept. When those actions update the item, keep focus on the activating control and announce the item number and comparison once. Disabled endpoints follow the focus-preserving boundary rule in the upload specification.

Use suggested reading sets an explicit accepted decision. Keep transcription sets an explicit reverted decision. Reset decision returns only this item to the unreviewed state, with a description that Assisted Reading Mode will use the model suggestion again. Keep the dialog open after an action and announce its outcome, e.g. “Using transcription: dird.” While Literal Transcription is active, accepting a candidate instead announces “Saved for Assisted Reading Mode. Still showing transcription,” so the message matches the displayed text. Do not automatically advance: users can verify what happened. Enable Reset only when a decision exists.

Closing returns focus to the initiating word/review control. If rendering removed that trigger, restore to Review suggestions, then the current page heading as the final fallback. Native dialog roles, window focus and state announcements must be verified through UIA.

### 3.3 Continuous reading and screen readers

Expose one coherent reading-text stream matching the active mode and decisions. Do not duplicate every sentence in hidden “accessible” markup or announce the entire page on an update. Preserve source text separately as data and expose it on request through review.

For short passages, changed-word buttons may be integrated into prose if they retain natural reading and have meaningful labels such as “bird, suggested reading.” For long documents, avoid hundreds of mandatory Tab stops: use ordinary prose with pointer review affordances and an equivalent, discoverable Review suggestions dialog with Previous/Next. Keyboard focus on each dialog review entry supplies the same explanation. Do not place clickable spans into the tab order without the corresponding role and keyboard activation. Choose one strategy consistently and test it with screen-reader browse and focus modes; no custom global arrow-key navigation is required.

Announce a deliberate mode change once, e.g. “Literal Transcription. Showing machine transcription.” Use one polite status for decision updates, not an alert. The reader is not a live region. Expose appropriate language metadata for EN/RO text; bilingual segmentation is a contract question, not inferred from a selected English voice. Keep a separate, named Play/Stop control; screen-reader speech does not automatically start application TTS.

## 4. Mode and decision state model

Store immutable extraction data separately from session decisions. Suggested conceptual state (not new API fields): response identity, active page/source segment, mode, a map from stable annotation identity to `unreviewed | accepted | reverted`, and an effective-text revision. Do not store these in the reading-profile schema or send them for model training by default.

| Event | Literal Transcription output | Assisted Reading Mode output | Decisions / position |
| --- | --- | --- | --- |
| New valid response | `rawText` when selected | Default per UC-07: reconstructed text with visible provenance | All entries initially unreviewed; never invent persistence from a previous response. |
| Use suggested reading | Still literal; explain that decision applies in Assisted Mode | Candidate for that annotation | Save accepted; preserve mapped reading location. |
| Keep transcription | Literal | Replace that candidate with its literal source text | Save reverted; rebuild mappings and effective-text revision. |
| Reset decision | Literal | Model candidate again | Set unreviewed for this annotation only. |
| Switch mode repeatedly | Immutable raw transcription | Candidate output with all saved decisions reapplied | Do not rerun ML, reset choices, or mutate the source strings. |
| Close review / navigate pages | Current mode output | Current mode output | Preserve all session decisions and page anchors. |
| Re-extract / replace source | New response only after explicit handoff | New response only after explicit handoff | Do not transfer decisions by token position; old state survives canceled/failed attempts. |

If the backend changes paragraph layout as well as words, raw and reconstructed text may not have a one-to-one token mapping. Preserve the exact raw string for Literal Transcription; do not manufacture it by reversing a visual diff. Disable per-word editing if mapping is unreliable and explain “Word-by-word review is unavailable for this result; you can still view the transcription.” Do not allow an untraceable replacement to be presented as a verified user decision.

An ambiguous candidate remains a suggestion. Show original and proposed text; allow Keep transcription. No automatic confidence threshold, “correct” badge, or percentage certainty is defined. The schema requires confidence values, but numeric confidence is not necessarily calibrated probability. If confidence is missing, the response is nonconforming: do not default to 1 or 0. A defensive adapter may show safely validated raw text with “Suggestion details unavailable,” while reporting the contract failure. If confidence is present but its meaning is unvalidated, omit numerical certainty from user copy.

With no changes (`rawText` and `reconstructedText` equivalent under the agreed comparison), explain “No suggested changes”; keep modes available if paragraph presentation differs. A `LOW_CONFIDENCE` span is not automatically a replacement. A known incorrect suggestion is recoverable through Keep transcription, including when it changes word length. Arbitrary manual text editing is not introduced by #62.

## 5. TTS integration

Speak the effective text of the selected page/segment: raw transcription in Literal Transcription; reconstructed text with saved accepted/reverted decisions applied in Assisted Reading Mode. The displayed text, audio input, and highlight coordinate space must describe the same revision.

- A page change or mode change stops speech, clears highlights, cancels/disregards pending speech responses and requires explicit Play to restart. Opening/closing the passive explanation or review dialog does not itself change text or stop speech. An effective-text change from a decision does stop it. Accepting an already-spoken candidate without changing effective text need not regenerate audio.
- Preserve the reading anchor when possible; after an effective-text edit, start the next requested playback at a safely mapped sentence/segment boundary. If that cannot be mapped, state that playback will restart at the current page beginning. Never silently resume old audio against new text.
- The baseline [speech service](../../backend/src/main/java/com/example/dyslexiaapp/speech/SpeechSynthesisService.java) enforces 2,500 Java string units per request (`String.length()`, UTF-16 code units). The [speech schema](../contracts/speech-synthesis.schema.json) describes a 2,500-character limit. Clients must satisfy both; do not send a whole multi-page document blindly.
- Proposed long-page policy: split at sentence boundaries within the request cap, fall back to safe word/grapheme boundaries for unusually long sentences, keep chunk-to-page maps, and stop at the current page end. Do not split surrogate pairs or combining sequences. Only the user's initial Play may continue successive chunks of the same unchanged page. No page autoplay follows navigation.
- Use actual timing granularity; no guessed word highlights when reliable timings are absent. Mode/decision/page changes invalidate all pending chunks. Coordinate language/voice selection with the existing speech owner; do not hardcode English for Romanian results.
- Do not announce every highlighted word via a live region. TTS is explicitly user initiated; mode/outcome announcements are brief and separate from content narration.

Integration risk to preserve, not fix here: the current service normalizes whitespace for cache keys but builds speech offsets against the first request's original text. Reusing cached marks for differently spaced inputs can misalign highlights. Require an agreed normalization/remapping policy before relying on such cached offsets. The web's general browser-speech fallback is not a guarantee of installed/offline voices. Quota errors must preserve visual reading; extraction failure cannot be repaired merely by a TTS fallback.

## 6. Technical handoff and unresolved decisions

| Field / concern | Existing meaning | Required agreement / defensive behavior |
| --- | --- | --- |
| `rawText` | Top-level literal transcription before post-correction | Preserve exact response data. It is not ground truth or necessarily the user's intended sentence. |
| `reconstructedText` | Paragraph-rebuilt and optionally corrected reading text | Document transformations beyond word correction; do not infer raw text by diff reversal. |
| `wordSpans` | Annotations in top-level reconstructed text; start inclusive, end exclusive | Validate bounds, ordering/overlap policy, and substring match before interactive edits. Empty annotation lists do not prove accuracy. |
| `literalText` / span `reconstructedText` | Source token and suggested token | Define alignment for one-to-many/many-to-one words, omissions and insertions. Repeated words cannot be located by first-string-match search. |
| `correctionKind` | Closed enum, including `NONE` and `LOW_CONFIDENCE` | UI uses supportive generic wording. See [taxonomy mapping gaps](dyslexic-handwriting-taxonomy.md); do not add enum values locally. |
| Page association | Pages contain number/text/confidence but spans have no page ID or page range | #64/#67 must define page/global and raw/reconstructed mapping before page-scoped review. Do not split by arbitrary newline counts. |
| Offset unit | “Character” unspecified for extraction | Agree UTF-16/code-point/grapheme units, normalization stage and conversion rules; cover EN/RO, combining marks, emoji, whitespace and punctuation. |
| Stable annotation identity | No explicit ID in schema | Propose an internal ID from immutable response identity + original annotation index, retained across re-renders. This is safe only while that response and annotation order remain immutable. Persistent/cross-response identity requires API agreement. |
| Effective text after revert | No server-side decision contract | Build a derived text/mapping from immutable spans plus decisions; never mutate source offsets in place. Apply nonoverlapping edits against the original coordinate space, not shifting offsets sequentially. |

Contract decisions for #64/#67: page text meaning/ranges, literal offsets, stable IDs, Unicode units/normalization, overlap and multi-token rules, confidence provenance, and malformed-response handling. Provide shared fixtures for `dird → bird`, `frmos → frumos`, `scoala → școală`, repeated words, two pages, decomposed accents, and an emoji before an annotation. Fixtures should assert exact ranges and strings in every consumer; this document introduces no alternate wire schema.

#66/#63 own UI decisions and accessible rendering. #68 owns authoritative retry/usage semantics, not local decision state. A user clicking Keep transcription does not trigger a new ML request or a training-data upload. Original images, extracted text and voice output can be sensitive; use the [upload privacy questions](upload-studio-ux.md) rather than claiming universal zero retention.

## 7. Acceptance criteria

All runtime verification is **NOT TESTED**. Record outcomes using the [HCI protocol](hci-usability-study-plan.md).

| Requirement ID | Observable acceptance | Verification |
| --- | --- | --- |
| R62-01 | Every changed suggestion has inspectable provenance, no punitive red marker, and meaning independent of color; theme/highlight combinations remain readable. | Compare three themes, combined aids, forced colors and reduced motion. |
| R62-02 | Hover/focus expose equivalent passive content; Escape dismisses; touch and keyboard can reach interactive review. | Pointer, keyboard and touch walkthrough; tooltip contains no focusable actions. |
| R62-03 | Dialog has a name, predictable initial focus/Tab containment, non-accepting dismissal and focus restoration even after trigger replacement. | Screen-reader and keyboard test from inline and summary entry points. |
| R62-04 | Accept, revert and reset are explicit, reversible, announced once, and survive repeated mode/page changes without modifying rawText. | Save source hash; perform ten toggles plus length-changing reverts; compare text/decisions. |
| R62-05 | Reading output is exposed once; long documents have an efficient keyboard review path; unknown confidence never becomes asserted certainty. | Screen-reader browse/focus tests, long annotation list, malformed confidence fixtures. |
| R62-06 | Audio and highlights match the effective page/text revision; pending responses cannot restart canceled speech. | Change mode/page/decision while synthesis is pending and during playback. |
| R62-07 | Page/span/Unicode validation prevents incorrectly placed review actions and handles unsupported mapping honestly. | Shared cross-language range fixtures; reject out-of-bounds/overlapping spans under agreed policy. |
| R62-08 | Every speech chunk stays within the backend cap, preserves grapheme boundaries and maps highlights to the current page. | Long page, long sentence, emoji and decomposed Romanian text fixtures. |

## 8. Wireframe equivalent

![Literal and assisted reading, passive explanation, interactive review and high-contrast variants.](wireframes/reconstruction-feedback-states.svg)

The first panel shows Literal Transcription with `dird`. The second shows Assisted Reading Mode with dotted `bird` and an independent solid keyboard outline. The third is a passive explanation with no action buttons. The fourth is a named review dialog showing Written/Read as, Use suggested reading, Keep transcription, Reset decision, navigation and Close. The final panels show the same marker in Sepia/Dark themes and the result of keeping `dird`. These are illustrative interface states, not ML predictions or audited implementations.
