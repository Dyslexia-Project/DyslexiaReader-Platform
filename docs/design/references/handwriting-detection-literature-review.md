# Handwriting Detection, Dyslexic HTR & Romanian Diacritics — Literature Review

**Scope:** Research reference for `DyslexiaReader-Platform/ml-service` (Issue `#64` / `#77`), complementing [dyslexic-handwriting-taxonomy.md](../dyslexic-handwriting-taxonomy.md). Summarizes peer-reviewed literature across text-line detection, dyslexic Handwritten Text Recognition (HTR), Romanian diacritics restoration, post-HTR error correction, and handwriting-based dyslexia screening, mapped directly to the existing `ml-service` codebase.

---

## 1. Executive Summary & Codebase Alignment

| Pipeline Stage | Current `ml-service` Implementation | Research Consensus (2019–2026) | Key Gap / Opportunity |
| --- | --- | --- | --- |
| **Line Detection / Segmentation** | Classical horizontal projection + valley splitting (`ml_core/preprocessing.py`) + optional PP-OCRv6 detector (`training/download_ppocrv6.py`) | **CRAFT** (curved/waving lines) and **DBNet/DBNet++** (fast polygon segmentation over ruled paper) vastly outperform projection profiles on skewed/curved phone photos. | Wire the DBNet/PP-OCRv6 detector (or CRAFT) as a fallback/primary path when curved lines or overlapping descenders break `segment_lines()`. |
| **Literal HTR** | `trocr_onnx.py` (ViT + RoBERTa BPE), `crnn.py` (BiLSTM-CTC), `ppocr_v6_onnx.py` (CTC) | Standard **TrOCR** and **VLMs** suffer from the **"Autocorrect Trap"**: subword decoders silently normalize reversals (`b/d`) and phonetic spellings. **E-TrOCR (2025)** solves this via character-level tokenization + two-stage fine-tuning. | Keep CTC (`CRNN`/`PP-OCRv6`) or character-tokenized `E-TrOCR` for **Literal Mode** (`rawText`) so `train_trocr.py` does not erase writer-observed spellings before post-processing. |
| **Contextual Reconstruction & RO Diacritics** | `candidate_generator.py` + local INT8 ONNX Masked-LM (`contextual_reranker.py`) + `postprocessor.py` | **Compound error correction** works best with constrained candidate generation (edit + phonetic distance) reranked by a localized neural LM or byte-level seq2seq (`ByT5` / Romanian BERT / mT5), avoiding VLM hallucination. | Current two-stage separation already matches best-practice literature; add Romanian diacritic-aware evaluation and protect `ă â î ș ț` during line cropping. |
| **Dyslexia Screening** | Explicitly out of scope (non-diagnostic boundary in `dyslexic-handwriting-taxonomy.md`) | CNN/ViT classifiers report ~90–96% on small private cohorts, but **Treiman et al. (2014)** shows reversals alone are not diagnostic and public clinical datasets are scarce. | Keep `ml-service` strictly assistive (reading/transcription), never diagnostic. |

---

## 2. Deep Dive 1 — Text Line Detection & Segmentation (`CRAFT` vs. `DBNet++` vs. Projection Profiles)

### Why current `preprocessing.py` struggles on real notebook photos
`ml-service/ml_core/preprocessing.py` currently performs:
1. Shadow removal + adaptive thresholding (`remove_shadows`, `_ink_mask`)
2. Global deskew via projection score (`deskew_image`, `±15°`)
3. Morphological ruled-line suppression (`_ruled_line_mask`, `inpaint_ruled_lines`)
4. Horizontal projection profiling + valley splitting (`segment_lines`, `_split_tall_band_by_valleys`)

This pipeline is fast, CPU-friendly, and works cleanly on flat, well-aligned scans. However, HTR segmentation literature consistently identifies three failure modes of horizontal projection profiles on real smartphone photos of notebooks:
- **Curved / warped baselines:** Book-binding curvature or drifting child handwriting causes adjacent lines to overlap horizontally, erasing valleys in the projection histogram.
- **Touching ascenders & descenders:** Vertical loops (`g`, `y`, `p`, `l`, `f`) and tall Romanian diacritics (`ă`, `â`, `î`, `ș`, `ț`) bridge adjacent lines into one merged band.
- **Multi-column layouts & margin annotations:** Global horizontal projections merge side notes with main body lines.

