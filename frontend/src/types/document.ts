export type SourceType =
  | 'DIGITAL_PDF'
  | 'SCANNED_PDF'
  | 'DOCX'
  | 'PLAIN_TEXT'
  | 'PRINTED_IMAGE'
  | 'HANDWRITTEN_IMAGE';

export type ExtractionEngine =
  | 'pdfbox-native'
  | 'poi-docx'
  | 'utf8-plain'
  | 'tesseract-printed'
  | 'trocr-onnx'
  | 'crnn-bilstm-ctc'
  | 'mock-fallback';

export type DocumentLanguage = 'en-US' | 'en-GB' | 'ro-RO' | 'bilingual-en-ro';

export type CorrectionKind =
  | 'NONE'
  | 'MIRROR_REVERSAL'
  | 'TRANSPOSITION'
  | 'PHONETIC_SPELLING'
  | 'DIACRITIC_RESTORATION'
  | 'LOW_CONFIDENCE';

export interface ExtractedPage {
  pageNumber: number;
  text: string;
  confidence: number;
  /** Optional raw (literal) transcription for this page, before reconstruction. */
  rawText?: string;
}

export interface ReconstructedWordSpan {
  start: number;
  end: number;
  literalText: string;
  reconstructedText: string;
  confidence: number;
  correctionKind: CorrectionKind;
}

export interface DocumentExtractResponse {
  schemaVersion: 1;
  sourceType: SourceType;
  extractionEngine: ExtractionEngine;
  language: DocumentLanguage;
  pageCount: number;
  rawText: string;
  reconstructedText: string;
  overallConfidence: number;
  pages: ExtractedPage[];
  wordSpans: ReconstructedWordSpan[];
}

export type UiExtractionMode = 'AUTO_DETECT' | 'PRINTED_DOCUMENT' | 'DYSLEXIC_HANDWRITING';
export type HandwritingModelChoice = 'trocr-onnx' | 'crnn-bilstm-ctc';

export type SpanDecision = 'unreviewed' | 'accepted' | 'reverted';

/**
 * Structured payload handed from Upload Studio to the Reader via router state.
 * Backwards compatible: older callers may pass only `importedText`.
 */
export interface ReaderImportState {
  importId: number;
  fileName?: string;
  /** Flattened text for the current selection (backwards-compatible fallback). */
  importedText: string;
  /** Full structured extraction result, preserving wordSpans, pages and rawText. */
  extractionResult?: DocumentExtractResponse;
  /** Per-span accept/revert decisions keyed by original wordSpans index. */
  spanDecisions?: Record<number, SpanDecision>;
  /** Page the user was viewing in the Studio (0-based). */
  activePage?: number;
  /** Reading mode the user last used in the Studio. */
  viewMode?: 'assisted' | 'literal';
}