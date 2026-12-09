import { useMemo, useState, type ChangeEvent, type DragEvent, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { ImageCropRotateEditor } from '../components/ImageCropRotateEditor';
import { useAuth } from '../context/AuthContext';
import { extractDocument } from '../services/documentService';
import type {
  DocumentExtractResponse,
  HandwritingModelChoice,
  ReconstructedWordSpan,
  UiExtractionMode,
} from '../types/document';

const ACCEPTED_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.pdf', '.docx', '.txt'];

export function StudioPage() {
  const navigate = useNavigate();
  const { token } = useAuth();

  // Archivo subido y versión editada (recortada/rotada)
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [processedFile, setProcessedFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string>('');

  // Controles de extracción y comparativa de modelos
  const [extractionMode, setExtractionMode] = useState<UiExtractionMode>('AUTO_DETECT');
  const [ocrModel, setOcrModel] = useState<HandwritingModelChoice>('trocr-onnx');
  const [isExtracting, setIsExtracting] = useState<boolean>(false);

  // Resultado de extracción y estado interactivo
  const [result, setResult] = useState<DocumentExtractResponse | null>(null);
  const [isMockResult, setIsMockResult] = useState<boolean>(false);
  const [viewMode, setViewMode] = useState<'assisted' | 'literal'>('assisted');
  const [currentPageIdx, setCurrentPageIdx] = useState<number>(0);

  // Mapa de decisiones por span (`start` offset -> 'accepted' | 'reverted')
  const [spanDecisions, setSpanDecisions] = useState<Record<number, 'accepted' | 'reverted'>>({});
  const [activePopoverStart, setActivePopoverStart] = useState<number | null>(null);
  const [sendAllPages, setSendAllPages] = useState<boolean>(true);

  const isImageFile = useMemo(() => {
    if (!selectedFile) return false;
    return /\.(png|jpe?g|webp)$/i.test(selectedFile.name);
  }, [selectedFile]);

  const handleFileChosen = (file: File) => {
    const lower = file.name.toLowerCase();
    const isValid = ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
    if (!isValid) {
      setErrorMsg(
        `Unsupported file format "${file.name}". Allowed: ${ACCEPTED_EXTENSIONS.join(', ')}`,
      );
      return;
    }

    setErrorMsg('');
    setSelectedFile(file);
    setProcessedFile(file);
    setResult(null);
    setSpanDecisions({});
    setActivePopoverStart(null);
    setCurrentPageIdx(0);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      handleFileChosen(file);
    }
  };

  const handleFileInput = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      handleFileChosen(file);
    }
  };

  const runExtraction = async (overrideModel?: HandwritingModelChoice) => {
    const targetFile = processedFile ?? selectedFile;
    if (!targetFile) return;

    const modelToUse = overrideModel ?? ocrModel;
    if (overrideModel) {
      setOcrModel(overrideModel);
    }

    setIsExtracting(true);
    setErrorMsg('');
    setActivePopoverStart(null);

    try {
      const { data, isMock } = await extractDocument(
        targetFile,
        extractionMode,
        modelToUse,
        token,
      );
      setResult(data);
      setIsMockResult(isMock);
      setCurrentPageIdx(0);

      // Por defecto todas las reconstrucciones comienzan aceptadas
      const initialDecisions: Record<number, 'accepted' | 'reverted'> = {};
      for (const span of data.wordSpans) {
        initialDecisions[span.start] = 'accepted';
      }
      setSpanDecisions(initialDecisions);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Extraction failed.');
    } finally {
      setIsExtracting(false);
    }
  };

  // Calcular qué rango de `reconstructedText` corresponde a cada página
  const pageRanges = useMemo(() => {
    if (!result) return [];
    let cursor = 0;
    return result.pages.map((page) => {
      const foundIdx = result.reconstructedText.indexOf(page.text, cursor);
      if (foundIdx >= 0) {
        const start = foundIdx;
        const end = foundIdx + page.text.length;
        cursor = end;
        return { page, start, end };
      }
      return { page, start: -1, end: -1 };
    });
  }, [result]);

  const currentRange = pageRanges[currentPageIdx] ?? null;

  // Spans modificados dentro de la página actual
  const currentPageSpans = useMemo(() => {
    if (!result || !currentRange) return [];
    if (currentRange.start >= 0) {
      return result.wordSpans.filter(
        (s) => s.start >= currentRange.start && s.end <= currentRange.end,
      );
    }
    return result.wordSpans;
  }, [result, currentRange]);

  const toggleSpanDecision = (startOffset: number, decision: 'accepted' | 'reverted') => {
    setSpanDecisions((prev) => ({ ...prev, [startOffset]: decision }));
    setActivePopoverStart(null);
  };

  const setAllDecisions = (decision: 'accepted' | 'reverted') => {
    if (!result) return;
    const next: Record<number, 'accepted' | 'reverted'> = {};
    for (const span of result.wordSpans) {
      next[span.start] = decision;
    }
    setSpanDecisions(next);
    setActivePopoverStart(null);
  };

  // Reconstruir el texto final aplicando las decisiones del usuario (Aceptado vs Revertido)
  const buildFinalTextForRange = (
    text: string,
    rangeStart: number,
    spans: ReconstructedWordSpan[],
  ): string => {
    if (viewMode === 'literal') {
      if (spans.length === 0) return text;
      let output = '';
      let localCursor = 0;
      const sorted = [...spans].sort((a, b) => a.start - b.start);
      for (const span of sorted) {
        const relStart = rangeStart >= 0 ? span.start - rangeStart : text.indexOf(span.reconstructedText, localCursor);
        const relEnd = rangeStart >= 0 ? span.end - rangeStart : relStart + span.reconstructedText.length;
        if (relStart < localCursor || relStart < 0) continue;
        output += text.slice(localCursor, relStart) + span.literalText;
        localCursor = relEnd;
      }
      output += text.slice(localCursor);
      return output;
    }

    if (spans.length === 0) return text;
    let output = '';
    let localCursor = 0;
    const sorted = [...spans].sort((a, b) => a.start - b.start);
    for (const span of sorted) {
      const relStart = rangeStart >= 0 ? span.start - rangeStart : text.indexOf(span.reconstructedText, localCursor);
      const relEnd = rangeStart >= 0 ? span.end - rangeStart : relStart + span.reconstructedText.length;
      if (relStart < localCursor || relStart < 0) continue;

      const decision = spanDecisions[span.start] ?? 'accepted';
      const chosenWord = decision === 'accepted' ? span.reconstructedText : span.literalText;
      output += text.slice(localCursor, relStart) + chosenWord;
      localCursor = relEnd;
    }
    output += text.slice(localCursor);
    return output;
  };

  const handleOpenInReader = () => {
    if (!result || !currentRange) return;

    const textToSend = sendAllPages
      ? buildFinalTextForRange(result.reconstructedText, 0, result.wordSpans)
      : buildFinalTextForRange(currentRange.page.text, currentRange.start, currentPageSpans);

    navigate('/playground', {
      state: {
        importedText: textToSend,
        fileName: selectedFile?.name,
      },
    });
  };

  // Renderizado interactivo de la página actual con Word-Diff Chips y Popovers
  const renderPageContent = () => {
    if (!currentRange) return null;
    const pageText = currentRange.page.text;
    const rangeStart = currentRange.start;
    const sortedSpans = [...currentPageSpans].sort((a, b) => a.start - b.start);

    if (sortedSpans.length === 0) {
      return <span>{pageText}</span>;
    }

   const elements: ReactNode[] = [];
    let localCursor = 0;

    sortedSpans.forEach((span, index) => {
      const relStart =
        rangeStart >= 0
          ? span.start - rangeStart
          : pageText.indexOf(span.reconstructedText, localCursor);
      const relEnd =
        rangeStart >= 0
          ? span.end - rangeStart
          : relStart + span.reconstructedText.length;

      if (relStart < localCursor || relStart < 0) return;

      if (relStart > localCursor) {
        elements.push(
          <span key={`plain-${index}-${localCursor}`}>
            {pageText.slice(localCursor, relStart)}
          </span>,
        );
      }

      const decision = spanDecisions[span.start] ?? 'accepted';
      const displayedWord =
        viewMode === 'literal'
          ? span.literalText
          : decision === 'accepted'
            ? span.reconstructedText
            : span.literalText;

      const isModified =
        span.literalText !== span.reconstructedText || span.correctionKind !== 'NONE';
      const isPopoverOpen = activePopoverStart === span.start;

      if (!isModified) {
        elements.push(<span key={`unchanged-${span.start}`}>{displayedWord}</span>);
      } else {
        const isAccepted = viewMode === 'assisted' && decision === 'accepted';
        elements.push(
          <span
            key={`chip-${span.start}`}
            style={{ position: 'relative', display: 'inline-block', margin: '0 2px' }}
          >
            <button
              type="button"
              onClick={() =>
                setActivePopoverStart((prev) => (prev === span.start ? null : span.start))
              }
              title={`Click to review: "${span.literalText}" → "${span.reconstructedText}"`}
              style={{
                padding: '2px 7px',
                borderRadius: '6px',
                fontSize: 'inherit',
                fontFamily: 'inherit',
                fontWeight: 600,
                cursor: 'pointer',
                border: isAccepted ? '1.5px solid #2563EB' : '1.5px dashed #D97706',
                backgroundColor: isAccepted ? '#DBEAFE' : '#FEF3C7',
                color: isAccepted ? '#1E3A8A' : '#92400E',
              }}
            >
              {displayedWord}
            </button>

            {isPopoverOpen && (
              <div
                role="dialog"
                aria-label="Word reconstruction details"
                style={{
                  position: 'absolute',
                  bottom: 'calc(100% + 8px)',
                  left: '50%',
                  transform: 'translateX(-50%)',
                  zIndex: 30,
                  width: '250px',
                  padding: '12px',
                  borderRadius: '8px',
                  backgroundColor: '#FFFFFF',
                  border: '1px solid #CBD5E1',
                  boxShadow: '0 10px 25px rgba(15, 23, 42, 0.18)',
                  fontSize: '13px',
                  lineHeight: 1.4,
                  color: '#0F172A',
                  textAlign: 'left',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    marginBottom: '6px',
                  }}
                >
                  <span
                    style={{
                      fontSize: '11px',
                      fontWeight: 700,
                      padding: '2px 6px',
                      borderRadius: '4px',
                      backgroundColor: '#F1F5F9',
                      color: '#334155',
                    }}
                  >
                    {span.correctionKind.replace('_', ' ')}
                  </span>
                  <span style={{ fontSize: '11px', color: '#475569' }}>
                    {Math.round(span.confidence * 100)}% conf.
                  </span>
                </div>

                <div style={{ marginBottom: '4px' }}>
                  <span style={{ color: '#64748B' }}>Literal OCR: </span>
                  <code style={{ backgroundColor: '#FEF3C7', padding: '1px 4px', borderRadius: '4px' }}>
                    {span.literalText}
                  </code>
                </div>
                <div style={{ marginBottom: '10px' }}>
                  <span style={{ color: '#64748B' }}>Suggested: </span>
                  <code style={{ backgroundColor: '#DBEAFE', padding: '1px 4px', borderRadius: '4px' }}>
                    {span.reconstructedText}
                  </code>
                </div>

                <div style={{ display: 'flex', gap: '6px' }}>
                  <button
                    type="button"
                    onClick={() => toggleSpanDecision(span.start, 'accepted')}
                    style={{
                      flex: 1,
                      padding: '6px',
                      borderRadius: '6px',
                      border: 'none',
                      backgroundColor: '#155EEF',
                      color: '#FFFFFF',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleSpanDecision(span.start, 'reverted')}
                    style={{
                      flex: 1,
                      padding: '6px',
                      borderRadius: '6px',
                      border: '1px solid #D97706',
                      backgroundColor: '#FFFBEB',
                      color: '#92400E',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    Revert
                  </button>
                </div>
              </div>
            )}
          </span>,
        );
      }

      localCursor = relEnd;
    });

    if (localCursor < pageText.length) {
      elements.push(<span key={`tail-${localCursor}`}>{pageText.slice(localCursor)}</span>);
    }

    return elements;
  };

  const acceptedCount = useMemo(() => {
    if (!result) return 0;
    return result.wordSpans.filter((s) => (spanDecisions[s.start] ?? 'accepted') === 'accepted')
      .length;
  }, [result, spanDecisions]);

  return (
    <div style={{ padding: '24px', maxWidth: '1100px', margin: '0 auto', fontFamily: 'system-ui, sans-serif' }}>
    <h1 style={{ marginTop: 0, marginBottom: '10px', fontSize: '28px', lineHeight: 1.2 }}>
  Document &amp; Handwriting Upload Studio
</h1>
      <p style={{ marginTop: 0, color: '#475569', marginBottom: '20px' }}>
        Upload photos of handwritten notes, worksheets, PDFs, Word documents, or plain text to
        reconstruct dyslexic spelling patterns and open them in the accessible reader.
      </p>

      {/* 1. Drag & Drop Zone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        style={{
          padding: '28px',
          borderRadius: '10px',
          border: `2px dashed ${isDragging ? '#155EEF' : '#94A3B8'}`,
          backgroundColor: isDragging ? '#EFF6FF' : '#F8FAFC',
          textAlign: 'center',
          transition: 'all 0.15s ease',
        }}
      >
        <div style={{ fontSize: '16px', fontWeight: 600, color: '#0F172A', marginBottom: '6px' }}>
          Drag & Drop your document or handwritten photo here
        </div>
        <div style={{ fontSize: '13px', color: '#64748B', marginBottom: '14px' }}>
          Supports .png, .jpg, .webp, .pdf, .docx, and .txt (.txt previews instantaneously offline)
        </div>

        <label
          style={{
            display: 'inline-block',
            padding: '10px 18px',
            borderRadius: '6px',
            backgroundColor: '#155EEF',
            color: '#FFFFFF',
            fontWeight: 600,
            cursor: 'pointer',
          }}
        >
          Choose File
          <input
            type="file"
            accept=".png,.jpg,.jpeg,.webp,.pdf,.docx,.txt"
            onChange={handleFileInput}
            style={{ display: 'none' }}
          />
        </label>

        {selectedFile && (
          <div
            style={{
              marginTop: '14px',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              padding: '6px 12px',
              borderRadius: '999px',
              backgroundColor: '#E0E7FF',
              color: '#1E3A8A',
              fontSize: '13px',
              fontWeight: 600,
            }}
          >
            Selected: {selectedFile.name} ({Math.max(1, Math.round(selectedFile.size / 1024))} KB)
          </div>
        )}
      </div>

      {errorMsg && (
        <div
          style={{
            marginTop: '12px',
            padding: '10px 14px',
            borderRadius: '6px',
            backgroundColor: '#FEF2F2',
            color: '#991B1B',
            border: '1px solid #FECACA',
          }}
        >
          {errorMsg}
        </div>
      )}

      {/* Editor de recorte y rotación si es una imagen */}
      {selectedFile && isImageFile && (
        <ImageCropRotateEditor
          key={`${selectedFile.name}-${selectedFile.lastModified}`}
          file={selectedFile}
          onProcessedFileChange={setProcessedFile}
        />
      )}

      {/* 2. Controles de Modo de Extracción y Comparativa CRNN vs TrOCR */}
      {selectedFile && (
        <div
          style={{
            marginTop: '18px',
            padding: '18px',
            borderRadius: '10px',
            border: '1px solid #E2E8F0',
            backgroundColor: '#FFFFFF',
            display: 'flex',
            flexWrap: 'wrap',
            gap: '20px',
            alignItems: 'flex-end',
            justifyContent: 'space-between',
          }}
        >
          <div>
            <label
              htmlFor="extraction-mode-select"
              style={{ display: 'block', fontSize: '13px', fontWeight: 700, marginBottom: '6px' }}
            >
              Extraction Mode
            </label>
            <select
              id="extraction-mode-select"
              value={extractionMode}
              onChange={(e) => setExtractionMode(e.target.value as UiExtractionMode)}
              style={{
                padding: '9px 12px',
                borderRadius: '6px',
                border: '1px solid #CBD5E1',
                fontSize: '14px',
              }}
            >
              <option value="AUTO_DETECT">Auto-Detect (Smart Router)</option>
              <option value="PRINTED_DOCUMENT">Printed Document / Clean PDF</option>
              <option value="DYSLEXIC_HANDWRITING">Dyslexic Handwriting ML</option>
            </select>
          </div>

          <div>
            <span style={{ display: 'block', fontSize: '13px', fontWeight: 700, marginBottom: '6px' }}>
              Handwriting OCR Engine (CRNN vs. TrOCR)
            </span>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                type="button"
                onClick={() => setOcrModel('trocr-onnx')}
                style={{
                  padding: '8px 12px',
                  borderRadius: '6px',
                  border: ocrModel === 'trocr-onnx' ? '2px solid #155EEF' : '1px solid #CBD5E1',
                  backgroundColor: ocrModel === 'trocr-onnx' ? '#EFF6FF' : '#FFFFFF',
                  fontWeight: ocrModel === 'trocr-onnx' ? 700 : 500,
                  cursor: 'pointer',
                }}
              >
                TrOCR (Transformer)
              </button>
              <button
                type="button"
                onClick={() => setOcrModel('crnn-bilstm-ctc')}
                style={{
                  padding: '8px 12px',
                  borderRadius: '6px',
                  border: ocrModel === 'crnn-bilstm-ctc' ? '2px solid #155EEF' : '1px solid #CBD5E1',
                  backgroundColor: ocrModel === 'crnn-bilstm-ctc' ? '#EFF6FF' : '#FFFFFF',
                  fontWeight: ocrModel === 'crnn-bilstm-ctc' ? 700 : 500,
                  cursor: 'pointer',
                }}
              >
                CRNN (BiLSTM-CTC)
              </button>
            </div>
          </div>

          <button
            type="button"
            disabled={isExtracting}
            onClick={() => void runExtraction()}
            style={{
              padding: '11px 20px',
              borderRadius: '6px',
              border: 'none',
              backgroundColor: isExtracting ? '#94A3B8' : '#0E9F6E',
              color: '#FFFFFF',
              fontWeight: 700,
              fontSize: '14px',
              cursor: isExtracting ? 'not-allowed' : 'pointer',
            }}
          >
            {isExtracting ? 'Extracting & Reconstructing...' : 'Extract & Reconstruct Text'}
          </button>
        </div>
      )}

      {/* 3. Visor Interactivo de Reconstrucción, Word-Diff Chips y Paginación */}
      {result && currentRange && (
        <div
          style={{
            marginTop: '24px',
            padding: '20px',
            borderRadius: '10px',
            border: '1px solid #CBD5E1',
            backgroundColor: '#FFFFFF',
          }}
        >
          {/* Barra superior de metadatos y comparativa rápida */}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '10px',
              paddingBottom: '14px',
              borderBottom: '1px solid #E2E8F0',
              marginBottom: '16px',
            }}
          >
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
              <span
                style={{
                  padding: '4px 10px',
                  borderRadius: '999px',
                  backgroundColor: '#F1F5F9',
                  fontSize: '12px',
                  fontWeight: 700,
                }}
              >
                Source: {result.sourceType}
              </span>
              <span
                style={{
                  padding: '4px 10px',
                  borderRadius: '999px',
                  backgroundColor: '#E0E7FF',
                  color: '#1E3A8A',
                  fontSize: '12px',
                  fontWeight: 700,
                }}
              >
                Engine: {result.extractionEngine}
              </span>
              <span
                style={{
                  padding: '4px 10px',
                  borderRadius: '999px',
                  backgroundColor: '#ECFDF5',
                  color: '#065F46',
                  fontSize: '12px',
                  fontWeight: 700,
                }}
              >
                Confidence: {Math.round(result.overallConfidence * 100)}%
              </span>
              {isMockResult && (
                <span
                  style={{
                    padding: '4px 10px',
                    borderRadius: '999px',
                    backgroundColor: '#FEF3C7',
                    color: '#92400E',
                    fontSize: '12px',
                    fontWeight: 700,
                  }}
                >
                  Mock Fallback (Schema v1)
                </span>
              )}
            </div>

            {result.sourceType !== 'PLAIN_TEXT' && (
              <button
                type="button"
                onClick={() =>
                  void runExtraction(ocrModel === 'trocr-onnx' ? 'crnn-bilstm-ctc' : 'trocr-onnx')
                }
                style={{
                  padding: '6px 12px',
                  borderRadius: '6px',
                  border: '1px solid #6366F1',
                  backgroundColor: '#EEF2FF',
                  color: '#3730A3',
                  fontSize: '12px',
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                Compare with {ocrModel === 'trocr-onnx' ? 'CRNN' : 'TrOCR'}
              </button>
            )}
          </div>

          {/* Toggle Literal vs Assisted Reconstruction + Acciones masivas */}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '12px',
              marginBottom: '16px',
            }}
          >
            <div
              style={{
                display: 'inline-flex',
                borderRadius: '8px',
                border: '1px solid #CBD5E1',
                overflow: 'hidden',
              }}
            >
              <button
                type="button"
                onClick={() => setViewMode('assisted')}
                style={{
                  padding: '8px 14px',
                  border: 'none',
                  backgroundColor: viewMode === 'assisted' ? '#155EEF' : '#F8FAFC',
                  color: viewMode === 'assisted' ? '#FFFFFF' : '#334155',
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                Assisted Reconstruction
              </button>
              <button
                type="button"
                onClick={() => setViewMode('literal')}
                style={{
                  padding: '8px 14px',
                  border: 'none',
                  backgroundColor: viewMode === 'literal' ? '#155EEF' : '#F8FAFC',
                  color: viewMode === 'literal' ? '#FFFFFF' : '#334155',
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                Literal OCR
              </button>
            </div>

            {result.wordSpans.length > 0 && (
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                <span style={{ fontSize: '13px', color: '#475569' }}>
                  {acceptedCount} / {result.wordSpans.length} corrections accepted
                </span>
                <button
                  type="button"
                  onClick={() => setAllDecisions('accepted')}
                  style={{
                    padding: '6px 10px',
                    borderRadius: '6px',
                    border: '1px solid #2563EB',
                    backgroundColor: '#EFF6FF',
                    color: '#1E3A8A',
                    fontSize: '12px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Accept All
                </button>
                <button
                  type="button"
                  onClick={() => setAllDecisions('reverted')}
                  style={{
                    padding: '6px 10px',
                    borderRadius: '6px',
                    border: '1px solid #D97706',
                    backgroundColor: '#FFFBEB',
                    color: '#92400E',
                    fontSize: '12px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Revert All
                </button>
              </div>
            )}
          </div>

          {/* Área de texto con Word-Diff Chips interactivos */}
          <div
            style={{
              padding: '24px',
              borderRadius: '8px',
              backgroundColor: '#FDFBF7',
              border: '1px solid #E5E0D8',
              fontSize: '18px',
              lineHeight: 1.8,
              color: '#1E293B',
              minHeight: '140px',
              whiteSpace: 'pre-wrap',
            }}
          >
            {renderPageContent()}
          </div>

          {result.wordSpans.length > 0 && (
            <div style={{ marginTop: '8px', fontSize: '12px', color: '#64748B' }}>
              Tip: Click any highlighted word chip to inspect the literal OCR token and accept or
              revert the dyslexia reconstruction.
            </div>
          )}

          {/* Barra inferior: Paginación multi-página y envío en 1 clic al Playground */}
          <div
            style={{
              marginTop: '20px',
              paddingTop: '16px',
              borderTop: '1px solid #E2E8F0',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '12px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <button
                type="button"
                disabled={currentPageIdx === 0}
                onClick={() => {
                  setActivePopoverStart(null);
                  setCurrentPageIdx((p) => Math.max(0, p - 1));
                }}
                style={{
                  padding: '7px 12px',
                  borderRadius: '6px',
                  border: '1px solid #CBD5E1',
                  backgroundColor: currentPageIdx === 0 ? '#F1F5F9' : '#FFFFFF',
                  cursor: currentPageIdx === 0 ? 'not-allowed' : 'pointer',
                }}
              >
                ← Previous
              </button>
              <span style={{ fontSize: '14px', fontWeight: 600 }}>
                Page {currentRange.page.pageNumber} of {result.pageCount} (
                {Math.round(currentRange.page.confidence * 100)}% conf.)
              </span>
              <button
                type="button"
                disabled={currentPageIdx >= result.pages.length - 1}
                onClick={() => {
                  setActivePopoverStart(null);
                  setCurrentPageIdx((p) => Math.min(result.pages.length - 1, p + 1));
                }}
                style={{
                  padding: '7px 12px',
                  borderRadius: '6px',
                  border: '1px solid #CBD5E1',
                  backgroundColor:
                    currentPageIdx >= result.pages.length - 1 ? '#F1F5F9' : '#FFFFFF',
                  cursor:
                    currentPageIdx >= result.pages.length - 1 ? 'not-allowed' : 'pointer',
                }}
              >
                Next →
              </button>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
              {result.pageCount > 1 && (
                <label style={{ fontSize: '13px', color: '#334155', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <input
                    type="checkbox"
                    checked={sendAllPages}
                    onChange={(e) => setSendAllPages(e.target.checked)}
                  />
                  Include all {result.pageCount} pages
                </label>
              )}

              <button
                type="button"
                onClick={handleOpenInReader}
                style={{
                  padding: '11px 18px',
                  borderRadius: '6px',
                  border: 'none',
                  backgroundColor: '#7E22CE',
                  color: '#FFFFFF',
                  fontWeight: 700,
                  fontSize: '14px',
                  cursor: 'pointer',
                }}
              >
                Open in Dyslexia Reader →
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
