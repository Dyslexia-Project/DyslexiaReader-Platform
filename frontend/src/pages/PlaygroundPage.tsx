import { useCallback, useEffect, useRef, useState, useMemo, type MouseEvent, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ProfileEditor } from '../components/ProfileEditor';
import { Icon } from '../components/Icon';
import { useAuth } from '../context/AuthContext';
import { useProfile } from '../context/ProfileContext';
import type { PresetSummary } from '../types/profile';
import {
  COLOR_THEME_PALETTES,
  getFontFamilyCSS,
  OFFLINE_PRESETS,
  toCanonicalProfile,
} from '../types/profile';
import type {
  DocumentExtractResponse,
  ReaderImportState,
  SpanDecision,
} from '../types/document';
import { exportProfileJson } from '../utils/exportProfile';
import { applySyllableSplit, splitWordSyllables } from '../utils/textTransform';
import {
  clearStudyMetricsStorage,
  createInitialStudyMetrics,
  exportStudyCsv,
  exportStudyJson,
  loadStudyMetrics,
  persistStudyMetrics,
  type UsabilityStudyMetrics,
} from '../utils/usabilityTelemetry';

interface SpeechMark {
  time: number;
  duration: number;
  type: 'sentence' | 'word';
  start: number;
  end: number;
  value: string;
}

interface TextSegment {
  text: string;
  start: number;
  end: number;
  isWord: boolean;
  wordIndex: number;
}

function segmentText(text: string): { segments: TextSegment[]; words: TextSegment[] } {
  const segments: TextSegment[] = [];
  const words: TextSegment[] = [];
  const regex = /(\s+|\S+)/g;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(text)) !== null) {
    const value = match[0];
    const isWord = /\S/.test(value);
    const segment: TextSegment = {
      text: value,
      start: match.index,
      end: match.index + value.length,
      isWord,
      wordIndex: isWord ? words.length : -1,
    };
    segments.push(segment);
    if (isWord) {
      words.push(segment);
    }
  }
  return { segments, words };
}

function renderFormattedWord(word: string, syllableSplit: boolean, bionicReading: boolean): ReactNode {
  const displayed = syllableSplit ? applySyllableSplit(word) : word;
  if (!bionicReading) {
    return displayed;
  }
  const chars = Array.from(displayed);
  if (chars.length <= 1) {
    return <strong>{displayed}</strong>;
  }
  const mid = Math.ceil(chars.length / 2);
  return (
    <>
      <strong>{chars.slice(0, mid).join('')}</strong>
      {chars.slice(mid).join('')}
    </>
  );
}

const DEFAULT_SAMPLE_TEXT =
  'Dyslexia is a neurodivergent condition that affects how the brain processes written text. Adjusting typographic controls, letter spacing, and line focus significantly improves readability and comprehension. When line width is adjusted between 45 and 65 characters, it reduces visual crowding and prevents readers from losing their place across lines.';

// Pure composition of a page's displayed text for the given mode + decisions,
// defined at module scope so initial state and callbacks share it cleanly.
function composePageText(
  doc: DocumentExtractResponse,
  pageIdx: number,
  mode: 'assisted' | 'literal',
  decisions: Record<number, SpanDecision>,
): string {
  const PAGE_JOIN_LEN = 2; // "\n\n"
  let cursor = 0;
  let rangeStart = -1;
  let rangeEnd = -1;
  let activePage: DocumentExtractResponse['pages'][number] | null = null;
  doc.pages.forEach((page, idx) => {
    const start = cursor;
    const end = start + page.text.length;
    cursor = end + (idx < doc.pages.length - 1 ? PAGE_JOIN_LEN : 0);
    if (idx === pageIdx) {
      rangeStart = start;
      rangeEnd = end;
      activePage = page;
    }
  });
  if (!activePage) return '';
  const page: DocumentExtractResponse['pages'][number] = activePage;
  const entries = doc.wordSpans
    .map((span, idx) => ({ span, idx }))
    .filter(({ span }) => span.start >= rangeStart && span.end <= rangeEnd)
    .sort((a, b) => a.span.start - b.span.start);

  if (mode === 'literal' && typeof page.rawText === 'string' && page.rawText.length > 0) {
    return page.rawText;
  }

  let out = '';
  let cur = 0;
  for (const { span, idx } of entries) {
    const rs = span.start - rangeStart;
    const re = span.end - rangeStart;
    if (rs < cur || rs < 0 || re > page.text.length) continue;
    let word: string;
    if (mode === 'literal') {
      word = span.literalText;
    } else {
      word = (decisions[idx] ?? 'unreviewed') === 'reverted' ? span.literalText : span.reconstructedText;
    }
    out += page.text.slice(cur, rs) + word;
    cur = re;
  }
  return out + page.text.slice(cur);
}

