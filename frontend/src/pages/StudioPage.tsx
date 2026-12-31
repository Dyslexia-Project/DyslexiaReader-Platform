import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type ReactNode,
} from 'react';
import { useNavigate } from 'react-router-dom';
import { ImageCropRotateEditor } from '../components/ImageCropRotateEditor';
import { Icon } from '../components/Icon';
import { useAuth } from '../context/AuthContext';
import { useProfile } from '../context/ProfileContext';
import { extractDocument } from '../services/documentService';
import type {
  DocumentExtractResponse,
  DocumentLanguage,
  HandwritingModelChoice,
  ReaderImportState,
  ReconstructedWordSpan,
  SpanDecision,
  UiExtractionMode,
} from '../types/document';

const ACCEPTED_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.pdf', '.docx', '.txt'];

/** Backend joins page texts with this separator (DocumentExtractionService.java). */
const PAGE_JOIN_SEPARATOR = '\n\n';

function isReviewableSpan(span: ReconstructedWordSpan): boolean {
  return span.literalText !== span.reconstructedText || span.correctionKind !== 'NONE';
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${Math.round(kb)} KB`;
  return `${(kb / 1024).toFixed(1)} MB`;
}

function formatCorrectionKind(kind: ReconstructedWordSpan['correctionKind']): string {
  return kind
    .toLowerCase()
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function StudioPage() {
  const navigate = useNavigate();
  const { token } = useAuth();
  const { theme, fontFamilyCSS } = useProfile();

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const requestSeqRef = useRef<number>(0);

  // Selected file and derived (cropped/rotated) file
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [processedFile, setProcessedFile] = useState<File | null>(null);
  const [localTextPreview, setLocalTextPreview] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string>('');
  const [statusAnnouncement, setStatusAnnouncement] = useState<string>('');

  // Extraction mode, language, and model comparison options
  const [extractionMode, setExtractionMode] = useState<UiExtractionMode>('AUTO_DETECT');
  const [language, setLanguage] = useState<DocumentLanguage>('en-US');
  const [ocrModel, setOcrModel] = useState<HandwritingModelChoice>('trocr-onnx');
  const [showAdvancedModel, setShowAdvancedModel] = useState<boolean>(false);
  const [isExtracting, setIsExtracting] = useState<boolean>(false);

  // Extraction result and interactive review state
  const [result, setResult] = useState<DocumentExtractResponse | null>(null);
  const [isMockResult, setIsMockResult] = useState<boolean>(false);
  const [viewMode, setViewMode] = useState<'assisted' | 'literal'>('assisted');
  const [currentPageIdx, setCurrentPageIdx] = useState<number>(0);
  const [goToPageInput, setGoToPageInput] = useState<string>('1');
  const [pageJumpError, setPageJumpError] = useState<string>('');

  // Per-span decision map keyed by original annotation index in result.wordSpans
  const [spanDecisions, setSpanDecisions] = useState<Record<number, SpanDecision>>({});
  const [activeReviewSpanIdx, setActiveReviewSpanIdx] = useState<number | null>(null);
  const [sendAllPages, setSendAllPages] = useState<boolean>(true);

  const isImageFile = useMemo(() => {
    if (!selectedFile) return false;
    return /\.(png|jpe?g|webp)$/i.test(selectedFile.name) || selectedFile.type.startsWith('image/');
  }, [selectedFile]);

  const isPlainTextFile = useMemo(() => {
    if (!selectedFile) return false;
    return selectedFile.name.toLowerCase().endsWith('.txt');
  }, [selectedFile]);

  // Cancel any pending extraction when unmounting
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  // Load instant local preview for .txt files
  useEffect(() => {
    if (!selectedFile || !selectedFile.name.toLowerCase().endsWith('.txt')) {
      return;
    }
    let active = true;
    selectedFile
      .text()
      .then((text) => {
        if (active) setLocalTextPreview(text);
      })
      .catch(() => {
        if (active) setLocalTextPreview(null);
      });
    return () => {
      active = false;
    };
  }, [selectedFile]);

  // Dismiss open suggestion review panel with Escape
  useEffect(() => {
    if (activeReviewSpanIdx === null) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setActiveReviewSpanIdx(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [activeReviewSpanIdx]);

  const cancelPendingExtraction = useCallback((announce = false) => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    requestSeqRef.current += 1;
    setIsExtracting(false);
    if (announce) {
      setStatusAnnouncement('Canceled. Your previous reading is unchanged.');
    }
  }, []);

  const handleProcessedFileChange = useCallback((nextFile: File) => {
    setProcessedFile(nextFile);
  }, []);

  const handleFileChosen = (file: File) => {
    const lower = file.name.toLowerCase();
    const isValid = ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
    if (!isValid) {
      setErrorMsg(
        `This file type isn't supported ("${file.name}"). Choose a supported file: ${ACCEPTED_EXTENSIONS.join(', ')}.`,
      );
      return;
    }
    if (file.size === 0) {
      setErrorMsg(`"${file.name}" is empty. Choose a file with content.`);
      return;
    }

    cancelPendingExtraction(false);
    setErrorMsg('');
    setPageJumpError('');
    setSelectedFile(file);
    setProcessedFile(file);
    setLocalTextPreview(null);
    setResult(null);
    setIsMockResult(false);
    setSpanDecisions({});
    setActiveReviewSpanIdx(null);
    setCurrentPageIdx(0);
    setGoToPageInput('1');
    setStatusAnnouncement(`Selected ${file.name} (${formatFileSize(file.size)}). Preview ready.`);
  };

  const handleClearFile = () => {
    cancelPendingExtraction(false);
    setSelectedFile(null);
    setProcessedFile(null);
    setLocalTextPreview(null);
    setResult(null);
    setIsMockResult(false);
    setSpanDecisions({});
    setActiveReviewSpanIdx(null);
    setErrorMsg('');
    setPageJumpError('');
    setStatusAnnouncement('Selection cleared.');
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const files = e.dataTransfer.files;
    if (!files || files.length === 0) return;
    if (files.length > 1) {
      setErrorMsg('Choose one file at a time.');
      return;
    }
    handleFileChosen(files[0]);
  };

  const handleFileInput = (e: ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    if (files.length > 1) {
      setErrorMsg('Choose one file at a time.');
      e.target.value = '';
      return;
    }
    handleFileChosen(files[0]);
    e.target.value = '';
  };

  const runExtraction = async (overrideModel?: HandwritingModelChoice) => {
    const targetFile = processedFile ?? selectedFile;
    if (!targetFile) return;

    const modelToUse = overrideModel ?? ocrModel;
    if (overrideModel) {
      setOcrModel(overrideModel);
    }

    // Cancel any previous in-flight operation before starting a new one
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;
    const seq = ++requestSeqRef.current;

    setIsExtracting(true);
    setErrorMsg('');
    setPageJumpError('');
    setActiveReviewSpanIdx(null);
    setStatusAnnouncement(
      targetFile.name.toLowerCase().endsWith('.txt')
        ? 'Reading plain text file locally...'
        : 'Reading your document...',
    );

    try {
      const { data, isMock } = await extractDocument(
        targetFile,
        extractionMode,
        modelToUse,
        language,
        token,
        controller.signal,
      );

      // Guard against stale/out-of-order responses
      if (seq !== requestSeqRef.current || controller.signal.aborted) {
        return;
      }

      setResult(data);
      setIsMockResult(isMock);
      setCurrentPageIdx(0);
      setGoToPageInput('1');
      setViewMode('assisted');
      setSpanDecisions({});

      const hasText = data.reconstructedText.trim().length > 0 || data.rawText.trim().length > 0;
      if (!hasText) {
        setStatusAnnouncement('No text was found. Try a clearer image or another mode.');
      } else {
        setStatusAnnouncement(
          `Document ready. ${data.pages.length} ${data.pages.length === 1 ? 'page' : 'pages'} available.`,
        );
      }
    } catch (err) {
      if (seq !== requestSeqRef.current || controller.signal.aborted) {
        return;
      }
      if (
        (err instanceof DOMException && err.name === 'AbortError') ||
        (err instanceof Error && err.name === 'AbortError')
      ) {
        return;
      }
      setErrorMsg(err instanceof Error ? err.message : "We couldn't extract this document.");
    } finally {
      if (seq === requestSeqRef.current) {
        setIsExtracting(false);
        abortControllerRef.current = null;
      }
    }
  };

  // Pair every span with its stable original index in result.wordSpans
  const indexedSpans = useMemo(() => {
    if (!result) return [];
    return result.wordSpans.map((span, idx) => ({ span, idx }));
  }, [result]);

  const reviewableSpans = useMemo(
    () => indexedSpans.filter(({ span }) => isReviewableSpan(span)),
    [indexedSpans],
  );

  // Map each page to its character range inside result.reconstructedText using
  // deterministic cumulative UTF-16 offsets. The backend joins page texts with
  // PAGE_JOIN_SEPARATOR ("\n\n"), so offsets are fully predictable and safe for
  // empty, short, or repeated page text (no brittle indexOf scanning).
  const pageRanges = useMemo(() => {
    if (!result) return [];
    let cursor = 0;
    return result.pages.map((page, idx) => {
      const start = cursor;
      const end = start + page.text.length;
      // Advance past this page plus the separator the backend inserts between pages.
      cursor = end + (idx < result.pages.length - 1 ? PAGE_JOIN_SEPARATOR.length : 0);
      return { page, start, end };
    });
  }, [result]);

  const currentRange = pageRanges[currentPageIdx] ?? null;

  const currentPageSpans = useMemo(() => {
    if (!result || !currentRange) return [];
    if (currentRange.start >= 0) {
      return indexedSpans.filter(
        ({ span }) => span.start >= currentRange.start && span.end <= currentRange.end,
      );
    }
    return indexedSpans;
  }, [result, currentRange, indexedSpans]);

  const currentPageReviewableSpans = useMemo(
    () => currentPageSpans.filter(({ span }) => isReviewableSpan(span)),
    [currentPageSpans],
  );

  const getEffectiveDecision = (spanIdx: number): SpanDecision =>
    spanDecisions[spanIdx] ?? 'unreviewed';

  const isUsingSuggested = (spanIdx: number): boolean => getEffectiveDecision(spanIdx) !== 'reverted';

  const setSingleDecision = (spanIdx: number, decision: SpanDecision) => {
    const entry = indexedSpans[spanIdx];
    setSpanDecisions((prev) => ({ ...prev, [spanIdx]: decision }));
    if (!entry) return;

    if (viewMode === 'literal' && decision === 'accepted') {
      setStatusAnnouncement(
        `Saved "${entry.span.reconstructedText}" for Assisted Reading Mode. Still showing literal transcription.`,
      );
    } else if (decision === 'reverted') {
      setStatusAnnouncement(`Using transcription: ${entry.span.literalText}.`);
    } else if (decision === 'accepted') {
      setStatusAnnouncement(`Using suggested reading: ${entry.span.reconstructedText}.`);
    } else {
      setStatusAnnouncement(
        `Reset decision for "${entry.span.literalText}". Assisted mode will use suggested reading.`,
      );
    }
  };

  const setAllDecisions = (decision: 'accepted' | 'reverted') => {
    if (!result) return;
    const next: Record<number, SpanDecision> = {};
    for (const { idx } of reviewableSpans) {
      next[idx] = decision;
    }
    setSpanDecisions(next);
    setStatusAnnouncement(
      decision === 'accepted'
        ? `Using suggested reading for all ${reviewableSpans.length} suggestions.`
        : `Kept original transcription for all ${reviewableSpans.length} suggestions.`,
    );
  };

  const buildFinalTextForRange = (
    text: string,
    rangeStart: number,
    entries: Array<{ span: ReconstructedWordSpan; idx: number }>,
  ): string => {
    if (entries.length === 0) return text;
    let output = '';
    let localCursor = 0;
    const sorted = [...entries].sort((a, b) => a.span.start - b.span.start);

    for (const { span, idx } of sorted) {
      const relStart =
        rangeStart >= 0
          ? span.start - rangeStart
          : text.indexOf(span.reconstructedText, localCursor);
      const relEnd =
        rangeStart >= 0 ? span.end - rangeStart : relStart + span.reconstructedText.length;
      if (relStart < localCursor || relStart < 0 || relEnd > text.length) continue;

      const chosenWord =
        viewMode === 'literal'
          ? span.literalText
          : isUsingSuggested(idx)
            ? span.reconstructedText
            : span.literalText;

      output += text.slice(localCursor, relStart) + chosenWord;
      localCursor = relEnd;
    }
    output += text.slice(localCursor);
    return output;
  };

  // Reconstruct a page's true literal (raw transcription) view. Prefer the
  // page-scoped rawText when the backend provides it; otherwise swap every
  // annotated span in the reconstructed page slice back to its literalText so
  // unannotated differences in the reconstructed text are never lost.
  const buildLiteralTextForRange = (
    page: { text: string; rawText?: string },
    rangeStart: number,
    entries: Array<{ span: ReconstructedWordSpan; idx: number }>,
  ): string => {
    if (typeof page.rawText === 'string' && page.rawText.length > 0) {
      return page.rawText;
    }
    const text = page.text;
    if (entries.length === 0) return text;
    let output = '';
    let localCursor = 0;
    const sorted = [...entries].sort((a, b) => a.span.start - b.span.start);
    for (const { span } of sorted) {
      const relStart = span.start - rangeStart;
      const relEnd = span.end - rangeStart;
      if (relStart < localCursor || relStart < 0 || relEnd > text.length) continue;
      output += text.slice(localCursor, relStart) + span.literalText;
      localCursor = relEnd;
    }
    output += text.slice(localCursor);
    return output;
  };

  const hasExtractedText = Boolean(
    result && (result.reconstructedText.trim().length > 0 || result.rawText.trim().length > 0),
  );

  const handleOpenInReader = () => {
    if (!result || !currentRange || !hasExtractedText) return;

    let textToSend: string;
    if (viewMode === 'literal' && (sendAllPages || result.pages.length === 1)) {
      // Preserve exact rawText in Literal Transcription mode instead of reversing a diff
      textToSend = result.rawText;
    } else if (viewMode === 'literal') {
      // Single page literal view: reconstruct this page's true raw transcription
      textToSend = buildLiteralTextForRange(currentRange.page, currentRange.start, currentPageSpans);
    } else if (sendAllPages || result.pages.length === 1) {
      textToSend = buildFinalTextForRange(result.reconstructedText, 0, indexedSpans);
    } else {
      textToSend = buildFinalTextForRange(currentRange.page.text, currentRange.start, currentPageSpans);
    }

    // Pass the full structured extraction payload so the Reader can keep
    // wordSpans, pages, rawText and the user's per-word decisions. A plain
    // importedText string remains for backwards-compatible consumers.
    const importState: ReaderImportState = {
      importId: Date.now(),
      fileName: selectedFile?.name,
      importedText: textToSend,
      extractionResult: result,
      spanDecisions,
      activePage: currentPageIdx,
      viewMode,
    };

    navigate('/playground', { state: importState });
  };

  const handlePageChange = (nextIdx: number) => {
    if (!result) return;
    const bounded = Math.max(0, Math.min(result.pages.length - 1, nextIdx));
    setCurrentPageIdx(bounded);
    setGoToPageInput(String(bounded + 1));
    setPageJumpError('');
    setActiveReviewSpanIdx(null);
    setStatusAnnouncement(`Page ${bounded + 1} of ${result.pages.length}.`);
  };

  const handleGoToPage = () => {
    if (!result) return;
    const parsed = Number.parseInt(goToPageInput.trim(), 10);
    if (!Number.isFinite(parsed) || parsed < 1 || parsed > result.pages.length) {
      setPageJumpError(`Enter a page number between 1 and ${result.pages.length}.`);
      return;
    }
    handlePageChange(parsed - 1);
  };

  const activeReviewEntry =
    activeReviewSpanIdx !== null ? (indexedSpans[activeReviewSpanIdx] ?? null) : null;

  const activePositionInPageReview = useMemo(() => {
    if (activeReviewSpanIdx === null) return -1;
    return currentPageReviewableSpans.findIndex(({ idx }) => idx === activeReviewSpanIdx);
  }, [activeReviewSpanIdx, currentPageReviewableSpans]);

  const suggestedActiveCount = useMemo(
    () => reviewableSpans.filter(({ idx }) => (spanDecisions[idx] ?? 'unreviewed') !== 'reverted').length,
    [reviewableSpans, spanDecisions],
  );

  const renderPageContent = () => {
    if (!currentRange) return null;
    const pageText = currentRange.page.text;
    const rangeStart = currentRange.start;

    if (!pageText.trim()) {
      return (
        <span style={{ color: theme.mutedText }}>
          No text was found on this page. Try a clearer image or another extraction mode.
        </span>
      );
    }

    // Literal Transcription: show this page's true raw transcription. On any
    // page count we reconstruct it accurately (page.rawText when available,
    // otherwise the reconstructed slice with every span reverted to literal).
    if (viewMode === 'literal') {
      return <span>{buildLiteralTextForRange(currentRange.page, rangeStart, currentPageSpans)}</span>;
    }

    const sortedSpans = [...currentPageSpans].sort((a, b) => a.span.start - b.span.start);
    if (sortedSpans.length === 0) {
      return <span>{pageText}</span>;
    }

    const elements: ReactNode[] = [];
    let localCursor = 0;

    sortedSpans.forEach(({ span, idx }, arrayIndex) => {
      const relStart = span.start - rangeStart;
      const relEnd = span.end - rangeStart;

      if (relStart < localCursor || relStart < 0 || relEnd > pageText.length) return;

      if (relStart > localCursor) {
        elements.push(
          <span key={`plain-${arrayIndex}-${localCursor}`}>
            {pageText.slice(localCursor, relStart)}
          </span>,
        );
      }

      const usingSuggested = isUsingSuggested(idx);
      const displayedWord = usingSuggested ? span.reconstructedText : span.literalText;

      if (!isReviewableSpan(span)) {
        elements.push(<span key={`unchanged-${idx}`}>{displayedWord}</span>);
      } else {
        const isSelected = activeReviewSpanIdx === idx;
        // Non-interactive inline marker: a dotted border-token underline that
        // can be clicked with a pointer but is NOT a keyboard tab stop. This
        // avoids 50+ tab stops on long documents (keyboard users step through
        // the single "Review suggestions (N)" panel instead).
        elements.push(
          <span
            key={`marker-${idx}`}
            onClick={() => setActiveReviewSpanIdx((prev) => (prev === idx ? null : idx))}
            title={`Written: ${span.literalText} → Read as: ${span.reconstructedText}`}
            style={{
              fontWeight: 600,
              cursor: 'pointer',
              color: usingSuggested ? theme.wordHighlightBorder : theme.mutedText,
              borderBottom: `2px dotted ${usingSuggested ? theme.wordHighlightBorder : theme.border}`,
              backgroundColor: isSelected ? theme.sentenceHighlight : 'transparent',
              borderRadius: isSelected ? '4px' : undefined,
              padding: isSelected ? '0 2px' : undefined,
            }}
          >
            {displayedWord}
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

  return (
    <div
      style={{
        padding: '24px',
        maxWidth: '1120px',
        margin: '0 auto',
        fontFamily: fontFamilyCSS,
        color: theme.text,
        backgroundColor: theme.background,
      }}
    >
      <h1 style={{ marginTop: 0, marginBottom: '8px', fontSize: '28px', color: theme.text }}>
        <Icon name="upload" size={26} style={{ marginRight: '10px', verticalAlign: '-4px' }} />
        Document &amp; Handwriting Upload Studio
      </h1>
      <p className="reading-measure" style={{ marginTop: 0, color: theme.mutedText, marginBottom: '20px', fontSize: '15px' }}>
        Upload photos of handwritten notes, worksheets, PDFs, Word documents, or plain text to
        reconstruct dyslexic spelling patterns and open them in the accessible reader.
      </p>

      {/* Persistent polite status region for screen readers and users */}
      <div
        role="status"
        aria-live="polite"
        style={{
          marginBottom: statusAnnouncement ? '14px' : 0,
          padding: statusAnnouncement ? '10px 14px' : 0,
          borderRadius: '8px',
          backgroundColor: statusAnnouncement ? theme.sentenceHighlight : 'transparent',
          border: statusAnnouncement ? '1px solid #BFDBFE' : 'none',
          color: '#1E3A8A',
          fontSize: '14px',
          minHeight: statusAnnouncement ? 'auto' : '1px',
        }}
      >
        {statusAnnouncement}
      </div>

      {/* 1. Drag & Drop Zone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
            setIsDragging(false);
          }
        }}
        onDrop={handleDrop}
        style={{
          padding: '28px',
          borderRadius: '10px',
          border: `2px dashed ${isDragging ? theme.focus : '#94A3B8'}`,
          backgroundColor: isDragging ? theme.sentenceHighlight : theme.surfaceElevated,
          textAlign: 'center',
          transition: 'background-color 0.15s ease, border-color 0.15s ease',
        }}
      >
        <div style={{ fontSize: '16px', fontWeight: 700, color: theme.text, marginBottom: '6px' }}>
          Drag &amp; drop one document or handwritten photo here
        </div>
        <div style={{ fontSize: '15px', color: theme.mutedText, marginBottom: '16px' }}>
          Accepted formats: <code>.png</code>, <code>.jpg</code>, <code>.webp</code>,{' '}
          <code>.pdf</code>, <code>.docx</code>, and <code>.txt</code> (<code>.txt</code> is read
          locally in your browser).
        </div>

        <div style={{ display: 'flex', justifyContent: 'center', gap: '10px', flexWrap: 'wrap' }}>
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
            {selectedFile ? 'Choose Another File' : 'Choose File'}
            <input
              ref={fileInputRef}
              type="file"
              accept=".png,.jpg,.jpeg,.webp,.pdf,.docx,.txt"
              aria-describedby={errorMsg ? 'studio-file-error' : undefined}
              onChange={handleFileInput}
              style={{
                position: 'absolute',
                width: '1px',
                height: '1px',
                overflow: 'hidden',
                clip: 'rect(0 0 0 0)',
              }}
            />
          </label>

          {selectedFile && (
            <button
              type="button"
              onClick={handleClearFile}
              style={{
                padding: '10px 16px',
                borderRadius: '6px',
                border: `1px solid ${theme.border}`,
                backgroundColor: theme.surface,
                color: theme.text,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              Clear Selection
            </button>
          )}
        </div>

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
              fontSize: '15px',
              fontWeight: 600,
            }}
          >
            Selected: {selectedFile.name} ({formatFileSize(selectedFile.size)})
          </div>
        )}
      </div>

      {errorMsg && (
        <div
          id="studio-file-error"
          role="alert"
          style={{
            marginTop: '12px',
            padding: '12px 14px',
            borderRadius: '8px',
            backgroundColor: '#FEF2F2',
            color: '#991B1B',
            border: '1px solid #FECACA',
            fontSize: '14px',
            fontWeight: 500,
          }}
        >
          {errorMsg}
        </div>
      )}

      {/* File Preview Section */}
      {selectedFile && isImageFile && (
        <ImageCropRotateEditor
          key={`${selectedFile.name}-${selectedFile.lastModified}-${selectedFile.size}`}
          file={selectedFile}
          onProcessedFileChange={handleProcessedFileChange}
        />
      )}

      {selectedFile && isPlainTextFile && (
        <section
          aria-label="Plain text preview"
          style={{
            marginTop: '16px',
            padding: '16px',
            borderRadius: '10px',
            border: `1px solid ${theme.border}`,
            backgroundColor: theme.surfaceElevated,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
            <strong style={{ fontSize: '14px', color: theme.text }}>
              Local Plain-Text Preview ({selectedFile.name})
            </strong>
            <span style={{ fontSize: '12px', color: '#065F46', backgroundColor: '#ECFDF5', padding: '2px 8px', borderRadius: '999px', fontWeight: 600 }}>
              Processed Locally (Offline)
            </span>
          </div>
          <pre
            style={{
              margin: 0,
              padding: '12px',
              borderRadius: '6px',
              backgroundColor: theme.surface,
              border: `1px solid ${theme.borderSubtle}`,
              color: theme.text,
              fontSize: '14px',
              maxHeight: '180px',
              overflowY: 'auto',
              whiteSpace: 'pre-wrap',
              fontFamily: 'inherit',
            }}
          >
            {localTextPreview === null
              ? 'Loading preview...'
              : localTextPreview.trim().length === 0
                ? '(File contains only whitespace)'
                : localTextPreview.slice(0, 1200) + (localTextPreview.length > 1200 ? '…' : '')}
          </pre>
        </section>
      )}

      {selectedFile && !isImageFile && !isPlainTextFile && (
        <section
          aria-label="Document file details"
          style={{
            marginTop: '16px',
            padding: '16px',
            borderRadius: '10px',
            border: `1px solid ${theme.border}`,
            backgroundColor: theme.surfaceElevated,
            color: theme.text,
            fontSize: '14px',
          }}
        >
          <strong style={{ color: theme.text, display: 'block', marginBottom: '4px' }}>
            {selectedFile.name} ({formatFileSize(selectedFile.size)})
          </strong>
          Preview unavailable; you can still process this supported file.
        </section>
      )}

      {/* 2. Extraction Mode, Language & Advanced Engine Controls */}
      {selectedFile && (
        <section
          aria-label="Extraction options"
          style={{
            marginTop: '18px',
            padding: '18px',
            borderRadius: '10px',
            border: `1px solid ${theme.border}`,
            backgroundColor: theme.surfaceElevated,
            color: theme.text,
          }}
        >
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: '18px',
              alignItems: 'flex-end',
              justifyContent: 'space-between',
            }}
          >
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '16px', alignItems: 'flex-end' }}>
              <div>
                <label
                  htmlFor="extraction-mode-select"
                  style={{ display: 'block', fontSize: '15px', fontWeight: 700, marginBottom: '6px', color: theme.text }}
                >
                  Extraction Mode
                </label>
                <select
                  id="extraction-mode-select"
                  value={extractionMode}
                  disabled={isPlainTextFile || isExtracting}
                  onChange={(e) => setExtractionMode(e.target.value as UiExtractionMode)}
                  style={{
                    padding: '9px 12px',
                    borderRadius: '6px',
                    border: `1px solid ${theme.border}`,
                    backgroundColor: isPlainTextFile ? theme.surface : theme.surfaceElevated,
                    color: theme.text,
                    fontSize: '14px',
                  }}
                >
                  <option value="AUTO_DETECT">Auto-Detect</option>
                  <option value="PRINTED_DOCUMENT">Printed Document</option>
                  <option value="DYSLEXIC_HANDWRITING">Dyslexic Handwriting ML</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="extraction-language-select"
                  style={{ display: 'block', fontSize: '15px', fontWeight: 700, marginBottom: '6px', color: theme.text }}
                >
                  Document Language
                </label>
                <select
                  id="extraction-language-select"
                  value={language}
                  disabled={isExtracting}
                  onChange={(e) => setLanguage(e.target.value as DocumentLanguage)}
                  style={{
                    padding: '9px 12px',
                    borderRadius: '6px',
                    border: `1px solid ${theme.border}`,
                    backgroundColor: theme.surfaceElevated,
                    color: theme.text,
                    fontSize: '14px',
                  }}
                >
                  <option value="en-US">English (US)</option>
                  <option value="en-GB">English (UK)</option>
                  <option value="ro-RO">Română (RO)</option>
                  <option value="bilingual-en-ro">Bilingual (EN + RO)</option>
                </select>
              </div>

              {!isPlainTextFile && extractionMode !== 'PRINTED_DOCUMENT' && (
                <div>
                  <button
                    type="button"
                    aria-expanded={showAdvancedModel}
                    onClick={() => setShowAdvancedModel((prev) => !prev)}
                    style={{
                      padding: '9px 12px',
                      borderRadius: '6px',
                      border: `1px solid ${theme.border}`,
                      backgroundColor: theme.surface,
                      color: theme.text,
                      fontSize: '15px',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    {showAdvancedModel ? 'Hide Advanced Options' : 'Advanced Options (OCR Engine)'}
                  </button>
                </div>
              )}
            </div>

            <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
              {isExtracting && (
                <button
                  type="button"
                  onClick={() => cancelPendingExtraction(true)}
                  style={{
                    padding: '11px 16px',
                    borderRadius: '6px',
                    border: `1px solid ${theme.border}`,
                    backgroundColor: theme.surfaceElevated,
                    color: theme.text,
                    fontWeight: 600,
                    fontSize: '14px',
                    cursor: 'pointer',
                  }}
                >
                  Cancel
                </button>
              )}

              <button
                type="button"
                disabled={isExtracting}
                onClick={() => void runExtraction()}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '8px',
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
                <Icon name="read" size={18} />
                {isExtracting
                  ? 'Reading your document...'
                  : isPlainTextFile
                    ? 'Read Local File'
                    : 'Read Document'}
              </button>
            </div>
          </div>

          {showAdvancedModel && !isPlainTextFile && extractionMode !== 'PRINTED_DOCUMENT' && (
            <div
              style={{
                marginTop: '14px',
                paddingTop: '14px',
                borderTop: `1px solid ${theme.borderSubtle}`,
                display: 'flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                gap: '12px',
              }}
            >
              <span style={{ fontSize: '15px', fontWeight: 700, color: theme.text }}>
                Handwriting OCR Engine:
              </span>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  disabled={isExtracting}
                  aria-pressed={ocrModel === 'trocr-onnx'}
                  onClick={() => setOcrModel('trocr-onnx')}
                  style={{
                    padding: '8px 12px',
                    borderRadius: '6px',
                    border: ocrModel === 'trocr-onnx' ? `2px solid ${theme.focus}` : `1px solid ${theme.border}`,
                    backgroundColor: ocrModel === 'trocr-onnx' ? theme.sentenceHighlight : theme.surfaceElevated,
                    color: ocrModel === 'trocr-onnx' ? theme.text : theme.text,
                    fontWeight: ocrModel === 'trocr-onnx' ? 700 : 500,
                    cursor: isExtracting ? 'not-allowed' : 'pointer',
                  }}
                >
                  TrOCR (Transformer)
                </button>
                <button
                  type="button"
                  disabled={isExtracting}
                  aria-pressed={ocrModel === 'crnn-bilstm-ctc'}
                  onClick={() => setOcrModel('crnn-bilstm-ctc')}
                  style={{
                    padding: '8px 12px',
                    borderRadius: '6px',
                    border:
                      ocrModel === 'crnn-bilstm-ctc' ? `2px solid ${theme.focus}` : `1px solid ${theme.border}`,
                    backgroundColor: ocrModel === 'crnn-bilstm-ctc' ? theme.sentenceHighlight : theme.surfaceElevated,
                    color: ocrModel === 'crnn-bilstm-ctc' ? theme.text : theme.text,
                    fontWeight: ocrModel === 'crnn-bilstm-ctc' ? 700 : 500,
                    cursor: isExtracting ? 'not-allowed' : 'pointer',
                  }}
                >
                  CRNN (BiLSTM-CTC)
                </button>
              </div>
            </div>
          )}

          <p style={{ marginTop: '10px', fontSize: '12px', color: theme.mutedText }}>
            {isPlainTextFile
              ? 'This .txt file is read directly in your browser without uploading to a server.'
              : 'Clicking "Read Document" sends the selected file to the extraction service. If the extraction backend is offline, a clearly labeled demonstration result is shown.'}
          </p>
        </section>
      )}

      {/* 3. Interactive Reconstruction Viewer, Review Panel & Multi-Page Controls */}
      {result && currentRange && (
        <section
          aria-label="Extraction result"
          aria-busy={isExtracting}
          style={{
            marginTop: '24px',
            padding: '20px',
            borderRadius: '10px',
            border: `1px solid ${theme.border}`,
            backgroundColor: theme.surfaceElevated,
            color: theme.text,
          }}
        >
          {/* Metadata badges & quick model comparison */}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '10px',
              paddingBottom: '14px',
              borderBottom: `1px solid ${theme.borderSubtle}`,
              marginBottom: '16px',
            }}
          >
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
              <span
                style={{
                  padding: '4px 10px',
                  borderRadius: '999px',
                  backgroundColor: theme.surface,
                  color: theme.text,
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
                Language: {result.language}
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
                  Demonstration Result (Mock Fallback)
                </span>
              )}
            </div>

            {result.sourceType !== 'PLAIN_TEXT' && extractionMode !== 'PRINTED_DOCUMENT' && (
              <button
                type="button"
                disabled={isExtracting}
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
                  cursor: isExtracting ? 'not-allowed' : 'pointer',
                }}
              >
                Compare with {ocrModel === 'trocr-onnx' ? 'CRNN' : 'TrOCR'}
              </button>
            )}
          </div>

          {isMockResult && (
            <div
              style={{
                marginBottom: '16px',
                padding: '10px 14px',
                borderRadius: '8px',
                backgroundColor: '#FFFBEB',
                border: '1px solid #FDE68A',
                color: '#92400E',
                fontSize: '15px',
              }}
            >
              <strong>Demonstration result:</strong> The extraction API is currently unreachable, so
              sample reconstruction text is displayed to let you preview the review and reader
              workflow.
            </div>
          )}

          {/* Mode selector (Assisted Reading vs Literal Transcription) + bulk review actions */}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '12px',
              marginBottom: '10px',
            }}
          >
            <div
              role="radiogroup"
              aria-label="Reading mode"
              style={{
                display: 'inline-flex',
                borderRadius: '8px',
                border: `1px solid ${theme.border}`,
                overflow: 'hidden',
              }}
            >
              <button
                type="button"
                role="radio"
                aria-checked={viewMode === 'assisted'}
                onClick={() => {
                  setViewMode('assisted');
                  setStatusAnnouncement('Assisted Reading Mode. Showing suggested words.');
                }}
                style={{
                  padding: '8px 14px',
                  border: 'none',
                  backgroundColor: viewMode === 'assisted' ? theme.focus : theme.surface,
                  color: viewMode === 'assisted' ? theme.onFocus : theme.text,
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                Assisted Reading Mode
              </button>
              <button
                type="button"
                role="radio"
                aria-checked={viewMode === 'literal'}
                onClick={() => {
                  setViewMode('literal');
                  setStatusAnnouncement('Literal Transcription. Showing machine transcription.');
                }}
                style={{
                  padding: '8px 14px',
                  border: 'none',
                  backgroundColor: viewMode === 'literal' ? theme.focus : theme.surface,
                  color: viewMode === 'literal' ? theme.onFocus : theme.text,
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                Literal Transcription
              </button>
            </div>

            {reviewableSpans.length > 0 ? (
              <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                <span style={{ fontSize: '15px', color: theme.mutedText, fontWeight: 500 }}>
                  {suggestedActiveCount} / {reviewableSpans.length} suggested words active
                </span>
                {currentPageReviewableSpans.length > 0 && (
                  <button
                    type="button"
                    onClick={() =>
                      setActiveReviewSpanIdx((prev) =>
                        prev === null ? currentPageReviewableSpans[0].idx : null,
                      )
                    }
                    style={{
                      padding: '6px 10px',
                      borderRadius: '6px',
                      border: `1px solid ${theme.focus}`,
                      backgroundColor: theme.surfaceElevated,
                      color: '#155EEF',
                      fontSize: '12px',
                      fontWeight: 700,
                      cursor: 'pointer',
                    }}
                  >
                    {activeReviewSpanIdx === null
                      ? `Review suggestions (${currentPageReviewableSpans.length})`
                      : 'Close Review'}
                  </button>
                )}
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
                  Use All Suggested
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
                  Keep All Original
                </button>
              </div>
            ) : (
              <span style={{ fontSize: '15px', color: theme.mutedText }}>No suggested changes.</span>
            )}
          </div>

          <p style={{ fontSize: '15px', color: theme.mutedText, marginBottom: '14px' }}>
            Assisted reading includes suggested words. You can review or keep the transcription.
          </p>

          {/* Docked accessible review inspector (never clips off-screen, keyboard & touch friendly) */}
          {activeReviewEntry && (
            <div
              role="region"
              aria-label="Review suggested reading"
              style={{
                marginBottom: '16px',
                padding: '14px 16px',
                borderRadius: '8px',
                backgroundColor: theme.surface,
                border: `2px solid ${theme.focus}`,
                color: theme.text,
              }}
            >
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '8px',
                  marginBottom: '8px',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: '14px' }}>Review suggested reading</strong>
                  <span
                    style={{
                      fontSize: '11px',
                      fontWeight: 700,
                      padding: '2px 8px',
                      borderRadius: '999px',
                      backgroundColor: theme.surface,
                      border: `1px solid ${theme.borderSubtle}`,
                      color: theme.text,
                    }}
                  >
                    {formatCorrectionKind(activeReviewEntry.span.correctionKind)}
                  </span>
                  {activePositionInPageReview >= 0 && (
                    <span style={{ fontSize: '12px', color: theme.mutedText }}>
                      Suggestion {activePositionInPageReview + 1} of{' '}
                      {currentPageReviewableSpans.length} on this page
                    </span>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => setActiveReviewSpanIdx(null)}
                  style={{
                    padding: '4px 10px',
                    borderRadius: '6px',
                    border: `1px solid ${theme.border}`,
                    backgroundColor: theme.surfaceElevated,
                    color: theme.text,
                    fontSize: '12px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Close (Esc)
                </button>
              </div>

              <div style={{ fontSize: '15px', marginBottom: '6px' }}>
                <strong>Written:</strong>{' '}
                <code
                  style={{
                    backgroundColor: '#FEF3C7',
                    color: '#92400E',
                    fontWeight: 700,
                  }}
                >
                  {activeReviewEntry.span.literalText}
                </code>{' '}
                → <strong>Read as:</strong>{' '}
                <code
                  style={{
                    backgroundColor: '#DBEAFE',
                    color: '#1E3A8A',
                    fontWeight: 700,
                  }}
                >
                  {activeReviewEntry.span.reconstructedText}
                </code>
              </div>

              <div style={{ fontSize: '12px', color: theme.mutedText, marginBottom: '10px' }}>
                Written means the machine transcription here; check the image if it seems different.
                Current choice:{' '}
                <strong>
                  {getEffectiveDecision(activeReviewEntry.idx) === 'reverted'
                    ? 'Keeping transcription'
                    : getEffectiveDecision(activeReviewEntry.idx) === 'accepted'
                      ? 'Using suggested reading (confirmed)'
                      : 'Using suggested reading (default)'}
                </strong>
                .
              </div>

              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                <button
                  type="button"
                  onClick={() => setSingleDecision(activeReviewEntry.idx, 'accepted')}
                  style={{
                    padding: '7px 12px',
                    borderRadius: '6px',
                    border: 'none',
                    backgroundColor: '#155EEF',
                    color: '#FFFFFF',
                    fontSize: '15px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Use suggested reading
                </button>
                <button
                  type="button"
                  onClick={() => setSingleDecision(activeReviewEntry.idx, 'reverted')}
                  style={{
                    padding: '7px 12px',
                    borderRadius: '6px',
                    border: '1px solid #D97706',
                    backgroundColor: '#FFFBEB',
                    color: '#92400E',
                    fontSize: '15px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Keep transcription
                </button>
                <button
                  type="button"
                  disabled={getEffectiveDecision(activeReviewEntry.idx) === 'unreviewed'}
                  onClick={() => setSingleDecision(activeReviewEntry.idx, 'unreviewed')}
                  style={{
                    padding: '7px 12px',
                    borderRadius: '6px',
                    border: `1px solid ${theme.border}`,
                    backgroundColor:
                      getEffectiveDecision(activeReviewEntry.idx) === 'unreviewed'
                        ? theme.surface
                        : theme.surfaceElevated,
                    color:
                      getEffectiveDecision(activeReviewEntry.idx) === 'unreviewed'
                        ? '#94A3B8'
                        : theme.text,
                    fontSize: '15px',
                    fontWeight: 600,
                    cursor:
                      getEffectiveDecision(activeReviewEntry.idx) === 'unreviewed'
                        ? 'not-allowed'
                        : 'pointer',
                  }}
                >
                  Reset decision
                </button>

                {currentPageReviewableSpans.length > 1 && (
                  <div style={{ marginLeft: 'auto', display: 'flex', gap: '6px' }}>
                    <button
                      type="button"
                      disabled={activePositionInPageReview <= 0}
                      onClick={() => {
                        if (activePositionInPageReview > 0) {
                          setActiveReviewSpanIdx(
                            currentPageReviewableSpans[activePositionInPageReview - 1].idx,
                          );
                        }
                      }}
                      style={{
                        padding: '7px 10px',
                        borderRadius: '6px',
                        border: `1px solid ${theme.border}`,
                        backgroundColor:
                          activePositionInPageReview <= 0 ? theme.surface : theme.surfaceElevated,
                        color: activePositionInPageReview <= 0 ? '#94A3B8' : theme.text,
                        fontSize: '12px',
                        fontWeight: 600,
                        cursor: activePositionInPageReview <= 0 ? 'not-allowed' : 'pointer',
                      }}
                    >
                      ← Previous suggestion
                    </button>
                    <button
                      type="button"
                      disabled={
                        activePositionInPageReview < 0 ||
                        activePositionInPageReview >= currentPageReviewableSpans.length - 1
                      }
                      onClick={() => {
                        if (
                          activePositionInPageReview >= 0 &&
                          activePositionInPageReview < currentPageReviewableSpans.length - 1
                        ) {
                          setActiveReviewSpanIdx(
                            currentPageReviewableSpans[activePositionInPageReview + 1].idx,
                          );
                        }
                      }}
                      style={{
                        padding: '7px 10px',
                        borderRadius: '6px',
                        border: `1px solid ${theme.border}`,
                        backgroundColor:
                          activePositionInPageReview >= currentPageReviewableSpans.length - 1
                            ? theme.surface
                            : theme.surfaceElevated,
                        color:
                          activePositionInPageReview >= currentPageReviewableSpans.length - 1
                            ? '#94A3B8'
                            : theme.text,
                        fontSize: '12px',
                        fontWeight: 600,
                        cursor:
                          activePositionInPageReview >= currentPageReviewableSpans.length - 1
                            ? 'not-allowed'
                            : 'pointer',
                      }}
                    >
                      Next suggestion →
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Reading text with accessible dotted-underline suggestion markers */}
          <div
            className="reading-measure"
            style={{
              padding: '24px',
              borderRadius: '8px',
              backgroundColor: theme.background,
              border: `1px solid ${theme.border}`,
              fontSize: '18px',
              lineHeight: 1.85,
              color: theme.text,
              minHeight: '140px',
              whiteSpace: 'pre-wrap',
            }}
          >
            {renderPageContent()}
          </div>

          {currentPageReviewableSpans.length > 0 && (
            <div style={{ marginTop: '8px', fontSize: '12px', color: theme.mutedText }}>
              Tip: Select any underlined word chip above to compare the literal transcription with
              the suggested reading.
            </div>
          )}

          {/* Bottom bar: Multi-page navigation & Open in Reader handoff */}
          <div
            style={{
              marginTop: '20px',
              paddingTop: '16px',
              borderTop: `1px solid ${theme.borderSubtle}`,
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '12px',
            }}
          >
            <nav
              aria-label="Document pages"
              style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}
            >
              {result.pages.length > 1 ? (
                <>
                  <button
                    type="button"
                    disabled={currentPageIdx === 0}
                    onClick={() => handlePageChange(currentPageIdx - 1)}
                    style={{
                      padding: '7px 12px',
                      borderRadius: '6px',
                      border: `1px solid ${theme.border}`,
                      backgroundColor: currentPageIdx === 0 ? theme.surface : theme.surfaceElevated,
                      color: currentPageIdx === 0 ? '#94A3B8' : theme.text,
                      fontWeight: 600,
                      cursor: currentPageIdx === 0 ? 'not-allowed' : 'pointer',
                    }}
                  >
                    ← Previous page
                  </button>
                  <span style={{ fontSize: '14px', fontWeight: 600, color: theme.text }}>
                    Page {currentPageIdx + 1} of {result.pages.length}
                  </span>
                  <button
                    type="button"
                    disabled={currentPageIdx >= result.pages.length - 1}
                    onClick={() => handlePageChange(currentPageIdx + 1)}
                    style={{
                      padding: '7px 12px',
                      borderRadius: '6px',
                      border: `1px solid ${theme.border}`,
                      backgroundColor:
                        currentPageIdx >= result.pages.length - 1 ? theme.surface : theme.surfaceElevated,
                      color:
                        currentPageIdx >= result.pages.length - 1 ? '#94A3B8' : theme.text,
                      fontWeight: 600,
                      cursor:
                        currentPageIdx >= result.pages.length - 1 ? 'not-allowed' : 'pointer',
                    }}
                  >
                    Next page →
                  </button>

                  {result.pages.length > 2 && (
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <label htmlFor="studio-page-jump" style={{ fontSize: '15px', color: theme.mutedText }}>
                        Go to:
                      </label>
                      <input
                        id="studio-page-jump"
                        type="number"
                        min={1}
                        max={result.pages.length}
                        value={goToPageInput}
                        onChange={(e) => setGoToPageInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            handleGoToPage();
                          }
                        }}
                        style={{
                          width: '60px',
                          padding: '6px 8px',
                          borderRadius: '6px',
                          border: `1px solid ${theme.border}`,
                          backgroundColor: theme.surfaceElevated,
                          color: theme.text,
                        }}
                      />
                      <button
                        type="button"
                        onClick={handleGoToPage}
                        style={{
                          padding: '6px 10px',
                          borderRadius: '6px',
                          border: `1px solid ${theme.border}`,
                          backgroundColor: theme.surface,
                          color: theme.text,
                          fontWeight: 600,
                          cursor: 'pointer',
                        }}
                      >
                        Go
                      </button>
                    </div>
                  )}
                </>
              ) : (
                <span style={{ fontSize: '14px', fontWeight: 600, color: theme.text }}>
                  Page 1 of 1
                </span>
              )}
            </nav>

            <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
              {result.pages.length > 1 && (
                <label
                  style={{
                    fontSize: '15px',
                    color: theme.text,
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    cursor: 'pointer',
                  }}
                >
                  <input
                    type="checkbox"
                    checked={sendAllPages}
                    onChange={(e) => setSendAllPages(e.target.checked)}
                  />
                  Include all {result.pages.length} pages
                </label>
              )}

              <button
                type="button"
                disabled={!hasExtractedText}
                onClick={handleOpenInReader}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '8px',
                  padding: '11px 18px',
                  borderRadius: '6px',
                  border: 'none',
                  backgroundColor: hasExtractedText ? '#7E22CE' : '#94A3B8',
                  color: '#FFFFFF',
                  fontWeight: 700,
                  fontSize: '14px',
                  cursor: hasExtractedText ? 'pointer' : 'not-allowed',
                }}
              >
                <Icon name="read" size={18} />
                Open in Dyslexia Reader →
              </button>
            </div>
          </div>

          {pageJumpError && (
            <div role="alert" style={{ marginTop: '8px', fontSize: '15px', color: '#991B1B' }}>
              {pageJumpError}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
