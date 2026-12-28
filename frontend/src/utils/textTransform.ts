// Transforms text for Bionic Reading by highlighting the first half of each word
export function applyBionicReading(text: string): string {
  return text
    .split(' ')
    .map((word) => {
      if (word.length <= 1) return `<strong>${word}</strong>`;
      const mid = Math.ceil(word.length / 2);
      const boldPart = word.slice(0, mid);
      const restPart = word.slice(mid);
      return `<strong>${boldPart}</strong>${restPart}`;
    })
    .join(' ');
}

const VOWELS = new Set([
  'a', 'e', 'i', 'o', 'u', 'y', 'ă', 'â', 'î',
  'A', 'E', 'I', 'O', 'U', 'Y', 'Ă', 'Â', 'Î',
]);

const ONSET_CLUSTERS = new Set([
  'ch', 'sh', 'th', 'ph', 'ck', 'gh', 'wh',
  'tr', 'pr', 'br', 'cr', 'dr', 'fr', 'gr',
  'pl', 'bl', 'cl', 'gl', 'fl', 'st', 'sc', 'sp',
]);

function isVowel(ch: string): boolean {
  return VOWELS.has(ch);
}

/**
 * Splits a single English or Romanian word into approximate reading syllables.
 * Supports Unicode Romanian diacritics (ă, â, î, ș, ț) and preserves original casing.
 */
export function splitWordSyllables(rawWord: string): string[] {
  const letters = Array.from(rawWord);
  if (letters.length <= 3) {
    return rawWord ? [rawWord] : [];
  }

  // Locate vowel nuclei (treating common diphthongs/consecutive vowel runs as one nucleus)
  const nuclei: Array<{ start: number; end: number }> = [];
  let i = 0;
  while (i < letters.length) {
    if (isVowel(letters[i])) {
      const start = i;
      while (i < letters.length && isVowel(letters[i])) {
        i++;
      }
      // Ignore silent trailing 'e' in English words with >= 2 vowel groups unless preceded by consonant + 'l'
      const isSilentTrailingE =
        i === letters.length &&
        start === letters.length - 1 &&
        letters[start].toLowerCase() === 'e' &&
        nuclei.length >= 1 &&
        !(start >= 2 && letters[start - 1].toLowerCase() === 'l' && !isVowel(letters[start - 2]));
      if (!isSilentTrailingE) {
        nuclei.push({ start, end: i });
      }
    } else {
      i++;
    }
  }

  if (nuclei.length <= 1) {
    return [rawWord];
  }

  const parts: string[] = [];
  let sliceStart = 0;
  for (let n = 0; n < nuclei.length - 1; n++) {
    const cur = nuclei[n];
    const next = nuclei[n + 1];
    const consStart = cur.end;
    const consCount = next.start - consStart;

    let splitAt: number;
    if (consCount <= 0) {
      splitAt = next.start;
    } else if (consCount === 1) {
      // V-CV rule
      splitAt = consStart;
    } else if (consCount === 2) {
      const pair = (letters[consStart] + letters[consStart + 1]).toLowerCase();
      splitAt = ONSET_CLUSTERS.has(pair) ? consStart : consStart + 1;
    } else {
      // Keep last 2 consonants together if they form a valid onset cluster
      const tailPair = (letters[next.start - 2] + letters[next.start - 1]).toLowerCase();
      splitAt = ONSET_CLUSTERS.has(tailPair) ? next.start - 2 : consStart + 1;
    }

    if (splitAt > sliceStart && splitAt < letters.length) {
      parts.push(letters.slice(sliceStart, splitAt).join(''));
      sliceStart = splitAt;
    }
  }
  parts.push(letters.slice(sliceStart).join(''));
  return parts.filter((part) => part.length > 0);
}

/**
 * Inserts middle-dot (·) syllable separators across English and Romanian prose while
 * preserving surrounding punctuation and whitespace.
 */
export function applySyllableSplit(text: string): string {
  return text.replace(/[\p{L}]+/gu, (word) => splitWordSyllables(word).join('·'));
}
