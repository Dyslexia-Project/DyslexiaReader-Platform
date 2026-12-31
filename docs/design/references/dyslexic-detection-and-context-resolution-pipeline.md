# Dyslexic Error Detection & Contextual Resolution Pipeline — Literature Review & Architecture Guide

**Scope:** Technical research reference for `DyslexiaReader-Platform/ml-service` (Issue `#64` / `#77`), focusing on how an end-to-end OCR/HTR post-processing pipeline **detects** dyslexic & recognition errors (non-word, real-word, and word-boundary) and **resolves** intended words safely from context without over-correcting.

Complements [handwriting-detection-literature-review.md](handwriting-detection-literature-review.md) and [dyslexic-handwriting-taxonomy.md](../dyslexic-handwriting-taxonomy.md).

---

## 1. End-to-End Pipeline Architecture (Research Blueprint)

```text
[ Literal HTR Output + Per-Token Visual Confidence ]
                       │
                       ▼
┌──────────────────────────────────────────────────────────┐
│ Stage 1: Multi-Signal Error Detection & Localization     │
│  • Non-word (OOV) + low HTR confidence tokens            │
│  • Real-word anomaly detection (ELECTRA / Soft-Mask)     │
│  • Word-boundary detection (merges + splits)             │
└──────────────────────────────────────────────────────────┘
                       │ flagged spans (keep unflagged literal!)
                       ▼
┌──────────────────────────────────────────────────────────┐
│ Stage 2: Constrained Candidate Generation                │
│  • SymSpell delete-neighborhood (weighted Damerau-Lev)   │
│  • Phonetic index (Double Metaphone EN / G2P RO)         │
│  • Visual confusion & RO diacritic peers (b/d, rn/m, ș)  │
│  • Split & merge span candidates                         │
└──────────────────────────────────────────────────────────┘
                       │ bounded candidate set C(x)
                       ▼
┌──────────────────────────────────────────────────────────┐
│ Stage 3: Two-Pass Contextual Resolution                  │
│  • Pass 1: Resolve high-certainty OOV/diacritic errors   │
│            (prevents multi-error context poisoning)      │
│  • Pass 2: Score real-word & ambiguous spans via         │
│            PLL-word-l2r Masked-LM (INT8 ONNX)            │
│  • Optional fallback: ByT5-small only for zero-cand OOVs │
└──────────────────────────────────────────────────────────┘
                       │ top candidate c* + ΔPLL margin
                       ▼
┌──────────────────────────────────────────────────────────┐
│ Stage 4: Calibrated Selective Prediction & Abstention    │
│  • Fuse [HTR conf, edit/phonetic cost, ΔPLL margin]      │
│  • Temperature scaling + asymmetric over-correction gate │
│  • If CalibratedConf >= τ → Assisted span (reversible)   │
│  • Else → Abstain (preserve Literal rawText unchanged)   │
└──────────────────────────────────────────────────────────┘
```

---

## 2. Error Detection: Non-Word, Real-Word & Word-Boundary Errors

Traditional spell-checkers only catch **non-word errors** (`hte`, `dird`, `sckool`). Dyslexic writing introduces three harder classes that require distinct detection signals:

| Error Class | Examples (EN / RO) | Why Simple Lexicon Lookup Fails | Research-Backed Detection Method |
| --- | --- | --- | --- |
| **1. Non-word phonetic / visual** | `infeckshos → infectious`, `dird → bird`, `frmos → frumos` | Multi-edit distance (>2) misses phonetic spellings; raw edit distance ignores visual confusions (`b/d`, `rn/m`). | OOV lookup + low HTR CTC/decoder log-prob + phonetic key index. |
| **2. Real-word spelling errors (RWSE)** | `form → from`, `quiet → quite`, `their → there`, `fata → fată/față`, `in → în` | Every token is a valid dictionary word, so dictionary-only detectors have 0% recall. | **ELECTRA Replaced Token Detection (RTD)** or **Soft-Masked BERT** detection network flagging tokens whose contextual probability is abnormally low relative to confusable peers. |
| **3. Word-boundary errors (Merges & Splits)** | Merge: `alot → a lot`, `thedog → the dog`<br>Split: `com puter → computer`, `bi se rică → biserică` | Single-token pipelines cannot see across spaces; splits often produce two short valid words (`to` + `get` + `her`, `in` + `to`). | Adjacent-bigram span check (`w_i + w_{i+1}` in lexicon) + **GECToR-style sequence tagging** (`KEEP`, `MERGE_NEXT`, `SPLIT`, `REPLACE`) preserving exact offsets. |