export function PlaygroundPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const navState = location.state as ReaderImportState | null;
  const initialImportedText =
    navState?.importedText && navState.importedText.trim().length > 0
      ? navState.importedText
      : null;

  const { profile, setProfile } = useProfile();
  const [syllableSplit, setSyllableSplit] = useState<boolean>(false);
  const [presets, setPresets] = useState<PresetSummary[]>(OFFLINE_PRESETS);
  const [selectedPresetName, setSelectedPresetName] = useState<string>(
    OFFLINE_PRESETS[0].displayName,
  );
  const [shareCodeInput, setShareCodeInput] = useState<string>('');
  const [generatedShareCode, setGeneratedShareCode] = useState<string>('');

  // Structured extraction document handed over from the Upload Studio.
  const [importedDoc, setImportedDoc] = useState<DocumentExtractResponse | null>(
    navState?.extractionResult ?? null,
  );
  const [docSpanDecisions, setDocSpanDecisions] = useState<Record<number, SpanDecision>>(
    navState?.spanDecisions ?? {},
  );
  const [docViewMode, setDocViewMode] = useState<'assisted' | 'literal'>(
    navState?.viewMode ?? 'assisted',
  );
  const [docPageIdx, setDocPageIdx] = useState<number>(navState?.activePage ?? 0);

  const [sampleText, setSampleText] = useState<string>(() => {
    if (navState?.extractionResult) {
      return composePageText(
        navState.extractionResult,
        navState.activePage ?? 0,
        navState.viewMode ?? 'assisted',
        navState.spanDecisions ?? {},
      );
    }
    return initialImportedText ?? DEFAULT_SAMPLE_TEXT;
  });

  // Audio & Karaoke TTS State
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [activeWordIndex, setActiveWordIndex] = useState<number | null>(null);
  const [selectedWord, setSelectedWord] = useState<string | null>(null);
  const [studyMetrics, setStudyMetrics] = useState<UsabilityStudyMetrics>(() =>
    loadStudyMetrics(profile, false),
  );
  const lastSpokenTextRef = useRef<string>('');
  const playbackStartedAtMsRef = useRef<number | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>(() =>
    initialImportedText
      ? navState?.fileName
        ? `Loaded reconstructed text from "${navState.fileName}" in Upload Studio.`
        : 'Loaded reconstructed text from Upload Studio.'
      : '',
  );

  const { isAuthenticated, token } = useAuth();
  const [profileEtag, setProfileEtag] = useState<string | null>(null);
  const activeEtag = isAuthenticated && token ? profileEtag : null;

  // Mouse tracking state for the interactive reading ruler spotlight
  const [rulerY, setRulerY] = useState<number>(0);
  const previewRef = useRef<HTMLDivElement>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const markTimersRef = useRef<number[]>([]);
  const playbackRequestIdRef = useRef<number>(0);
  const ttsAbortRef = useRef<AbortController | null>(null);
  const studySnapshotRef = useRef({ profile, syllableSplit });
  useEffect(() => {
    studySnapshotRef.current = { profile, syllableSplit };
  }, [profile, syllableSplit]);

  const updateStudyMetrics = useCallback((
    updater: (prev: UsabilityStudyMetrics) => UsabilityStudyMetrics,
  ) => {
    setStudyMetrics((prev) => {
      const next = updater({
        ...prev,
        activeProfileSnapshot: {
          ...studySnapshotRef.current.profile,
          syllableSplit: studySnapshotRef.current.syllableSplit,
        },
      });
      persistStudyMetrics(next);
      return next;
    });
  }, []);

  const recordTtsPlaybackFinished = useCallback(() => {
    const startedAt = playbackStartedAtMsRef.current;
    playbackStartedAtMsRef.current = null;
    if (startedAt === null) return;
    const elapsedSec = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
    updateStudyMetrics((prev) => {
      if (!prev.optIn) return prev;
      const totalSec = prev.activeReadingSeconds + elapsedSec;
      const wpm = totalSec > 0 ? Math.round((prev.wordsPlayedTts / totalSec) * 60) : 0;
      return {
        ...prev,
        activeReadingSeconds: totalSec,
        estimatedEffectiveWpm: wpm,
      };
    });
  }, [updateStudyMetrics]);

  const handleToggleSyllableSplit = (nextValue: boolean) => {
    setSyllableSplit(nextValue);
    updateStudyMetrics((prev) =>
      prev.optIn
        ? {
            ...prev,
            syllableSplitToggles: prev.syllableSplitToggles + 1,
            activeProfileSnapshot: { ...studySnapshotRef.current.profile, syllableSplit: nextValue },
          }
        : prev,
    );
  };

  const handleInspectWord = (rawWord: string) => {
    const cleaned = rawWord.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '');
    if (!cleaned) return;
    setSelectedWord(cleaned);
    updateStudyMetrics((prev) =>
      prev.optIn
        ? { ...prev, wordInspectionsCount: prev.wordInspectionsCount + 1 }
        : prev,
    );
  };

  const handleSpeakSelectedWord = (word: string) => {
    if (!('speechSynthesis' in window) || typeof SpeechSynthesisUtterance === 'undefined') {
      setStatusMessage('Browser speech synthesis is unavailable for single-word pronunciation.');
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(word);
    utterance.rate = 0.85;
    window.speechSynthesis.speak(utterance);
  };

  const clearPlayback = useCallback(() => {
    playbackRequestIdRef.current += 1;
    if (ttsAbortRef.current) {
      ttsAbortRef.current.abort();
      ttsAbortRef.current = null;
    }
    recordTtsPlaybackFinished();
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.src = '';
      audioRef.current = null;
    }
    for (const id of markTimersRef.current) {
      window.clearTimeout(id);
    }
    markTimersRef.current = [];
    setIsPlaying(false);
    setActiveWordIndex(null);
  }, [recordTtsPlaybackFinished]);

  // Clear one-time router import state after consumption so page refresh keeps user edits
  useEffect(() => {
    if (navState?.importedText) {
      navigate(location.pathname, { replace: true, state: null });
    }
  }, [navState?.importedText, location.pathname, navigate]);

  // Load cloud profile with ETag when signed in
  useEffect(() => {
    if (!isAuthenticated || !token) return;

    let active = true;
    const fetchCloudProfile = async () => {
      try {
        const res = await fetch('/api/v1/profiles/me', {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!res.ok) {
          if (active && (res.status === 404 || res.status >= 500)) {
            setProfileEtag('"mock-etag-v1"');
          }
          return;
        }
        if (!active) return;
        const etag = res.headers.get('ETag');
        if (etag) setProfileEtag(etag);
        const raw = await res.json();
        setProfile(toCanonicalProfile(raw));
        setStatusMessage(`Cloud profile synced${etag ? ` (ETag: ${etag})` : ''}.`);
      } catch {
        if (active) setProfileEtag('"mock-etag-v1"');
      }
    };

    void fetchCloudProfile();
    return () => {
      active = false;
    };
  }, [isAuthenticated, token, setProfile]);

  useEffect(() => {
    let active = true;
    const loadPresetsOnMount = async () => {
      try {
        const res = await fetch('/api/v1/profiles/presets');
        if (!res.ok) return;
        const data = (await res.json()) as Array<{ displayName?: unknown; profile?: unknown }>;
        if (!active || !Array.isArray(data) || data.length === 0) return;
        const normalized: PresetSummary[] = data
          .filter((item) => typeof item?.displayName === 'string')
          .map((item) => ({
            displayName: item.displayName as string,
            profile: toCanonicalProfile(item.profile),
          }));
        if (normalized.length > 0) {
          setPresets(normalized);
          setSelectedPresetName(normalized[0].displayName);
        }
      } catch {
        // Offline fallback keeps built-in presets available.
      }
    };
    void loadPresetsOnMount();
    return () => {
      active = false;
      clearPlayback();
    };
  }, [clearPlayback]);

  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    if (!profile.aids.readingRuler || !previewRef.current) return;
    const rect = previewRef.current.getBoundingClientRect();
    setRulerY(e.clientY - rect.top);
  };

  const themePalette = COLOR_THEME_PALETTES[profile.theme];

  // ---- Imported structured document (from Upload Studio) ----
  const PAGE_JOIN = '\n\n';

  const docPageRanges = useMemo(() => {
    if (!importedDoc) return [];
    let cursor = 0;
    return importedDoc.pages.map((page, idx) => {
      const start = cursor;
      const end = start + page.text.length;
      cursor = end + (idx < importedDoc.pages.length - 1 ? PAGE_JOIN.length : 0);
      return { page, start, end };
    });
  }, [importedDoc]);

  const docCurrentRange = docPageRanges[docPageIdx] ?? null;

  const docCurrentSpans = useMemo(() => {
    if (!importedDoc || !docCurrentRange) return [];
    return importedDoc.wordSpans
      .map((span, idx) => ({ span, idx }))
      .filter(({ span }) => span.start >= docCurrentRange.start && span.end <= docCurrentRange.end);
  }, [importedDoc, docCurrentRange]);

  const docReviewableSpans = useMemo(
    () =>
      docCurrentSpans.filter(
        ({ span }) =>
          span.literalText !== span.reconstructedText || span.correctionKind !== 'NONE',
      ),
    [docCurrentSpans],
  );

  const setAllDocDecisions = (decision: SpanDecision) => {
    if (!importedDoc) return;
    const next = { ...docSpanDecisions };
    for (const { idx } of docReviewableSpans) next[idx] = decision;
    setDocSpanDecisions(next);
    clearPlayback();
    setSampleText(composePageText(importedDoc, docPageIdx, docViewMode, next));
    setStatusMessage(
      decision === 'accepted'
        ? 'Using every suggested reading on this page.'
        : 'Keeping the literal transcription on this page.',
    );
  };

  const handleDocViewMode = (mode: 'assisted' | 'literal') => {
    if (!importedDoc) return;
    setDocViewMode(mode);
    clearPlayback();
    setSampleText(composePageText(importedDoc, docPageIdx, mode, docSpanDecisions));
    setStatusMessage(mode === 'assisted' ? 'Assisted reading mode.' : 'Literal transcription mode.');
  };

  const closeImportedDoc = () => {
    setImportedDoc(null);
    clearPlayback();
    setStatusMessage('Closed imported document. Showing editable sample text.');
    setSampleText(DEFAULT_SAMPLE_TEXT);
  };

  const handleDocPageChange = (nextIdx: number) => {
    if (!importedDoc) return;
    const bounded = Math.max(0, Math.min(importedDoc.pages.length - 1, nextIdx));
    clearPlayback();
    setDocPageIdx(bounded);
    setSampleText(composePageText(importedDoc, bounded, docViewMode, docSpanDecisions));
    setStatusMessage(`Page ${bounded + 1} of ${importedDoc.pages.length}.`);
  };

  const handleCloudTtsPreview = async () => {
    if (isPlaying) {
      clearPlayback();
      return;
    }

    if (!sampleText.trim()) {
      setStatusMessage('Enter or import some text before starting speech playback.');
      return;
    }

    setStatusMessage('Synthesizing speech...');
    setIsPlaying(true);

    const requestId = ++playbackRequestIdRef.current;
    ttsAbortRef.current?.abort();
    const abortController = new AbortController();
    ttsAbortRef.current = abortController;

    const { words } = segmentText(sampleText);
    const isReplay = lastSpokenTextRef.current === sampleText.trim();
    lastSpokenTextRef.current = sampleText.trim();
    playbackStartedAtMsRef.current = Date.now();
    updateStudyMetrics((prev) =>
      prev.optIn
        ? {
            ...prev,
            ttsPlayCount: prev.ttsPlayCount + 1,
            ttsReplayCount: prev.ttsReplayCount + (isReplay ? 1 : 0),
            wordsPlayedTts: prev.wordsPlayedTts + words.length,
          }
        : prev,
    );

    try {
      const response = await fetch('/api/v1/speech/synthesize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text: sampleText,
          voiceId: 'en-US-Neural2-F',
          speed: 1.0,
          language: 'en-US',
        }),
        signal: abortController.signal,
      });

      if (requestId !== playbackRequestIdRef.current) {
        return;
      }

      if (!response.ok) {
        throw new Error('Backend TTS endpoint unavailable');
      }

      const data = (await response.json()) as {
        audioMimeType?: string;
        audioBase64?: string;
        speechMarks?: SpeechMark[];
        cacheHit?: boolean;
      };

      if (requestId !== playbackRequestIdRef.current) {
        return;
      }

      if (!data.audioBase64) {
        throw new Error('Backend response missing audio payload');
      }

      const mime = data.audioMimeType || 'audio/mpeg';
      const audio = new Audio(`data:${mime};base64,${data.audioBase64}`);
      audioRef.current = audio;

      const wordMarks = Array.isArray(data.speechMarks)
        ? data.speechMarks.filter((mark) => mark.type === 'word')
        : [];

      const scheduleHighlights = () => {
        if (!profile.aids.bimodalHighlighting) return;
        for (const mark of wordMarks) {
          const tokenIndex = words.findIndex(
            (token) => mark.start >= token.start && mark.start < token.end,
          );
          if (tokenIndex >= 0) {
            const timerId = window.setTimeout(() => {
              setActiveWordIndex(tokenIndex);
            }, Math.max(0, mark.time));
            markTimersRef.current.push(timerId);
          }
        }
      };

      audio.onended = () => {
        if (requestId !== playbackRequestIdRef.current) return;
        clearPlayback();
        setStatusMessage('Cloud TTS playback completed.');
      };
      audio.onerror = () => {
        if (requestId !== playbackRequestIdRef.current) return;
        clearPlayback();
        setStatusMessage('Cloud audio could not play; check browser audio settings.');
      };

      await audio.play();
      if (requestId !== playbackRequestIdRef.current) {
        audio.pause();
        audio.src = '';
        return;
      }
      scheduleHighlights();
      setStatusMessage(
        data.cacheHit
          ? 'Playing Cloud TTS (served from platform cache).'
          : 'Playing Cloud TTS from Spring Boot backend.',
      );
    } catch {
      if (requestId !== playbackRequestIdRef.current || abortController.signal.aborted) {
        return;
      }
      // Browser Web Speech fallback when backend or Google TTS API key is unavailable
      if (!('speechSynthesis' in window) || typeof SpeechSynthesisUtterance === 'undefined') {
        clearPlayback();
        setStatusMessage('Cloud TTS is unavailable and this browser does not support Web Speech.');
        return;
      }

      setStatusMessage('Playing TTS Preview (Browser Web Speech fallback)...');
      const utterance = new SpeechSynthesisUtterance(sampleText);
      utterance.rate = 0.95;

      utterance.onboundary = (event) => {
        if (requestId !== playbackRequestIdRef.current) return;
        if (!profile.aids.bimodalHighlighting || event.name !== 'word') return;
        const idx = words.findIndex(
          (token) => event.charIndex >= token.start && event.charIndex < token.end,
        );
        if (idx >= 0) {
          setActiveWordIndex(idx);
        }
      };

      utterance.onend = () => {
        if (requestId !== playbackRequestIdRef.current) return;
        clearPlayback();
        setStatusMessage('TTS playback completed.');
      };

      utterance.onerror = () => {
        if (requestId !== playbackRequestIdRef.current) return;
        clearPlayback();
        setStatusMessage('Browser speech playback stopped or could not start.');
      };

      window.speechSynthesis.speak(utterance);
    }
  };

  const handleLoadPreset = async () => {
    setStatusMessage(`Loading preset "${selectedPresetName}"...`);
    try {
      const res = await fetch('/api/v1/profiles/presets');
      if (!res.ok) throw new Error('Preset API unavailable');
      const data = (await res.json()) as Array<{ displayName?: unknown; profile?: unknown }>;
      if (!Array.isArray(data) || data.length === 0) {
        throw new Error('No presets returned');
      }
      const normalized: PresetSummary[] = data
        .filter((item) => typeof item?.displayName === 'string')
        .map((item) => ({
          displayName: item.displayName as string,
          profile: toCanonicalProfile(item.profile),
        }));
      setPresets(normalized);
      const chosen =
        normalized.find((item) => item.displayName === selectedPresetName) ?? normalized[0];
      setSelectedPresetName(chosen.displayName);
      setProfile(chosen.profile);
      setStatusMessage(`Loaded preset "${chosen.displayName}" from Spring Boot backend.`);
    } catch {
      const fallback =
        presets.find((item) => item.displayName === selectedPresetName) ?? OFFLINE_PRESETS[0];
      setProfile(fallback.profile);
      setStatusMessage(`Backend unreachable; applied local preset "${fallback.displayName}".`);
    }
  };

  const handleShareToDesktop = async () => {
    setStatusMessage('Sharing profile to Platform for Desktop sync...');
    try {
      const canonical = toCanonicalProfile(profile);
      const res = await fetch('/api/v1/profiles/share', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(canonical),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = (await res.json()) as { code?: string };
      if (!data.code) {
        throw new Error('Response missing share code');
      }
      setGeneratedShareCode(data.code);
      setShareCodeInput(data.code);
      if (navigator.clipboard?.writeText) {
        void navigator.clipboard.writeText(data.code).catch(() => {});
      }
      setStatusMessage(
        `Share code ${data.code} created & copied! Enter it in Desktop -> Platform -> Import Share Code.`,
      );
    } catch (err) {
      const reason = err instanceof Error ? err.message : 'Backend unavailable';
      setStatusMessage(
        `Could not generate share code (${reason}). You can still Export Profile JSON for Desktop.`,
      );
    }
  };

  const handleImportShareCode = async () => {
    const code = shareCodeInput.trim().toUpperCase();
    if (!code) {
      setStatusMessage('Enter an 8-character share code first.');
      return;
    }
    setStatusMessage(`Fetching shared profile ${code}...`);
    try {
      const res = await fetch(`/api/v1/profiles/share/${encodeURIComponent(code)}`);
      if (!res.ok) {
        throw new Error(res.status === 404 ? 'Share code not found' : `HTTP ${res.status}`);
      }
      const raw = await res.json();
      setProfile(toCanonicalProfile(raw));
      setStatusMessage(`Loaded shared profile ${code} from Platform!`);
    } catch (err) {
      const reason = err instanceof Error ? err.message : 'Request failed';
      setStatusMessage(`Failed to load share code ${code}: ${reason}`);
    }
  };

  const handleExportProfile = () => {
    exportProfileJson(profile);
    setStatusMessage(
      'Schema-v1 reading-profile.json exported (compatible with Desktop & Platform API)!',
    );
  };

  const handleSyncCloudProfile = async () => {
    if (!isAuthenticated || !token) {
      setStatusMessage('Sign in first to sync your profile across devices with ETag.');
      return;
    }

    setStatusMessage('Syncing profile with ETag concurrency check...');
    try {
      const canonical = toCanonicalProfile(profile);
      const res = await fetch('/api/v1/profiles/me', {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
          ...(activeEtag ? { 'If-Match': activeEtag } : {}),
        },
        body: JSON.stringify(canonical),
      });

      if (res.status === 412) {
        setStatusMessage(
          'Conflict (412 Precondition Failed): Profile was updated on another device. Reloading latest version...',
        );
        const latest = await fetch('/api/v1/profiles/me', {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (latest.ok) {
          const newEtag = latest.headers.get('ETag');
          if (newEtag) setProfileEtag(newEtag);
          setProfile(toCanonicalProfile(await latest.json()));
        }
        return;
      }

      if (res.status === 404 || res.status >= 500) {
        const mockNextEtag = `"mock-etag-v${Date.now().toString().slice(-4)}"`;
        setProfileEtag(mockNextEtag);
        setStatusMessage(
          `Cloud profile sync API unavailable: simulated ETag optimistic sync (${mockNextEtag}).`,
        );
        return;
      }

      if (!res.ok) throw new Error(`HTTP ${res.status}`);

      const updatedEtag = res.headers.get('ETag') ?? `"etag-${Date.now()}"`;
      setProfileEtag(updatedEtag);
      setStatusMessage(`Profile saved to cloud! New ETag: ${updatedEtag}`);
    } catch {
      const mockNextEtag = `"mock-etag-v${Date.now().toString().slice(-4)}"`;
      setProfileEtag(mockNextEtag);
      setStatusMessage(
        `Cloud profile sync API unavailable: simulated ETag optimistic sync (${mockNextEtag}).`,
      );
    }
  };

  const renderInteractiveText = () => {
    const { segments } = segmentText(sampleText);

    return segments.map((segment, idx) => {
      if (!segment.isWord) {
        return <span key={`ws-${idx}-${segment.start}`}>{segment.text}</span>;
      }

      const isHighlighted =
        profile.aids.bimodalHighlighting && activeWordIndex === segment.wordIndex;

      return (
        <span
          key={`w-${segment.wordIndex}-${segment.start}`}
          role="button"
          tabIndex={0}
          onClick={() => handleInspectWord(segment.text)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              handleInspectWord(segment.text);
            }
          }}
          title="Click to view syllable breakdown"
          style={{
            backgroundColor: isHighlighted ? themePalette.sentenceHighlight : 'transparent',
            outline: isHighlighted ? `2px solid ${themePalette.wordHighlightBorder}` : 'none',
            padding: isHighlighted ? '1px 3px' : 0,
            borderRadius: '4px',
            cursor: 'pointer',
            transition: 'background-color 0.1s ease',
          }}
        >
          {renderFormattedWord(segment.text, syllableSplit, profile.aids.bionicReading)}
        </span>
      );
    });
  };

  return (
    <div
      style={{
        padding: '24px',
        maxWidth: '1240px',
        margin: '0 auto',
        fontFamily: getFontFamilyCSS(profile.fontFamily),
        textAlign: 'left',
        color: themePalette.text,
      }}
    >
      <h1 style={{ marginTop: 0, marginBottom: '14px', color: themePalette.text }}>
        Dyslexia Reading Playground
      </h1>

      {/* Primary Action Toolbar */}
      <div
        style={{
          display: 'flex',
          gap: '10px',
          marginBottom: '12px',
          flexWrap: 'wrap',
          alignItems: 'center',
        }}
      >
        <select
          aria-label="Choose Preset"
          value={selectedPresetName}
          onChange={(e) => setSelectedPresetName(e.target.value)}
          style={{
            padding: '9px 10px',
            borderRadius: '6px',
            border: `1px solid ${themePalette.border}`,
            backgroundColor: themePalette.surfaceElevated,
            color: themePalette.text,
            fontSize: '14px',
          }}
        >
          {presets.map((preset) => (
            <option key={preset.displayName} value={preset.displayName}>
              {preset.displayName}
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={() => void handleLoadPreset()}
          style={{
            padding: '10px 14px',
            fontWeight: 700,
            cursor: 'pointer',
            backgroundColor: '#155EEF',
            color: '#FFFFFF',
            border: 'none',
            borderRadius: '6px',
          }}
        >
          Load Preset
        </button>

        <button
          type="button"
          onClick={() => void handleShareToDesktop()}
          style={{
            padding: '10px 14px',
            fontWeight: 700,
            cursor: 'pointer',
            backgroundColor: '#0E9F6E',
            color: '#FFFFFF',
            border: 'none',
            borderRadius: '6px',
          }}
        >
          Share to Desktop (Get Code)
        </button>

        <input
          type="text"
          value={shareCodeInput}
          onChange={(e) => setShareCodeInput(e.target.value.toUpperCase())}
          placeholder="Share code (e.g. K7P9M2WX)"
          aria-label="Share Code"
          maxLength={12}
          style={{
            padding: '9px 10px',
            borderRadius: '6px',
            border: `1px solid ${themePalette.border}`,
            backgroundColor: themePalette.surfaceElevated,
            color: themePalette.text,
            width: '225px',
            textTransform: 'uppercase',
            fontSize: '14px',
          }}
        />

        <button
          type="button"
          onClick={() => void handleImportShareCode()}
          style={{
            padding: '10px 14px',
            fontWeight: 700,
            cursor: 'pointer',
            backgroundColor: '#374151',
            color: '#FFFFFF',
            border: 'none',
            borderRadius: '6px',
          }}
        >
          Load Code
        </button>

        <button
          type="button"
          onClick={handleExportProfile}
          style={{
            padding: '10px 14px',
            fontWeight: 700,
            cursor: 'pointer',
            backgroundColor: '#15803D',
            color: '#FFFFFF',
            border: 'none',
            borderRadius: '6px',
          }}
        >
          Export Profile JSON
        </button>

        {isAuthenticated && (
          <button
            type="button"
            onClick={() => void handleSyncCloudProfile()}
            style={{
              padding: '10px 14px',
              fontWeight: 700,
              cursor: 'pointer',
              backgroundColor: '#0284C7',
              color: '#FFFFFF',
              border: 'none',
              borderRadius: '6px',
            }}
          >
            Sync Profile (ETag)
          </button>
        )}

        <button
          type="button"
          onClick={() => void handleCloudTtsPreview()}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '10px 14px',
            fontWeight: 700,
            cursor: 'pointer',
            backgroundColor: isPlaying ? '#DC2626' : '#7E22CE',
            color: '#FFFFFF',
            border: 'none',
            borderRadius: '6px',
          }}
        >
          <Icon name={isPlaying ? 'stop' : 'read'} size={18} />
          {isPlaying ? 'Stop TTS' : 'Cloud TTS Preview'}
        </button>
      </div>

      {generatedShareCode && (
        <div
          style={{
            padding: '10px 14px',
            backgroundColor: '#ECFDF5',
            color: '#065F46',
            border: '1px solid #A7F3D0',
            borderRadius: '6px',
            marginBottom: '12px',
            fontSize: '14px',
          }}
        >
          <b>Desktop Sync Code:</b>{' '}
          <code
            style={{
              fontSize: '16px',
              fontWeight: 700,
              backgroundColor: '#D1FAE5',
              color: '#064E3B',
            }}
          >
            {generatedShareCode}
          </code>{' '}
          — paste this code into <b>Dyslexia Reader Desktop → Platform → Import Share Code</b>.
        </div>
      )}

      {statusMessage && (
        <div
          role="status"
          aria-live="polite"
          style={{
            padding: '10px 14px',
            backgroundColor: '#EFF6FF',
            color: '#1E3A8A',
            border: '1px solid #BFDBFE',
            borderRadius: '6px',
            marginBottom: '16px',
            fontSize: '14px',
          }}
        >
          {statusMessage}
        </div>
      )}

      <div style={{ display: 'flex', gap: '24px', flexWrap: 'wrap', alignItems: 'flex-start' }}>
        <ProfileEditor
          profile={profile}
          syllableSplit={syllableSplit}
          onSyllableSplitChange={handleToggleSyllableSplit}
          onChange={setProfile}
        />

        <div
          style={{
            flex: 1,
            minWidth: '320px',
            display: 'flex',
            flexDirection: 'column',
            gap: '16px',
          }}
        >
          {importedDoc && docCurrentRange && (
            <div
              aria-label="Imported document controls"
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: '12px',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '12px 14px',
                borderRadius: '10px',
                border: `1px solid ${themePalette.border}`,
                backgroundColor: themePalette.surface,
                color: themePalette.text,
              }}
            >
              <div
                role="radiogroup"
                aria-label="Reading mode"
                style={{
                  display: 'inline-flex',
                  borderRadius: '8px',
                  border: `1px solid ${themePalette.border}`,
                  overflow: 'hidden',
                }}
              >
                <button
                  type="button"
                  role="radio"
                  aria-checked={docViewMode === 'assisted'}
                  onClick={() => handleDocViewMode('assisted')}
                  style={{
                    padding: '8px 14px',
                    border: 'none',
                    backgroundColor: docViewMode === 'assisted' ? themePalette.focus : 'transparent',
                    color: docViewMode === 'assisted' ? themePalette.onFocus : themePalette.text,
                    fontWeight: 700,
                    fontSize: '15px',
                    cursor: 'pointer',
                  }}
                >
                  Assisted
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={docViewMode === 'literal'}
                  onClick={() => handleDocViewMode('literal')}
                  style={{
                    padding: '8px 14px',
                    border: 'none',
                    backgroundColor: docViewMode === 'literal' ? themePalette.focus : 'transparent',
                    color: docViewMode === 'literal' ? themePalette.onFocus : themePalette.text,
                    fontWeight: 700,
                    fontSize: '15px',
                    cursor: 'pointer',
                  }}
                >
                  Literal
                </button>
              </div>

              {importedDoc.pages.length > 1 ? (
                <nav
                  aria-label="Document pages"
                  style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}
                >
                  <button
                    type="button"
                    disabled={docPageIdx === 0}
                    onClick={() => handleDocPageChange(docPageIdx - 1)}
                    style={{
                      padding: '7px 12px',
                      borderRadius: '8px',
                      border: `1px solid ${themePalette.border}`,
                      backgroundColor: themePalette.surfaceElevated,
                      color: docPageIdx === 0 ? themePalette.mutedText : themePalette.text,
                      fontWeight: 600,
                      fontSize: '15px',
                      cursor: docPageIdx === 0 ? 'not-allowed' : 'pointer',
                      opacity: docPageIdx === 0 ? 0.6 : 1,
                    }}
                  >
                    &lt; Previous
                  </button>
                  <span style={{ fontSize: '15px', fontWeight: 600 }}>
                    Page {docPageIdx + 1} of {importedDoc.pages.length}
                  </span>
                  <button
                    type="button"
                    disabled={docPageIdx >= importedDoc.pages.length - 1}
                    onClick={() => handleDocPageChange(docPageIdx + 1)}
                    style={{
                      padding: '7px 12px',
                      borderRadius: '8px',
                      border: `1px solid ${themePalette.border}`,
                      backgroundColor: themePalette.surfaceElevated,
                      color:
                        docPageIdx >= importedDoc.pages.length - 1
                          ? themePalette.mutedText
                          : themePalette.text,
                      fontWeight: 600,
                      fontSize: '15px',
                      cursor:
                        docPageIdx >= importedDoc.pages.length - 1 ? 'not-allowed' : 'pointer',
                      opacity: docPageIdx >= importedDoc.pages.length - 1 ? 0.6 : 1,
                    }}
                  >
                    Next &gt;
                  </button>
                </nav>
              ) : (
                <span style={{ fontSize: '15px', fontWeight: 600 }}>Page 1 of 1</span>
              )}

              <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap', width: '100%' }}>
                {docViewMode === 'assisted' && docReviewableSpans.length > 0 && (
                  <>
                    <span style={{ fontSize: '15px', color: themePalette.mutedText }}>
                      {docReviewableSpans.length} suggestion
                      {docReviewableSpans.length === 1 ? '' : 's'} on this page
                    </span>
                    <button
                      type="button"
                      onClick={() => setAllDocDecisions('accepted')}
                      style={{
                        padding: '6px 10px',
                        borderRadius: '8px',
                        border: `1px solid ${themePalette.focus}`,
                        backgroundColor: themePalette.surfaceElevated,
                        color: themePalette.text,
                        fontSize: '14px',
                        fontWeight: 600,
                        cursor: 'pointer',
                      }}
                    >
                      Use all suggested
                    </button>
                    <button
                      type="button"
                      onClick={() => setAllDocDecisions('reverted')}
                      style={{
                        padding: '6px 10px',
                        borderRadius: '8px',
                        border: `1px solid ${themePalette.border}`,
                        backgroundColor: themePalette.surfaceElevated,
                        color: themePalette.text,
                        fontSize: '14px',
                        fontWeight: 600,
                        cursor: 'pointer',
                      }}
                    >
                      Keep all literal
                    </button>
                  </>
                )}
                <button
                  type="button"
                  onClick={closeImportedDoc}
                  style={{
                    marginLeft: 'auto',
                    padding: '6px 10px',
                    borderRadius: '8px',
                    border: `1px solid ${themePalette.border}`,
                    backgroundColor: themePalette.surfaceElevated,
                    color: themePalette.text,
                    fontSize: '14px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Close document
                </button>
              </div>
            </div>
          )}

          <div>
            <label htmlFor="sample-text-input" style={{ color: themePalette.text, fontSize: '14px' }}>
              <b>Sample Text (Edit or paste custom text):</b>
            </label>
            <textarea
              id="sample-text-input"
              value={sampleText}
              onChange={(e) => {
                if (isPlaying) clearPlayback();
                setSampleText(e.target.value);
              }}
              rows={4}
              style={{
                width: '100%',
                padding: '10px 12px',
                marginTop: '8px',
                fontSize: '14px',
                borderRadius: '6px',
                border: `1px solid ${themePalette.border}`,
                backgroundColor: themePalette.surfaceElevated,
                color: themePalette.text,
                boxSizing: 'border-box',
              }}
            />
          </div>

          <div
            ref={previewRef}
            onMouseMove={handleMouseMove}
            style={{
              position: 'relative',
              padding: '30px',
              borderRadius: '8px',
              border: `2px solid ${themePalette.border}`,
              overflowX: 'auto',
              overflowY: 'hidden',
              minHeight: '250px',
              backgroundColor: themePalette.background,
              color: themePalette.text,
              fontFamily: getFontFamilyCSS(profile.fontFamily),
              fontSize: `${profile.fontSizePt}pt`,
              letterSpacing: `${profile.letterSpacingEm}em`,
              wordSpacing: `${profile.wordSpacingEm}em`,
              lineHeight: profile.lineHeight,
            }}
          >
            {profile.aids.readingRuler && (
              <div
                style={{
                  position: 'absolute',
                  left: 0,
                  right: 0,
                  top: `${rulerY - 20}px`,
                  height: '40px',
                  backgroundColor: `${themePalette.rulerHighlight}88`,
                  borderTop: `2px solid ${themePalette.focus}`,
                  borderBottom: `2px solid ${themePalette.focus}`,
                  pointerEvents: 'none',
                  transition: 'top 0.05s ease-out',
                }}
              />
            )}

            <div
              style={{
                width: `${profile.lineWidthCh}ch`,
                maxWidth: '100%',
                position: 'relative',
                borderRight: `2px dashed ${themePalette.focus}88`,
                paddingRight: '12px',
                boxSizing: 'border-box',
                transition: 'width 0.15s ease-out',
                whiteSpace: 'pre-wrap',
              }}
              title={`Line Width: ${profile.lineWidthCh}ch`}
            >
              <div
                style={{
                  fontSize: '11px',
                  opacity: 0.7,
                  marginBottom: '8px',
                  userSelect: 'none',
                }}
              >
                Column Width: {profile.lineWidthCh}ch (dashed line marks margin)
              </div>
              {renderInteractiveText()}
            </div>
          </div>

          {selectedWord && (
            <div
              role="region"
              aria-label="Word syllable breakdown"
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: '10px',
                padding: '12px 16px',
                borderRadius: '8px',
                border: `1px solid ${themePalette.border}`,
                backgroundColor: themePalette.surface,
                color: themePalette.text,
              }}
            >
              <div>
                <span style={{ fontSize: '12px', fontWeight: 700, color: themePalette.mutedText, textTransform: 'uppercase' }}>
                  Syllable Breakdown:{' '}
                </span>
                <strong style={{ fontSize: '18px', letterSpacing: '0.04em', color: '#1E3A8A' }}>
                  {splitWordSyllables(selectedWord).join(' · ')}
                </strong>
                <span style={{ marginLeft: '10px', fontSize: '13px', color: themePalette.mutedText }}>
                  ({splitWordSyllables(selectedWord).length} syllable
                  {splitWordSyllables(selectedWord).length === 1 ? '' : 's'}, {Array.from(selectedWord).length} chars)
                </span>
              </div>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  onClick={() => handleSpeakSelectedWord(selectedWord)}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '6px 12px',
                    borderRadius: '6px',
                    border: 'none',
                    backgroundColor: '#7E22CE',
                    color: '#FFFFFF',
                    fontWeight: 600,
                    fontSize: '13px',
                    cursor: 'pointer',
                  }}
                >
                  <Icon name="voice" size={16} />
                  Speak Word
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedWord(null)}
                  style={{
                    padding: '6px 10px',
                    borderRadius: '6px',
                    border: `1px solid ${themePalette.border}`,
                    backgroundColor: themePalette.surfaceElevated,
                    color: themePalette.text,
                    fontWeight: 600,
                    fontSize: '13px',
                    cursor: 'pointer',
                  }}
                >
                  Dismiss
                </button>
              </div>
            </div>
          )}

          {/* Opt-In Local Usability Study Mode (Zero PII, Zero Network Calls) */}
          <div
            style={{
              padding: '14px 16px',
              borderRadius: '8px',
              border: `1px solid ${themePalette.border}`,
              backgroundColor: themePalette.surfaceElevated,
              color: themePalette.text,
              fontSize: '13px',
            }}
          >
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: '10px',
              }}
            >
              <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontWeight: 700 }}>
                <input
                  type="checkbox"
                  checked={studyMetrics.optIn}
                  onChange={(e) => {
                    const enabled = e.target.checked;
                    const next = enabled
                      ? createInitialStudyMetrics(profile, syllableSplit, true)
                      : createInitialStudyMetrics(profile, syllableSplit, false);
                    setStudyMetrics(next);
                    persistStudyMetrics(next);
                    setStatusMessage(
                      enabled
                        ? 'Opt-in anonymous usability study mode enabled (stored locally only; zero PII or text saved).'
                        : 'Usability study mode disabled and local counters cleared.',
                    );
                  }}
                />
                <span>Usability Study Mode (Opt-In, Local Only — Zero PII)</span>
              </label>

              {studyMetrics.optIn && (
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    onClick={() => {
                      const snapshot: UsabilityStudyMetrics = {
                        ...studyMetrics,
                        activeProfileSnapshot: { ...profile, syllableSplit },
                      };
                      exportStudyJson(snapshot);
                      setStatusMessage('Exported anonymous usability study metrics JSON.');
                    }}
                    style={{
                      padding: '5px 10px',
                      borderRadius: '6px',
                      border: `1px solid ${themePalette.focus}`,
                      backgroundColor: '#EFF6FF',
                      color: '#1E3A8A',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    Export Study JSON
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const snapshot: UsabilityStudyMetrics = {
                        ...studyMetrics,
                        activeProfileSnapshot: { ...profile, syllableSplit },
                      };
                      exportStudyCsv(snapshot);
                      setStatusMessage('Exported anonymous usability study metrics CSV.');
                    }}
                    style={{
                      padding: '5px 10px',
                      borderRadius: '6px',
                      border: '1px solid #0E9F6E',
                      backgroundColor: '#ECFDF5',
                      color: '#065F46',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    Export Study CSV
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      clearStudyMetricsStorage();
                      const fresh = createInitialStudyMetrics(profile, syllableSplit, true);
                      setStudyMetrics(fresh);
                      persistStudyMetrics(fresh);
                    }}
                    style={{
                      padding: '5px 10px',
                      borderRadius: '6px',
                      border: `1px solid ${themePalette.border}`,
                      backgroundColor: themePalette.surface,
                      color: themePalette.text,
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    Reset
                  </button>
                </div>
              )}
            </div>

            {studyMetrics.optIn && (
              <div
                style={{
                  display: 'flex',
                  gap: '16px',
                  flexWrap: 'wrap',
                  marginTop: '10px',
                  color: themePalette.text,
                }}
              >
                <span>TTS Plays: <strong>{studyMetrics.ttsPlayCount}</strong></span>
                <span>Replays: <strong>{studyMetrics.ttsReplayCount}</strong></span>
                <span>Word Inspections: <strong>{studyMetrics.wordInspectionsCount}</strong></span>
                <span>Syllable Toggles: <strong>{studyMetrics.syllableSplitToggles}</strong></span>
                <span>Est. WPM: <strong>{studyMetrics.estimatedEffectiveWpm}</strong></span>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default PlaygroundPage;
