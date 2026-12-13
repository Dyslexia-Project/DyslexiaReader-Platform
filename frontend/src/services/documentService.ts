import type {
  CorrectionKind,
  DocumentExtractResponse,
  DocumentLanguage,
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

interface MockCorrection {
  literalText: string;
  reconstructedText: string;
  confidence: number;
  correctionKind: CorrectionKind;
}

function buildSpans(reconstructedText: string, corrections: MockCorrection[]): ReconstructedWordSpan[] {
  let searchCursor = 0;
  const spans: ReconstructedWordSpan[] = [];
  for (const item of corrections) {
    const start = reconstructedText.indexOf(item.reconstructedText, searchCursor);
    if (start < 0) continue;
    const end = start + item.reconstructedText.length;
    searchCursor = end;
    spans.push({
      start,
      end,
      literalText: item.literalText,
      reconstructedText: item.reconstructedText,
      confidence: item.confidence,
      correctionKind: item.correctionKind,
    });
  }
  return spans;
}

function buildMockExtraction(
  file: File,
  mode: UiExtractionMode,
  handwritingModel: HandwritingModelChoice,
  language: DocumentLanguage,
): DocumentExtractResponse {
  const isTrOcr = handwritingModel === 'trocr-onnx';
  const sourceType = inferSourceType(file, mode);

  if (mode === 'PRINTED_DOCUMENT') {
    const printedPage1 =
      language === 'ro-RO'
        ? 'Citirea asistată cu spațiere confortabilă și fonturi lizibile reduce oboseala vizuală în timpul studiului.'
        : 'Accessible typography with comfortable spacing and clear line width helps reduce visual crowding while reading.';
    return {
      schemaVersion: 1,
      sourceType,
      extractionEngine:
        sourceType === 'DIGITAL_PDF'
          ? 'pdfbox-native'
          : sourceType === 'DOCX'
            ? 'poi-docx'
            : 'tesseract-printed',
      language,
      pageCount: 1,
      rawText: printedPage1,
      reconstructedText: printedPage1,
      overallConfidence: 0.98,
      pages: [{ pageNumber: 1, text: printedPage1, confidence: 0.98 }],
      wordSpans: [],
    };
  }

  if (language === 'ro-RO' || language === 'bilingual-en-ro') {
    const page1Literal =
      'Astazi am invatat la scoala cum o pasare mica a zburat frmos peste gradina insorita.';
    const page1Clean =
      'Astăzi am învățat la școală cum o pasăre mică a zburat frumos peste grădina însorită.';
    const page2Literal =
      language === 'bilingual-en-ro'
        ? 'Today we studed how a small dird flew across the garden while photosyntesis converts sunlihgt into energy.'
        : 'Clorofila absoarbe lumina soarelui si elibereaza oxigen curat in atmosfera in fiecare zi.';
    const page2Clean =
      language === 'bilingual-en-ro'
        ? 'Today we studied how a small bird flew across the garden while photosynthesis converts sunlight into energy.'
        : 'Clorofila absoarbe lumina soarelui și eliberează oxigen curat în atmosferă în fiecare zi.';

    const separator = '\n\n';
    const rawText = `${page1Literal}${separator}${page2Literal}`;
    const reconstructedText = `${page1Clean}${separator}${page2Clean}`;

    const corrections: MockCorrection[] = [
      {
        literalText: 'Astazi',
        reconstructedText: 'Astăzi',
        confidence: isTrOcr ? 0.96 : 0.85,
        correctionKind: 'DIACRITIC_RESTORATION',
      },
      {
        literalText: 'invatat',
        reconstructedText: 'învățat',
        confidence: isTrOcr ? 0.95 : 0.83,
        correctionKind: 'DIACRITIC_RESTORATION',
      },
      {
        literalText: 'scoala',
        reconstructedText: 'școală',
        confidence: isTrOcr ? 0.97 : 0.86,
        correctionKind: 'DIACRITIC_RESTORATION',
      },
      {
        literalText: 'frmos',
        reconstructedText: 'frumos',
        confidence: isTrOcr ? 0.93 : 0.79,
        correctionKind: 'PHONETIC_SPELLING',
      },
      ...(language === 'bilingual-en-ro'
        ? ([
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
          ] as MockCorrection[])
        : ([
            {
              literalText: 'si',
              reconstructedText: 'și',
              confidence: isTrOcr ? 0.97 : 0.88,
              correctionKind: 'DIACRITIC_RESTORATION',
            },
            {
              literalText: 'elibereaza',
              reconstructedText: 'eliberează',
              confidence: isTrOcr ? 0.94 : 0.82,
              correctionKind: 'DIACRITIC_RESTORATION',
            },
            {
              literalText: 'atmosfera',
              reconstructedText: 'atmosferă',
              confidence: isTrOcr ? 0.93 : 0.81,
              correctionKind: 'DIACRITIC_RESTORATION',
            },
          ] as MockCorrection[])),
    ];

    const pages: ExtractedPage[] = [
      { pageNumber: 1, text: page1Clean, confidence: isTrOcr ? 0.95 : 0.83 },
      { pageNumber: 2, text: page2Clean, confidence: isTrOcr ? 0.94 : 0.81 },
    ];

    return {
      schemaVersion: 1,
      sourceType,
      extractionEngine: handwritingModel,
      language,
      pageCount: 2,
      rawText,
      reconstructedText,
      overallConfidence: isTrOcr ? 0.945 : 0.82,
      pages,
      wordSpans: buildSpans(reconstructedText, corrections),
    };
  }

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

  const corrections: MockCorrection[] = [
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
      confidence: isTrOcr ? 0.94 : 0.8,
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

  const pages: ExtractedPage[] = [
    { pageNumber: 1, text: page1Clean, confidence: isTrOcr ? 0.95 : 0.83 },
    { pageNumber: 2, text: page2Clean, confidence: isTrOcr ? 0.94 : 0.81 },
  ];

  return {
    schemaVersion: 1,
    sourceType,
    extractionEngine: handwritingModel,
    language,
    pageCount: 2,
    rawText,
    reconstructedText,
    overallConfidence: isTrOcr ? 0.945 : 0.82,
    pages,
    wordSpans: buildSpans(reconstructedText, corrections),
  };
}

function isValidExtractResponse(raw: unknown): raw is DocumentExtractResponse {
  if (!raw || typeof raw !== 'object') return false;
  const obj = raw as Record<string, unknown>;
  return (
    obj.schemaVersion === 1 &&
    typeof obj.rawText === 'string' &&
    typeof obj.reconstructedText === 'string' &&
    typeof obj.overallConfidence === 'number' &&
    Array.isArray(obj.pages) &&
    obj.pages.length > 0 &&
    Array.isArray(obj.wordSpans)
  );
}

function isAbortError(err: unknown): boolean {
  return (
    (err instanceof DOMException && err.name === 'AbortError') ||
    (err instanceof Error && err.name === 'AbortError')
  );
}

function delayWithAbort(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Extraction canceled.', 'AbortError'));
      return;
    }
    const timer = window.setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException('Extraction canceled.', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

export async function extractDocument(
  file: File,
  mode: UiExtractionMode,
  handwritingModel: HandwritingModelChoice,
  language: DocumentLanguage = 'en-US',
  token?: string | null,
  signal?: AbortSignal,
): Promise<{ data: DocumentExtractResponse; isMock: boolean }> {
  if (signal?.aborted) {
    throw new DOMException('Extraction canceled.', 'AbortError');
  }

  // 1. Instant local UTF-8 reading for plain .txt files (no remote upload)
  if (file.name.toLowerCase().endsWith('.txt')) {
    const content = await file.text();
    if (signal?.aborted) {
      throw new DOMException('Extraction canceled.', 'AbortError');
    }
    return {
      isMock: false,
      data: {
        schemaVersion: 1,
        sourceType: 'PLAIN_TEXT',
        extractionEngine: 'utf8-plain',
        language,
        pageCount: 1,
        rawText: content,
        reconstructedText: content,
        overallConfidence: 1.0,
        pages: [{ pageNumber: 1, text: content, confidence: 1.0 }],
        wordSpans: [],
      },
    };
  }

  // 2. Call backend extraction API; fall back to demonstration response only when service is offline/unimplemented
  try {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('model', mode === 'PRINTED_DOCUMENT'
      ? 'ppocrv6'
      : handwritingModel === 'trocr-onnx' ? 'trocr' : 'crnn');
    formData.append('imageType', mode === 'PRINTED_DOCUMENT' ? 'PRINTED_IMAGE' : 'HANDWRITTEN_IMAGE');
    formData.append('language', language);

    const headers: Record<string, string> = {};
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const response = await fetch('/api/v1/documents/extract', {
      method: 'POST',
      headers,
      body: formData,
      signal,
    });

    if (response.status === 413) {
      throw new Error('This file is too large for the extraction service. Choose a smaller file.');
    }
    if (response.status === 415) {
      throw new Error("This file type isn't supported by the extraction service.");
    }
    if (response.status === 429) {
      throw new Error('Too many requests or monthly quota reached. Please try again later.');
    }
    if (response.status === 400 || response.status === 422) {
      throw new Error("We couldn't open or process this file. Try another copy or mode.");
    }

    // Endpoint unimplemented (404) or backend offline behind Vite proxy (502/503/504)
    if (
      response.status === 404 ||
      response.status === 502 ||
      response.status === 503 ||
      response.status === 504
    ) {
      await delayWithAbort(350, signal);
      return {
        data: buildMockExtraction(file, mode, handwritingModel, language),
        isMock: true,
      };
    }

    if (!response.ok) {
      throw new Error(`The reading service returned an error (HTTP ${response.status}).`);
    }

    const parsed: unknown = await response.json();
    if (!isValidExtractResponse(parsed)) {
      throw new Error("We couldn't display this extraction result safely (invalid response schema).");
    }

    return { data: parsed, isMock: false };
  } catch (err) {
    if (isAbortError(err)) {
      throw err;
    }
    // Re-throw explicit client/server validation errors instead of hiding them behind mock data
    if (err instanceof Error && !(err instanceof TypeError)) {
      throw err;
    }
    await delayWithAbort(350, signal);
    return {
      data: buildMockExtraction(file, mode, handwritingModel, language),
      isMock: true,
    };
  }
}