### Key Detection Architectures from Literature
- **ELECTRA (*Clark et al., ICLR 2020*):** Pretrained specifically on *Replaced Token Detection* (discriminating original vs. substituted tokens across every position simultaneously). Ideal lightweight Stage-1 detector for real-word errors and OCR glitches in a single forward pass.
- **Soft-Masked BERT (*Zhang et al., ACL 2020*):** Pairs a lightweight BiGRU **Detection Network** (emitting per-token error probability $p_i \in [0, 1]$) with a BERT **Correction Network** using soft-masked input embeddings $e'_i = p_i e_{\text{mask}} + (1 - p_i) e_i$. Directly prevents over-correcting confident tokens while letting BERT focus on errors.
- **GECToR (*Omelianchuk et al., BEA/ACL 2020*):** Frames correction as fast iterative token-level tagging (`KEEP`, `DELETE`, `APPEND`, `REPLACE`, `MERGE`, `SPLIT`). Up to 10× faster than seq2seq with straightforward INT8 ONNX export and exact character-span alignment.

---

## 3. Candidate Generation: Generalizing Beyond Hardcoded Rules

In the current `ml-service/ml_core/candidate_generator.py`, candidate generation combines:
1. SymSpell delete-neighborhood (`MAX_DELETE_DIST = 2`)
2. Hand-authored fragment rules (`_DYSLEXIC_RULES`) and whole-word bridges (`_WHOLE_WORD_BRIDGES`, e.g., `"mishraboll": "miserable"`)
3. Small curated real-word confusable sets (`her/hair/hear/here`, RO diacritic equivalence classes)

### Research-Backed Upgrades for Recall & Generalization
1. **Phonetic Lexicon Indexing (Replaces brittle whole-word bridges):**
   - **English:** Index the lexicon with **Double Metaphone** (primary + secondary phonetic codes) or lightweight G2P phoneme keys. Captures 3–4 edit phonetic misspellings (`nolij → knowledge`, `fysics → physics`, `mishraboll → miserable`) in $O(1)$ lookup without hardcoding individual words.
   - **Romanian:** Romanian orthography is highly phonemic (~1:1 grapheme-to-phoneme with deterministic rules for `ce/ci/che/chi/ge/gi/ghe/ghi`, `x→ks/gz`, `â/î`, `ș/ț`). A compact ~40-line Romanian phonetic normalizer generates high-recall phonetic keys for dyslexic Romanian writing automatically.
2. **Bidirectional Split + Merge Span Candidates:**
   - `postprocessor.py` already handles **merged words** (`alot → a lot`). Add **split-word merging** by testing adjacent pairs `(w_i, w_{i+1})` whenever either token is OOV, short, or flagged by the detector, keeping the joined candidate `w_i + w_{i+1}` only if it is in-lexicon and beats the split pair in contextual LM scoring.
3. **Dynamic Confusion-Matrix Weights:**
   - Keep `postprocessor.py`'s dyslexia-weighted edit costs (`_COST_MIRROR`, `_COST_TRANSPOSITION`, `_COST_DIACRITIC`, `_COST_PHONETIC`), and add multi-character OCR visual confusions (`rn↔m`, `cl↔d`, `vv↔w`, `ii↔u`) directly into the weighted edit table (category `TX-01`).

---

## 4. Context Resolution: Solving Multi-Error & Subword Biases

`ml-service/ml_core/contextual_reranker.py` currently uses an INT8 ONNX `distilbert-base-multilingual-cased` Masked-LM scoring up to 4 subwords per slot with ±20 words of context. Literature highlights **three critical refinements** for dyslexic text:

