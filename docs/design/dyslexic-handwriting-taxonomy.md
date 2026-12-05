# Issue #62 — English/Romanian Writing and Recognition Taxonomy

**Status:** Sprint 2 annotation and design guidance, not a clinical classification, measured frequency study, or trained ML component.

**Baseline:** Platform `0c505f5b62d06d9c4e909a729385191c38aed516`, 2026-12-05.

**Consumers:** [#64 ML](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/64), [#67 extraction API](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/67), [#66 review UI](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/66), and [#62](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/62).

## 1. Purpose and evidence limits

This taxonomy names observable differences so the team can construct controlled examples, annotate data consistently, and expose suggestions honestly. It must not diagnose dyslexia or dysgraphia, infer a writer's condition from a token, or equate recognition mistakes with writing mistakes. The filename follows the assigned issue; its categories are not unique to people with dyslexia.

The issue asks for “high-frequency” patterns. No representative EN/RO corpus counts are available in this repository. Therefore **no category, example, augmentation probability, or correction weight below is asserted to be high-frequency or empirically optimal**. English research context does not establish Romanian frequencies or adult/student prevalence. All example pairs are constructed illustrations, not participant data.

| Evidence label | Meaning in this document |
| --- | --- |
| RESEARCH CONTEXT | A cited source supports the broad discussion, not necessarily this example, cause, or rate. |
| ILLUSTRATIVE | A constructed string/image relationship for annotation and testing; not an observed frequency. |
| PROJECT HYPOTHESIS | A proposed augmentation or post-processing strategy requiring held-out evaluation. |
| RO REVIEW REQUIRED | A Romanian-language reviewer must confirm the example's intended context and orthographic interpretation before dataset use. |
| TECHNICAL STANDARD | Unicode behavior, separate from a writer's spelling or disability. |

Research context: Treiman et al. studied letter production in young children and found that later poorer readers were not more likely to produce reversal errors in that task. It does not justify using reversals as a diagnostic sign or estimating this project's rates. [Treiman et al., 2014](https://pmc.ncbi.nlm.nih.gov/articles/PMC4309997/)

Hebert et al.'s review discusses writing/transcription and spelling difficulties in children with dyslexia. It provides broad context for separating spelling from other writing demands, not a validated Romanian confusion matrix. The accessible abstract was consulted; this specification does not claim an exhaustive review of its underlying studies. [Review abstract, 2018](https://pubmed.ncbi.nlm.nih.gov/30458545/)

## 2. Three distinct text targets and provenance

| Layer | Definition | Annotation consequence |
| --- | --- | --- |
| Image / observed writing | Pixels or strokes in a consented source sample | Preserve the source and uncertainty; glyph interpretation may itself be ambiguous. |
| Literal transcription | Best defensible reading of what is visibly written, including nonstandard spelling | Human annotation can disagree with HTR `rawText`. Store disagreement/provenance; do not treat the model output as ground truth. |
| Intended/reconstructed text | Context-supported candidate for reading | The writer's intent may be unknown. Multiple candidates or “unresolved” are valid outcomes. |

Record origin separately: `writer-observed`, `recognizer-introduced`, `encoding-normalization`, `synthetic`, or `unknown`. These are **proposed annotation metadata**, not new API enum values. Only assign writer-observed after inspecting the image; if the handwriting says `bird` but HTR emits `dird`, classify the recognition difference rather than claiming the writer reversed a letter. If no image or reliable reference is available, source remains unknown.

All arrows below mean **observed/transcribed form → candidate intended form**. Synthetic corruption runs in the opposite direction: candidate clean text → simulated observed form. Identity examples with no change must also be retained.

## 3. Category catalog

Category IDs join the descriptive table to the ML handoff table. Local labels are proposed dataset annotations and do not extend `correctionKind`. EN = English; RO = Romanian.

| Category ID / suggested label | Definition and illustrative examples | Language / possible source | Ambiguity and classification rule | Evidence status |
| --- | --- | --- | --- | --- |
| TX-01 `VISUAL_CONFUSION` | Similar glyphs or glyph groups without demonstrated reversal. `rn ↔ m`, `cl ↔ d`, `u ↔ n`, glyph-dependent `m ↔ w`. | EN/RO Latin script; handwriting shape, segmentation or HTR confusion. | A text pair does not prove a mirrored stroke. `rn/m` is many-to-one, not a simple letter substitution. Keep glyph-level evidence and context. | ILLUSTRATIVE; source attribution unknown without image; RO REVIEW REQUIRED. |
| TX-02 `ORIENTATION_REVERSAL` | Mirrored orientation in a verified glyph; `b/d`, `p/q`. Candidates `dird → bird` and RO `dine → bine` require source/context confirmation. | EN/RO; observed glyph orientation or recognizer confusion. | Verify the actual letter shape before calling it a reversal. `m/w` may involve rotation/shape variation and belongs in TX-01 unless an explicit transformation is verified. | RESEARCH CONTEXT for reversals, ILLUSTRATIVE pairs; RO REVIEW REQUIRED. |
| TX-03 `ADJACENT_TRANSPOSITION` | Two neighboring characters exchange order: `hte → the`; `acrte → carte`. | EN; RO. Could originate in writing, typing, or recognition order. | Require one adjacent swap in an aligned span. Nonadjacent movement or word-order change is not this category. Preserve competing alignments when repeated letters occur. | ILLUSTRATIVE; RO REVIEW REQUIRED; no measured frequency. |
| TX-04 `OMISSION` | A character/sequence is absent relative to a supported target: `frend → friend`; `frmos → frumos`. | EN; RO. Writing, weak/occluded strokes, or recognition loss. | A shorter valid word is not automatically incomplete. Record the missing sequence and position only when target alignment is supported. | ILLUSTRATIVE; RO REVIEW REQUIRED. |
| TX-05 `INSERTION` | An additional character/sequence appears: `boook → book`; `caarte → carte`. | EN; RO. Repetition in writing, duplicated segmentation, or HTR insertion. | Distinguish an inserted repeated letter from legitimate doubled letters, expressive spelling and names. Do not delete all repeats. | ILLUSTRATIVE; RO REVIEW REQUIRED. |
| TX-06 `SUBSTITUTION` | One aligned symbol is replaced by another without a more specific justified classification: `cot → cat`; `pat → pot`. | EN; RO. Spelling candidate or recognition difference. | Both pairs contain valid words. Context and source are required; never use these as unconditional correction rules. Prefer TX-01/02/09 when evidence supports a specific mechanism. | ILLUSTRATIVE; RO REVIEW REQUIRED. |
| TX-07 `PHONETIC_CANDIDATE` | A spelling plausibly follows sound rather than conventional spelling: `fone → phone`; proposed RO `ieu → eu`. | EN; RO. Possible orthographic choice, transcription, or recognizer output. | Requires language/context review; do not infer a cognitive cause. Dialect, quoted speech and names may be intentional. Several edit operations can form one candidate. | ILLUSTRATIVE and PROJECT HYPOTHESIS; RO REVIEW REQUIRED, especially `ieu`. |
| TX-08 `DIACRITIC_OMISSION` | Required diacritics absent: `scoala → școală` (two restorations), `in → în`, context-dependent `fata → fată`. | RO; intentional ASCII input, writing omission, image quality, keyboard or HTR limitations. | `fata` can correctly mean “the girl”; `fată` has a different grammatical form. Missing marks do not identify dyslexia. Do not strip diacritics to establish a “clean” target. | ILLUSTRATIVE; RO REVIEW REQUIRED; no prevalence claim. |
| TX-09 `DIACRITIC_SUBSTITUTION` | Wrong diacritic on a related base letter: proposed `mănă → mână`; context-dependent `â ↔ î`. | RO; spelling/keyboard choice or recognition. | `ă`, `â`, `î` are distinct letters. Position, lexeme, proper names and orthography matter. This is not Unicode canonical normalization. | ILLUSTRATIVE; RO REVIEW REQUIRED. |
| TX-10 `UNICODE_CANONICAL_VARIANT` | Canonically equivalent encodings: `s + U+0326 → ș (U+0219)`, `a + U+0306 → ă (U+0103)` under NFC. | RO; data encoding pipeline, not spelling. | Compare normalized representations only under an agreed policy. Retain original strings/offset maps. No reconstruction badge for a purely encoding-equivalent change. | TECHNICAL STANDARD; illustrative code-point examples. |
| TX-11 `LEGACY_DIACRITIC_VARIANT` | Legacy cedilla forms `ş/ţ` versus Romanian comma-below `ș/ț`. | RO; legacy encoding/font/keyboard or recognition. | These are different Unicode characters; NFC alone does not turn cedilla into comma-below. Language-specific conversion must be explicit, not applied indiscriminately to other languages. | TECHNICAL distinction; project normalization policy needs RO review. |
| TX-12 `RECOGNITION_UNCERTAIN` | HTR output differs from a human-verified image transcription, e.g. image `bird` → HTR `dird`, or image `școală` → HTR `scoala`; alternatively no reliable reading. | EN/RO; model, crop, blur, segmentation, illumination. | This is an origin/uncertainty layer, not a spelling diagnosis. Combine with an observable edit category when known. A low score alone does not establish the true token. | ILLUSTRATIVE; source comparison required; no ML accuracy claim. |

**Silent-letter clarification:** English final-e omission can be represented as TX-04 when supported, e.g. observed `hop` and candidate `hope` in a sentence where the writer confirms the latter. Both are words, so blind replacement is unsafe. Do not turn the issue's “dropped silent vowels” phrase into a universal EN/RO rule. Romanian examples and phonetic hypotheses require separate language validation.

## 4. Augmentation, post-processing, and schema mapping

The following are **PROJECT HYPOTHESES**, not validated training recipes. The current [schema enum](../contracts/document-extract-v1.schema.json) is exactly `NONE`, `MIRROR_REVERSAL`, `TRANSPOSITION`, `PHONETIC_SPELLING`, `DIACRITIC_RESTORATION`, `LOW_CONFIDENCE`. “Gap” means no faithful existing code is established; do not silently substitute `NONE` or `LOW_CONFIDENCE` for a known edit class.

| Category | Potential controlled augmentation | Post-processing consideration | Existing `correctionKind` relationship |
| --- | --- | --- | --- |
| TX-01 | Alter/localize similar glyph strokes or render paired glyph groups; retain literal labels. | Candidate set must account for segmentation and multi-character alignment; penalize unsupported replacements. | Gap for general visual confusion; `MIRROR_REVERSAL` only if TX-02 evidence holds. |
| TX-02 | Mirror a selected glyph crop with a verified resulting literal label; do not flip entire pages. | Keep identity candidate; use image/context evidence, not a universal b/d replacement. | `MIRROR_REVERSAL` when justified. |
| TX-03 | Swap one adjacent pair in text, then generate a matching image for literal recognition training. | Weighted edit-distance transposition candidate; resolve repeated-letter alignments and preserve case. | `TRANSPOSITION`. |
| TX-04 | Remove a selected glyph/sequence and update image and literal target consistently. | Generate insertion-to-reconstruct candidates only with language/context support; avoid expanding valid short words blindly. | Gap for general omission. |
| TX-05 | Add a repeated or plausible glyph to an image/text pair. | Consider deletion candidates but preserve legitimate doubles and names. | Gap for general insertion. |
| TX-06 | Replace one glyph using a declared confusion set. | Keep original as a candidate; context does not override clear source evidence. | Gap for generic substitution; use a specific enum only with that evidence. |
| TX-07 | Generate language-reviewed alternative spellings; image must depict that literal spelling. | Contextual candidates need native-language review; do not overcorrect dialect or quotations. | `PHONETIC_SPELLING` if agreed classification applies. |
| TX-08 | Remove selected diacritic strokes rather than flattening every RO word. | Restore only justified candidates; keep ambiguity in `fata/fată`, `in/în`. | `DIACRITIC_RESTORATION`. |
| TX-09 | Substitute a diacritic shape in matched image/text pairs. | Validate lexeme and orthographic context; never apply unrestricted â/î substitution. | Owner decision: does `DIACRITIC_RESTORATION` include substitutions? Otherwise gap. |
| TX-10 | Include canonically equivalent encoded test inputs. | Normalize at a declared stage; translate offsets. Not an image corruption or spelling correction. | `NONE` only if output is semantically unchanged under agreed normalization; preferably no correction annotation. |
| TX-11 | Include legacy encoded text fixtures separately from image augmentation. | Explicit RO-specific conversion with recorded provenance and offset map. | Normalization policy question; do not label it dyslexic writing or assume `DIACRITIC_RESTORATION`. |
| TX-12 | Controlled blur, lighting, crop and segmentation variants with a fixed human reference. | Permit abstention; distinguish recognition certainty from reconstruction plausibility. | `LOW_CONFIDENCE` for uncertainty only; specific edit code requires evidence. |

## 5. Annotation and adjudication procedure

1. Establish language/context, consent/license and source provenance. Separate an annotator's literal transcription from the model's `rawText`.
2. Record the original code points; inspect canonical and legacy normalization differences before assigning spelling labels. Unicode NFC composes canonically equivalent sequences; compatibility normalization has broader effects and is not interchangeable. [Unicode Normalization Forms](https://www.unicode.org/reports/tr15/)
3. Align literal and candidate strings without silently discarding punctuation, case, spaces or diacritics. State the offset unit and normalization stage. A displayed glyph may contain multiple code points.
4. Assign an observable edit class and independent origin. Prefer a specific justified class over generic substitution. For several changes, record an edit sequence/multiple local labels; the wire enum can carry only one value and needs owner agreement for composites.
5. Mark intended text as unknown or store multiple candidates when context cannot disambiguate. “Unchanged” is a valid candidate; annotators must not repair every unusual word.
6. Use a second language-competent annotator for ambiguous or Romanian examples; record agreement/disagreement and an adjudicator's rationale. Do not hide unresolved cases or convert consensus into proof of writer intent.
7. Release only reviewed examples for training/evaluation. Keep unresolved records in a separate analysis set. Document exclusions and whether the same writer/source appears elsewhere.

Suggested record fields (dataset guidance, **not an API object**): sample ID; language; consent/license reference; page/line region; source provenance; literal reference; model transcription; intended candidate(s); raw code points; normalized comparison form; offset convention; category labels; origin; ambiguity flag; annotators; adjudication note; evidence label; split; augmentation parent and operation.

### Worked classification examples

| Input and context | Classification decision | Do not conclude |
| --- | --- | --- |
| `hte` with confirmed intended `the` | TX-03, one adjacent h/t swap. Origin remains unknown without source. | That the writer has dyslexia. |
| `frmos` with confirmed RO `frumos` | TX-04, missing `u`; no faithful generic omission enum currently. | That `LOW_CONFIDENCE` means omission. |
| `scoala` with confirmed RO `școală` | TX-08 twice; preserve both changes and their ranges. | That ASCII input was unintended or clinically meaningful. |
| `fata` without sentence/source | Unresolved; preserve literal text. With confirmed context for `fată`, TX-08. | That the longer-marked form is always correct. |
| `s\u0326coala\u0306` versus `școală` | TX-10 canonical-equivalence handling; no spelling repair. | That normalization introduced a new intended word. |
| Image visibly says `bird`; HTR yields `dird` | TX-12 recognition origin, possible TX-01/02 candidate metadata based on evidence. | That the handwritten glyph was reversed. |

## 6. Synthetic-data and evaluation safeguards

Keep two learning objectives separate:

- **HTR literal recognition:** target the actual visible glyph sequence, including intentionally generated nonstandard forms. If a synthetic image depicts `hte`, the literal label is `hte`, not `the`.
- **Contextual reconstruction:** pair a literal sequence with an independently justified candidate, e.g. `hte → the`. Retain both targets so the service can expose honest raw and assisted modes.

Image degradation such as blur should normally preserve the underlying literal reference. A glyph-changing operation may change that reference and needs verification. Label parent samples and each transformation; do not generate implausible mirrored whole pages or assume a typed font reproduces real handwriting variability.

Use configurable, recorded augmentation mixes; no percentages are specified here. Include unchanged samples, valid-word ambiguities, names, EN/RO text and mixed-language material where consented. Split by writer/source before augmentation so siblings do not leak across train/validation/test sets. Keep a real, held-out set distinct from synthetic evaluation. Dataset licensing, consent, and language coverage must be verified by #64; mention of IAM/GNHK in #64 is not permission or proof of RO coverage.

Post-processing may compare identity and alternative candidates with edit operations and context, but weights need validation rather than clinical labels. Measure literal CER/WER separately from reconstructed output, stratified by language and category. Report introduced errors/overcorrections and abstentions as well as improvements. Measure confidence calibration only if a probability-like interpretation will be exposed. Benchmark execution belongs to #64's continuation, not this document.

## 7. Acceptance and unresolved handoff

| Requirement ID | Acceptance target | Verification / current status |
| --- | --- | --- |
| T62-01 | Each category defines language, example, possible origin, ambiguity, local label, augmentation, post-processing, schema relation and evidence. | Review both joined catalog tables; dataset application NOT TESTED. |
| T62-02 | No example is labeled high-frequency, diagnostic, or a calibrated correction rule without specific evidence. | Editorial/source review; empirical frequency validation NOT TESTED. |
| T62-03 | Human literal reference, model transcription and intended candidate remain distinguishable. | Review sample annotation records with #64; annotation trial NOT TESTED. |
| T62-04 | EN/RO ambiguities and Unicode variants have explicit non-correction outcomes; every schema gap is retained. | Walk the worked examples with language/API owners; native-language adjudication NOT TESTED. |
| T62-05 | Augmentation preserves the intended training target and split provenance; no probability/weight is presented as established. | Review a small proposed batch before training; ML evaluation NOT TESTED. |

Open decisions: #64/#67 must agree composite-category mapping, omission/insertion/substitution handling, confidence provenance, offsets and normalization. A Romanian-language reviewer is needed before promoting RO examples to a validated dataset. None blocks delivering this transparent taxonomy; they block claiming validated frequencies, automated correction safety, or interoperable new enum values.

For UI use, follow [supportive reconstruction feedback](reconstruction-feedback.md): category labels are developer/annotation metadata, not judgments shown to readers. This document changes neither the [existing shared schema](../contracts/document-extract-v1.schema.json) nor teammates' use-case wording.