### Architectural Comparison: CRAFT vs. DBNet++

| Dimension | **CRAFT** (*Baek et al., CVPR 2019*) | **DBNet / DBNet++** (*Liao et al., AAAI 2020 / TPAMI 2022*) |
| --- | --- | --- |
| **Core Mechanism** | Predicts **character region heatmaps** + **inter-character affinity scores**, linking adjacent glyphs bottom-up into arbitrarily shaped polygons. | Embeds **Differentiable Binarization** inside a segmentation FPN backbone, learning adaptive per-pixel thresholds end-to-end. |
| **Curved / Waving Notebook Lines** | **Best-in-class.** Bottom-up character affinity naturally traces wavy, slanted, or bent handwritten lines without assuming straight rows. | **Strong** with polygon contour extraction, though extreme line-to-line touching can occasionally merge polygons without careful shrink-ratio tuning. |
| **Ruled Paper & Gridlines** | Good, especially with weak-supervision fine-tuning on handwritten pages. | **Excellent.** Adaptive threshold maps cleanly reject faint printed notebook rules, gridlines, and shadows. |
| **Speed & ONNX Footprint** | Moderate (VGG16-BN backbone is heavier on CPU). | **Very fast** (MobileNetV3 / ResNet-18 FPN — standard detector in **PaddleOCR / PP-OCR** and **DocTR**, runs in tens of ms on CPU via ONNX Runtime). |
| **Line Rectification** | Pair curved polygons with Thin-Plate Spline (TPS) unwarping before feeding to `TrOCR`/`CRNN`. | Pair polygons with affine/perspective rectification before recognition. |

### Practical Recommendation for `ml-service`
1. **Short term (lowest effort, already scaffolded):** Wire the optional **PP-OCRv6 DBNet detector** (`download_ppocrv6 --with-detector`) into `preprocessing.py` as an automatic detector mode for camera photos, falling back to `segment_lines()` when detector weights are absent.
2. **Medium term (hard curved notebooks):** Add optional polygon unwarping (TPS / min-area-rect rotation per line) and evaluate **CRAFT** or **DocTR DBNet-ResNet50** on **GNHK** (camera-captured notebook photos) where global deskew fails.
3. **Diacritic crop padding:** Increase vertical top/bottom padding slightly on line polygons so detached Romanian marks (`ă`, `â`, `î`, `ș`, `ț`) are never sliced off before recognition.

---

## 3. Deep Dive 2 — Dyslexic HTR & `E-TrOCR` Fine-Tuning

### The "Autocorrect Trap" in TrOCR & VLMs
- **TrOCR** (*Li et al., AAAI 2023*) pairs a Vision Transformer (ViT / BEiT) encoder with an autoregressive RoBERTa text decoder. It outperforms older CRNNs on clean adult benchmarks (**IAM**), **but its BPE subword decoder carries strong English language priors**. When a dyslexic writer writes a reversed letter (`dird`) or phonetic spelling (`fone`), standard TrOCR (and general VLMs like GPT-4o / Claude / Qwen2.5-VL in 2025–2026 benchmarks) silently "fixes" it during decoding.
- That silent rewrite breaks DyslexiaReader's core contract in [dyslexic-handwriting-taxonomy.md](../dyslexic-handwriting-taxonomy.md): **Literal transcription (`rawText`) must remain faithful to what is visibly written**, so the user can transparently toggle between **Literal** and **Assisted** modes and accept/revert reconstructions.

### How Extended-TrOCR (`E-TrOCR`, 2025–2026) Solves It
Introduced by *Rangasrinivasan, Suresh, Setlur, Jayaraman & Govindaraju (Univ. at Buffalo, ICDAR/Springer 2025–2026)* specifically for children's and dyslexic/dysgraphic handwriting:

1. **Two-Stage Training Curriculum:**
   - **Stage 1 (General HTR Pretraining):** Initialize from standard adult HTR checkpoints (trained on IAM / printed+handwritten synthetic corpora) to learn stroke geometry and visual attention.
   - **Stage 2 (Domain Fine-Tuning):** Fine-tune on irregular/child handwriting lines with conservative learning rates so ViT visual features adapt to uneven baselines, variable pressure, and crowding without catastrophic forgetting.