### 4.1 Multi-Error Context Poisoning → Two-Pass Iterative Resolution
- **Problem:** A dyslexic sentence frequently contains **multiple errors in the same clause** (e.g., *"The dird flew over hte sckool"*). When scoring `dird` in a single pass, the unfixed neighbors `hte` and `sckool` corrupt BERT's bidirectional attention representations.
- **Solution (2-Pass Resolution):**
  - **Pass 1 (High-certainty anchor pass):** Resolve unambiguous non-word errors with a single dominant low-cost lexicon/phonetic candidate (e.g., `hte → the`, `sckool → school`).
  - **Pass 2 (Contextual disambiguation pass):** Re-score ambiguous non-words, real-word confusables (`fata/fată/față`, `form/from`), and boundary splits/merges using the Pass-1 cleaned context.
  - Matches Soft-Masked BERT / iterative GECToR gains at minimal extra CPU latency.

### 4.2 Multi-Subword Length Bias → `PLL-word-l2r` Scoring
- **Problem:** In multilingual WordPiece (`distilbert-base-multilingual-cased`), common English words often tokenize into 1 subword while Romanian inflected/diacritic words tokenize into 2–4 subwords. Masking all subwords simultaneously assumes conditional independence among subwords, systematically penalizing multi-subword candidates.
- **Solution (*Kauf & Ivanova, ACL 2023*):** Score multi-subword candidates with **left-to-right Pseudo-Log-Likelihood (`PLL-word-l2r`)** — revealing preceding subwords of the candidate while masking the current and remaining subwords — or use a dedicated monolingual Romanian BERT (`bert-base-romanian-cased-v1` quantized to INT8) when `language == ro-RO`, which cuts Romanian subword fragmentation sharply.

### 4.3 Optional Constrained Seq2Seq Fallback (`ByT5-small`)
- **Problem:** No finite SymSpell/phonetic rule set catches 100% of severely distorted dyslexic spellings (e.g., 4+ edits + dropped syllables).
- **Solution:** Keep the fast lexicon + Masked-LM reranker as the primary path (95%+ of tokens, zero hallucination, sub-50ms CPU). Invoke a fine-tuned byte-level **`ByT5-small`** (or small mT5) **only** on isolated OOV spans that return zero viable lexicon candidates, strictly gated by an edit-distance + phonetic-similarity + calibrated-confidence check.

---

## 5. Confidence Calibration & Selective Abstention (Preventing Over-Correction)

In assistive reading for dyslexic users, **over-correction is worse than abstention**: altering a user's valid proper noun, dialect word, or intended Romanian form (`fata` = *the girl* → `fată` = *girl*) erodes trust and distorts meaning.

### Multi-Signal Calibrated Selector
Instead of relying on uncalibrated heuristic thresholds (`_KEEP_CONFIDENCE = 0.70`, `_MERGED_WORD_MIN_MARGIN = log(5)`), combine three normalized signals into a calibrated acceptance probability:

$$s(x, c^*) = w_1 \cdot (1 - p_{\text{HTR}}(x)) + w_2 \cdot \Delta\text{PLL}(c^*, x) - w_3 \cdot \text{Cost}_{\text{edit+phon}}(x, c^*) + b$$

$$P(\text{accept}) = \sigma\!\left(\frac{s(x, c^*)}{T}\right)$$

1. **Visual HTR uncertainty** $(1 - p_{\text{HTR}}(x))$: If the HTR recognizer had low character confidence on the token, optical confusion (`TX-01`/`TX-12`) is more likely.
2. **Contextual LM margin** $\Delta\text{PLL} = \text{PLL}(c^*) - \text{PLL}(x)$: Always require a positive *margin* over keeping the literal token $x$ (never pick $c^*$ solely on raw score).
3. **Orthographic + phonetic distance** $\text{Cost}_{\text{edit+phon}}(x, c^*)$: Prevents high-prior LM words from overriding visually and phonetically unrelated tokens.
4. **Post-hoc Temperature Scaling ($T$) & Asymmetric Threshold ($\tau$):** Fit $T$ on a held-out EN/RO validation set to minimize Expected Calibration Error (ECE), and set $\tau$ using **asymmetric cost** (penalizing false-positive over-corrections 3–5× more than missed corrections).

