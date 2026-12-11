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