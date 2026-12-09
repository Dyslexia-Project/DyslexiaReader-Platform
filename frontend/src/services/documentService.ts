import type {
  CorrectionKind,
  DocumentExtractResponse,
  ExtractedPage,
  HandwritingModelChoice,
  ReconstructedWordSpan,
  SourceType,
  UiExtractionMode,
} from '../types/document';

function inferSourceType(file: File, mode: UiExtractionMode): SourceType {
  const name = file.name.toLowerCase();
  if (name.endsWith('.txt')) return 'PLAIN_TEXT';
  if (name.endsWith('.docx')) return 'DOCX';
  if (name.endsWith('.pdf')) {
    return mode === 'PRINTED_DOCUMENT' ? 'DIGITAL_PDF' : 'SCANNED_PDF';
  }
  if (mode === 'PRINTED_DOCUMENT') return 'PRINTED_IMAGE';
  return 'HANDWRITTEN_IMAGE';
}

function buildMockExtraction(
  file: File,
  mode: UiExtractionMode,
  handwritingModel: HandwritingModelChoice,
): DocumentExtractResponse {
  const isTrOcr = handwritingModel === 'trocr-onnx';
  const sourceType = inferSourceType(file, mode);

  const page1Literal =
    'Today we studed how a small dird flew across the garden while photosyntesis converts sunlihgt into energy.';
  const page1Clean =
    'Today we studied how a small bird flew across the garden while photosynthesis converts sunlight into energy.';

  const page2Literal =
    'Chlorophyl absorbs bluu and red wavelenghts, releesing oxigen into the atmospere every day.';
  const page2Clean =
    'Chlorophyll absorbs blue and red wavelengths, releasing oxygen into the atmosphere every day.';

  const separator = '\n\n';
  const rawText = `${page1Literal}${separator}${page2Literal}`;
  const reconstructedText = `${page1Clean}${separator}${page2Clean}`;

  const corrections: Array<{
    literalText: string;
    reconstructedText: string;
    confidence: number;
    correctionKind: CorrectionKind;
  }> = [
    {
      literalText: 'studed',
      reconstructedText: 'studied',
      confidence: isTrOcr ? 0.96 : 0.84,
      correctionKind: 'PHONETIC_SPELLING',
    },
    {
      literalText: 'dird',
      reconstructedText: 'bird',
      confidence: isTrOcr ? 0.95 : 0.78,
      correctionKind: 'MIRROR_REVERSAL',
    },
    {
      literalText: 'photosyntesis',
      reconstructedText: 'photosynthesis',
      confidence: isTrOcr ? 0.94 : 0.81,
      correctionKind: 'PHONETIC_SPELLING',
    },
    {
      literalText: 'sunlihgt',
      reconstructedText: 'sunlight',
      confidence: isTrOcr ? 0.97 : 0.86,
      correctionKind: 'TRANSPOSITION',
    },
    {
      literalText: 'Chlorophyl',
      reconstructedText: 'Chlorophyll',
      confidence: isTrOcr ? 0.93 : 0.79,
      correctionKind: 'PHONETIC_SPELLING',
    },
    {
      literalText: 'bluu',
      reconstructedText: 'blue',
      confidence: isTrOcr ? 0.91 : 0.72,
      correctionKind: 'LOW_CONFIDENCE',
    },
    {
      literalText: 'wavelenghts',
      reconstructedText: 'wavelengths',
      confidence: isTrOcr ? 0.94 : 0.80,
      correctionKind: 'TRANSPOSITION',
    },
    {
      literalText: 'releesing',
      reconstructedText: 'releasing',
      confidence: isTrOcr ? 0.95 : 0.82,
      correctionKind: 'PHONETIC_SPELLING',
    },
    {
      literalText: 'oxigen',
      reconstructedText: 'oxygen',
      confidence: isTrOcr ? 0.96 : 0.85,
      correctionKind: 'PHONETIC_SPELLING',
    },
    {
      literalText: 'atmospere',
      reconstructedText: 'atmosphere',
      confidence: isTrOcr ? 0.94 : 0.81,
      correctionKind: 'PHONETIC_SPELLING',
    },
  ];

  let searchCursor = 0;
  const wordSpans: ReconstructedWordSpan[] = corrections.map((item) => {
    const start = reconstructedText.indexOf(item.reconstructedText, searchCursor);
    const end = start + item.reconstructedText.length;
    searchCursor = end;
    return {
      start,
      end,
      literalText: item.literalText,
      reconstructedText: item.reconstructedText,
      confidence: item.confidence,
      correctionKind: item.correctionKind,
    };
  });

  const pages: ExtractedPage[] = [
    { pageNumber: 1, text: page1Clean, confidence: isTrOcr ? 0.95 : 0.83 },
    { pageNumber: 2, text: page2Clean, confidence: isTrOcr ? 0.94 : 0.81 },
  ];

  return {
    schemaVersion: 1,
    sourceType,
    extractionEngine: mode === 'PRINTED_DOCUMENT' ? 'tesseract-printed' : handwritingModel,
    language: 'en-US',
    pageCount: 2,
    rawText,
    reconstructedText,
    overallConfidence: isTrOcr ? 0.945 : 0.82,
    pages,
    wordSpans,
  };
}

export async function extractDocument(
  file: File,
  mode: UiExtractionMode,
  handwritingModel: HandwritingModelChoice,
  token?: string | null,
): Promise<{ data: DocumentExtractResponse; isMock: boolean }> {
  // 1. Lectura local instantánea para archivos .txt
  if (file.name.toLowerCase().endsWith('.txt')) {
    const content = await file.text();
    return {
      isMock: false,
      data: {
        schemaVersion: 1,
        sourceType: 'PLAIN_TEXT',
        extractionEngine: 'utf8-plain',
        language: 'en-US',
        pageCount: 1,
        rawText: content,
        reconstructedText: content,
        overallConfidence: 1.0,
        pages: [{ pageNumber: 1, text: content, confidence: 1.0 }],
        wordSpans: [],
      },
    };
  }

  // 2. Llamada al backend con fallback automático al esquema mock
  try {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('mode', mode);
    formData.append('preferredEngine', handwritingModel);

    const headers: Record<string, string> = {};
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const response = await fetch('/api/v1/documents/extract', {
      method: 'POST',
      headers,
      body: formData,
    });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const data: DocumentExtractResponse = await response.json();
    return { data, isMock: false };
  } catch {
    await new Promise((resolve) => setTimeout(resolve, 400));
    return {
      data: buildMockExtraction(file, mode, handwritingModel),
      isMock: true,
    };
  }
}