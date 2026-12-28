import type { ReadingProfile } from '../types/profile';

export interface UsabilityStudyMetrics {
  schemaVersion: 1;
  optIn: boolean;
  sessionStartedAtIso: string;
  activeReadingSeconds: number;
  wordsPlayedTts: number;
  ttsPlayCount: number;
  ttsReplayCount: number;
  wordInspectionsCount: number;
  syllableSplitToggles: number;
  estimatedEffectiveWpm: number;
  activeProfileSnapshot: ReadingProfile & { syllableSplit: boolean };
}

const STORAGE_KEY = 'dyslexia_usability_study_v1';

export function createInitialStudyMetrics(
  profile: ReadingProfile,
  syllableSplit: boolean,
  optIn = false,
): UsabilityStudyMetrics {
  return {
    schemaVersion: 1,
    optIn,
    sessionStartedAtIso: new Date().toISOString(),
    activeReadingSeconds: 0,
    wordsPlayedTts: 0,
    ttsPlayCount: 0,
    ttsReplayCount: 0,
    wordInspectionsCount: 0,
    syllableSplitToggles: 0,
    estimatedEffectiveWpm: 0,
    activeProfileSnapshot: { ...profile, syllableSplit },
  };
}

export function loadStudyMetrics(
  profile: ReadingProfile,
  syllableSplit: boolean,
): UsabilityStudyMetrics {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return createInitialStudyMetrics(profile, syllableSplit, false);
    }
    const parsed = JSON.parse(raw) as Partial<UsabilityStudyMetrics> | null;
    if (!parsed || parsed.schemaVersion !== 1 || parsed.optIn !== true) {
      return createInitialStudyMetrics(profile, syllableSplit, false);
    }
    return {
      ...createInitialStudyMetrics(profile, syllableSplit, true),
      ...parsed,
      optIn: true,
      activeProfileSnapshot: { ...profile, syllableSplit },
    };
  } catch {
    return createInitialStudyMetrics(profile, syllableSplit, false);
  }
}

export function persistStudyMetrics(metrics: UsabilityStudyMetrics): void {
  try {
    if (!metrics.optIn) {
      localStorage.removeItem(STORAGE_KEY);
      return;
    }
    localStorage.setItem(STORAGE_KEY, JSON.stringify(metrics));
  } catch {
    // Ignore storage errors in restricted modes.
  }
}

export function clearStudyMetricsStorage(): void {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage errors.
  }
}

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export function exportStudyJson(metrics: UsabilityStudyMetrics): void {
  const payload = {
    ...metrics,
    exportedAtIso: new Date().toISOString(),
    privacyGuarantee: 'Anonymous local-only metrics; contains zero PII and zero document text.',
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
  triggerDownload(blob, 'dyslexia-usability-study-metrics.json');
}

export function exportStudyCsv(metrics: UsabilityStudyMetrics): void {
  const headers = [
    'sessionStartedAtIso',
    'activeReadingSeconds',
    'wordsPlayedTts',
    'ttsPlayCount',
    'ttsReplayCount',
    'wordInspectionsCount',
    'syllableSplitToggles',
    'estimatedEffectiveWpm',
    'fontFamily',
    'fontSizePt',
    'letterSpacingEm',
    'wordSpacingEm',
    'lineHeight',
    'lineWidthCh',
    'theme',
    'bionicReading',
    'readingRuler',
    'bimodalHighlighting',
    'syllableSplit',
  ];
  const p = metrics.activeProfileSnapshot;
  const row = [
    metrics.sessionStartedAtIso,
    metrics.activeReadingSeconds,
    metrics.wordsPlayedTts,
    metrics.ttsPlayCount,
    metrics.ttsReplayCount,
    metrics.wordInspectionsCount,
    metrics.syllableSplitToggles,
    metrics.estimatedEffectiveWpm,
    `"${p.fontFamily}"`,
    p.fontSizePt,
    p.letterSpacingEm,
    p.wordSpacingEm,
    p.lineHeight,
    p.lineWidthCh,
    p.theme,
    p.aids.bionicReading,
    p.aids.readingRuler,
    p.aids.bimodalHighlighting,
    p.syllableSplit,
  ];
  const csv = `${headers.join(',')}\n${row.join(',')}\n`;
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
  triggerDownload(blob, 'dyslexia-usability-study-metrics.csv');
}