2. **Character-Level Tokenization:**
   - Replaces RoBERTa's subword BPE tokenizer with a **strict character-level tokenizer**, suppressing subword dictionary autocorrection so the decoder transcribes visible glyph sequences faithfully.
3. **Extended Orientation-Aware Alphabet (~220 tokens):**
   - Explicitly expands the output vocabulary beyond plain ASCII to represent mirrored/inverted glyphs (e.g., reversed `b/d`, `p/q`, inverted `u/n`) when annotated, rather than collapsing them into standard letters.

### Actionable Fine-Tuning Recipe for `ml-service/training/train_trocr.py`
Currently, `train_trocr.py` loads `TrOCRProcessor.from_pretrained(name)` (subword BPE) for real runs and only builds a small custom byte-level BPE tokenizer in `_smoke_checkpoint()`. To align with `E-TrOCR`:

| Parameter / Step | Recommended Setup | Rationale |
| --- | --- | --- |
| **Tokenizer** | Character-level tokenizer covering EN + RO Unicode NFC (`a-z`, `A-Z`, `0-9`, punctuation, `ă â î ș ț Ă Â Î Ș Ț`) | Eliminates subword autocorrection on dyslexic spellings AND guarantees single-token Romanian diacritics (no broken multi-byte BPE splits). |
| **Encoder Freeze Warmup** | Freeze ViT encoder for first 1–2 epochs while training the newly initialized character decoder embeddings/head; then unfreeze all layers. | Prevents large random decoder gradients from destroying pretrained ViT stroke features. |
| **Optimizer & LR** | `AdamW` ($\beta_1=0.9, \beta_2=0.999$, weight decay `0.01`), cosine decay with 5–10% linear warmup; LR `2e-5`–`5e-5` (encoder `1e-5`, decoder `5e-5`). | Standard stability window for VisionEncoderDecoder fine-tuning on smaller domain corpora. |
| **Effective Batch Size** | `16–32` via gradient accumulation; label smoothing `0.05–0.1` (optional). | Balances memory limits on high-res ViT patches with stable cross-attention updates. |
| **Domain Augmentations** (`training/augmentations.py`) | Elastic deformation, local affine shear/slant, uneven illumination gradients, paper grain/ruled-line overlays, mild Gaussian/motion blur, eraser smudges. **Split by writer BEFORE augmenting.** | Simulates phone photos & irregular motor control without leaking writer siblings across train/test splits. |
| **Literal vs. Assisted Separation** | Train HTR strictly on **literal visible targets** (`hte` → `hte`). Train/evaluate reconstruction (`hte` → `the`) separately in `candidate_generator.py` + `contextual_reranker.py`. | Prevents conflating optical recognition errors (`TX-12`) with spelling candidates (`TX-02`–`TX-09`). |
| **Export** | Keep existing ONNX + dynamic INT8 quantization (`_export_onnx(..., quantize_int8=True)`) and benchmark FP32 vs. INT8 CER on held-out real photos. | Validates quantization doesn't degrade fine diacritic discrimination (`a` vs. `ă` vs. `â`). |

---

## 4. Deep Dive 3 — Romanian HTR & Diacritics Restoration (`ă â î ș ț`)

### Why Romanian HTR Is Uniquely Difficult
Romanian uses five distinct diacritical letters (`ă`, `â`, `î`, `ș`, `ț`). Literature on Romanian HTR and NLP highlights four recurring failure modes:
1. **Tiny marks lost in noise or cropping:** Breves (`ă`), circumflexes (`â`, `î`), and comma-below marks (`ș`, `ț`) are only a few pixels tall; shadow removal, aggressive binarization, or tight line-crop boxes frequently erase them.
2. **Grammatical & semantic ambiguity:** Omitting or swapping a single mark changes meaning or definiteness (*fată* = girl, *fata* = the girl, *față* = face; *cană* = cup, *cana* = the cup; *in* = flax vs. *în* = in). Blind dictionary replacement is therefore unsafe without sentence context.
3. **Unicode fragmentation (`TX-10` & `TX-11`):**
   - Decomposed combining marks (`s + U+0326`) vs. NFC precomposed (`ș`, `U+0219`).
   - Legacy cedilla forms (`ş U+015F`, `ţ U+0163`) vs. standard Romanian comma-below (`ș U+0219`, `ț U+021B`). NFC normalization alone does **not** convert cedilla to comma-below.