### Decision Policy (Aligned with `reconstruction-feedback.md`)
- **$P(\text{accept}) \ge \tau_{\text{high}}$:** Apply in **Assisted Mode** with explicit `correctionKind` badge and 1-click **Revert to Literal**.
- **$\tau_{\text{suggest}} \le P(\text{accept}) < \tau_{\text{high}}$:** Keep **Literal** text intact; optionally attach a non-intrusive `LOW_CONFIDENCE` suggestion candidate for manual review.
- **$P(\text{accept}) < \tau_{\text{suggest}}$:** **Abstain completely** (keep Literal `rawText`, zero annotation noise).

---

## 6. Evaluation Metrics for the Full Pipeline

Evaluate every change via `ml-service/training/benchmark.py --ablate-reranker` on writer-split EN + RO held-out sets using:

| Metric | What It Measures | Target Direction |
| --- | --- | --- |
| **Literal CER / WER** | Faithfulness of raw HTR before post-processing | Lower (must not silently autocorrect) |
| **Reconstructed WER** | End-to-end word accuracy in Assisted Mode | Lower |
| **Over-Correction Rate (False Positive %)** | % of originally correct tokens wrongly modified | **Near 0% (primary safety gate)** |
| **Conditional Precision (Accepted Subset)** | Accuracy strictly on tokens where the pipeline did *not* abstain | High (e.g., ≥ 92–95%) |
| **Risk-Coverage AUC (RC-AUC)** | Quality of confidence calibration across abstention thresholds $\tau$ | Lower risk at high coverage |
| **Stratified F1 by Error Class** | Separate F1 for non-word, real-word (RWSE), splits/merges, and RO diacritics (`ă â î ș ț`) | Balanced across EN & RO |

---

## 7. Concrete Priority Upgrades for `ml-service`

1. **Add Phonetic Indexing in `candidate_generator.py`:** Add EN Double Metaphone + deterministic RO phonetic key index over `lexicon_for()` to replace hardcoded `_WHOLE_WORD_BRIDGES`.
2. **Add Split-Word Merging in `postprocessor.py`:** Complement the existing merged-word splitter with adjacent-token merge scoring (`com puter → computer`) gated by LM margin.
3. **Implement 2-Pass Contextual Reranking + `PLL-word-l2r` in `contextual_reranker.py`:** Resolve high-confidence OOVs in Pass 1 before scoring real-word/diacritic ambiguities in Pass 2, and fix multi-subword scoring bias for Romanian.
4. **Calibrate Thresholds & Track Risk-Coverage in `training/benchmark.py`:** Fit logistic/temperature weights `(w1, w2, w3, T, τ)` on held-out EN/RO validation data and report **Over-Correction Rate** + **RC-AUC** alongside WER.
5. **Evaluate a Dedicated RO Reranker / ELECTRA Detector:** Benchmark INT8 `bert-base-romanian-cased-v1` for `ro-RO` diacritic/RWSE resolution and an ELECTRA-small RTD head for general real-word error detection.

---

## 8. Key References

- **Zhang, S. et al. (2020).** *Spelling Error Correction with Soft-Masked BERT.* ACL 2020.
- **Omelianchuk, K. et al. (2020).** *GECToR — Grammatical Error Correction: Tag, Not Rewrite.* BEA / ACL 2020.
- **Clark, K. et al. (2020).** *ELECTRA: Pre-training Text Encoders as Discriminators Rather Than Generators.* ICLR 2020.
- **Kauf, C. & Ivanova, A. (2023).** *A Better Way to Do Masked Language Model Scoring (`PLL-word-l2r`).* ACL 2023.
- **Xue, L. et al. (2022).** *ByT5: Towards a Token-Free Future with Pre-trained Byte-to-Byte Models.* TACL 2022.
- **Dyslexic Spelling, Real-Word Error & Selective Post-OCR Literature (2022–2025):** Phonological confusion-set Transformers, joint word-boundary split/merge modeling, and calibrated selective prediction / asymmetric risk minimization for OCR post-correction.