4. **Scarcity of modern Romanian handwriting datasets:** Most published Romanian HTR work targets historical/archival corpora (e.g., 19th-century Romanian Transitional Script, Transkribus ego-documents like *Jurnalul lui Dumitru Nistor*) rather than modern student notebooks.

### State-of-the-Art Two-Stage Solution from Literature
Published Romanian NLP/HTR work converges on a **two-stage architecture** that aligns directly with `ml-service`:

1. **Stage 1 — Diacritic-Preserving Visual Recognition:**
   - Normalize all training/inference labels explicitly: **Unicode NFC + RO-specific cedilla→comma-below (`ş→ș`, `ţ→ț`)** applied only for `ro-RO` / `bilingual-en-ro` (preserving original offsets for UI attribution).
   - Ensure the CTC dictionary (`ppocr_v6_onnx.py` `dict.txt`, `crnn.py` charset) and TrOCR character tokenizer **explicitly include all 10 upper/lowercase Romanian diacritics** (`ă â î ș ț Ă Â Î Ș Ț`).
   - In `preprocessing.py`, preserve subtle gray pencil marks (already started via `max_rule_intensity=10`) and add slightly wider vertical padding around detected lines so top/bottom diacritics stay intact.
2. **Stage 2 — Contextual Transformer Diacritics Restoration:**
   - Studies evaluating **Romanian BERT (`dumitrescustefan/bert-base-romanian-cased-v1`)**, **mBERT / XLM-RoBERTa**, and **mT5 / ByT5** on diacritic-stripped corpora (Romanian Wikipedia, parliamentary debates *PAR*, OpenCrawl) show bidirectional Transformers resolve context-dependent pairs (`fata/fată/față`, `in/în`) far better than n-grams or LSTMs.
   - **Direct fit for `ml-service`:** Your existing local INT8 ONNX Masked-LM (`contextual_reranker.py`) already scores candidate tokens in sentence context! Key improvements to validate via `training/benchmark.py --ablate-reranker`:
     - Ensure `candidate_generator.py` generates **both identity (`fata`) and diacritic-restored (`fată`, `față`) candidates** with conservative thresholds so ambiguous standalone words stay literal when context is insufficient.
     - Verify the multilingual Masked-LM tokenizer preserves Romanian diacritics cleanly without splitting common words into noisy subwords; if RO restoration accuracy lags EN, evaluate a dedicated Romanian BERT INT8 ONNX reranker for `language=ro-RO`.

---

## 5. Post-HTR Compound Error Correction & Dyslexia Screening Caveats

### Post-HTR Compound Error Correction
- Dyslexic handwriting produces **compound errors**: cognitive/phonetic spelling variants (`fone`, `enviroment`, `hte`) stacked on top of optical recognition errors (`rn↔m`, `cl↔d`).
- Recent post-OCR correction studies show:
  - **Byte-level models (`ByT5`)** and **constrained hybrid pipelines** (probabilistic dictionary + phonetic similarity via Soundex/Metaphone + localized neural LM context window ~50–128 chars) beat zero-shot frontier LLMs on CER/WER reduction while preventing hallucinations and preserving intentional vocabulary/proper names.
  - Always track **Over-Correction Rate** (valid original words wrongly altered) alongside CER/WER improvement.

### Dyslexia Screening *from* Handwriting (Clinical Boundary)
- Recent 2023–2025 surveys evaluate CNNs (`ResNet-18/50`, `VGG16`, `MobileNetV2`), hybrid `CNN+SVM/RF`, `Positional-LSTM-Attention` (*DysDiTect*), and `ViTs` with **Grad-CAM** explainability for screening dyslexia from handwriting images (~90–96% accuracy on small private clinical/school datasets).
- **Why DyslexiaReader must NOT ship a diagnostic classifier:**
  - **Treiman et al. (2014)** demonstrated that letter reversals alone do not reliably predict later reading disability.
  - Public benchmark datasets are heavily constrained by child-privacy laws (GDPR/COPPA), leading many published classifiers to overfit small institutional cohorts or synthetic NIST SD-19 augmentations.
  - Maintaining strict separation between **assistive transcription/reading** and **clinical diagnosis** remains an essential ethical and regulatory safeguard.

---

## 6. Key Datasets & Evaluation Protocol

| Dataset | Contents | Primary Role in DyslexiaReader |
| --- | --- | --- |
| **IAM Handwriting Database** | Clean scanned English adult lines/sentences | Stage-1 HTR pretraining & clean baseline CER/WER |
| **GNHK** | Camera-captured unconstrained English notebook pages (angles, shadows, ruled paper) | Realistic evaluation of `preprocessing.py` line detection & phone-photo Upload Studio |
| **RIMES / READ** | French forms & archival manuscripts | Multi-script & degraded-ink generalization benchmarks |
| **Romanian Text Corpora (RO-Wiki, PAR)** | Clean diacritic-rich Romanian sentences | Synthetic diacritic-stripping benchmarks for `contextual_reranker.py` |
| **Consented EN/RO Writer-Split Held-Out Set** | Real student/adult notebook photos with adjudicated literal + intended labels | Required final evaluation gate (no synthetic siblings leaking across train/val/test) |

**Required Dual Metrics (per `dyslexic-handwriting-taxonomy.md` §6):**
1. **Literal HTR:** `Literal CER` / `Literal WER` (measures fidelity to visible handwriting — verifies no silent autocorrect).
2. **Assisted Reconstruction:** `Reconstructed WER`, **Over-Correction Rate** (valid words wrongly changed), **Abstention Rate**, and **RO Diacritic F1** (`ă`, `â`, `î`, `ș`, `ț`), stratified by language (`en-US` / `ro-RO` / `bilingual-en-ro`).

---

## 7. Concrete Engineering Roadmap for `ml-service`

1. **Line Detection Upgrade:** Wire the optional **PP-OCRv6 DBNet** detector (`download_ppocrv6 --with-detector`) into `preprocessing.py` with per-line deskew and generous vertical diacritic padding; benchmark against `segment_lines()` on camera-captured notebook photos (GNHK).
2. **Literal-Faithful TrOCR (`E-TrOCR` pattern):** Add a character-level EN+RO tokenizer option to `training/train_trocr.py` (with encoder-freeze warmup and writer-split elastic/lighting augmentations) so fine-tuned TrOCR preserves literal spellings for `rawText`.
3. **Romanian Diacritics Parity:** Verify all 10 RO diacritics in `ppocr_v6_onnx.py` / `crnn.py` charsets, enforce explicit `ro-RO` NFC + cedilla→comma-below normalization with offset maps, and ablate the INT8 Masked-LM reranker specifically on Romanian diacritic-restoration fixtures via `training/benchmark.py --ablate-reranker`.

---

## 8. Key References

- **Baek, Y. et al. (2019).** *Character Region Awareness for Text Detection (CRAFT).* CVPR 2019.
- **Liao, M. et al. (2020 / 2022).** *Real-time Scene Text Detection with Differentiable Binarization (DBNet / DBNet++).* AAAI 2020 / IEEE TPAMI 2022.
- **Li, M. et al. (2023).** *TrOCR: Transformer-based Optical Character Recognition with Pre-trained Models.* AAAI 2023.
- **Rangasrinivasan, S., Suresh, S., Setlur, S., Jayaraman, B., & Govindaraju, V. (2025–2026).** *Extended-TrOCR (E-TrOCR) for Child and Dyslexic Handwriting Recognition.* ICDAR / Springer.
- **Treiman, R. et al. (2014).** *Statistical learning, letter reversals, and reading.* Scientific Studies of Reading (PMC4309997).
- **Hebert, M. et al. (2018).** *Why Children with Dyslexia Struggle with Writing and How to Help Them.* Language, Speech, and Hearing Services in Schools (PMID 30458545).
- **Post-OCR & Romanian Diacritics Literature:** ByT5 / Transformer post-OCR correction studies (2023–2025); Romanian BERT / mT5 diacritic restoration & Transkribus Romanian archival HTR workflows.
