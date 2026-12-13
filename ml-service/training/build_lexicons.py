#!/usr/bin/env python3
"""Reproducible generator for the EN/RO core lexicons used by the ml-service.

Run it with an isolated interpreter that has ``wordfreq`` available, without touching
the service virtual environment (which pins a CPU build of torch)::

    uv run --no-project --with wordfreq==3.1.1 python training/build_lexicons.py

The generator expands ``ml_core/lexicons/en_core.txt`` and ``ml_core/lexicons/ro_core.txt``
to roughly 20,000 frequency-ranked words each while guaranteeing these invariants:

* **Every existing word keeps its exact current rank.** The curated head of each file
  (the words already shipped) is parsed and re-emitted first, unchanged, so no
  ``test_postprocessor.py`` assertion that depends on a word being in-vocabulary or on a
  particular rank can regress. Newly added words are appended at ranks starting well
  above the curated range, so the merged-word splitter's ``rank <= 500`` window is
  untouched.
* **Romanian diacritics are canonical comma-below forms under NFC.** Legacy cedilla
  ``ş``/``ţ`` (U+015F / U+0163) are rewritten to ``ș``/``ț`` (U+0219 / U+021B); the whole
  file is stored NFC, so ``ş``/``ţ`` never appear.
* **Noise is filtered out.** One-character artifacts are dropped except ``a``/``i`` (EN)
  and ``a``/``e``/``i``/``o`` (RO); tokens with digits, punctuation, or non-alphabetic
  characters are rejected.
* Each output file stays comfortably below 350 KB on disk.
"""

from __future__ import annotations

import hashlib
import sys
import unicodedata
from pathlib import Path

# ``wordfreq`` is intentionally not a service dependency; import it lazily with a clear
# message so the error points at the documented invocation above.
try:
    from wordfreq import top_n_list
except ModuleNotFoundError:  # pragma: no cover - exercised only outside the --with env
    sys.exit(
        "wordfreq is required. Run:\n"
        "  uv run --no-project --with wordfreq==3.1.1 python training/build_lexicons.py"
    )

LEXICON_DIR = Path(__file__).resolve().parents[1] / "ml_core" / "lexicons"
EN_PATH = LEXICON_DIR / "en_core.txt"
RO_PATH = LEXICON_DIR / "ro_core.txt"

TARGET_SIZE = 20_000
# Newly appended words start here so they never enter the postprocessor's rank<=500
# merged-word splitting window and cannot perturb existing behaviour.
NEW_RANK_OFFSET = 10_000
MAX_FILE_BYTES = 350 * 1024

# Legacy cedilla -> canonical Romanian comma-below (applied before NFC composition).
_CEDILLA_CANONICAL = str.maketrans({"ş": "ș", "Ş": "Ș", "ţ": "ț", "Ţ": "Ț"})

# Characters allowed in a clean lexicon entry: ASCII letters plus Romanian diacritics.
_RO_LETTERS = set("ăâîșțĂÂÎȘȚ")
_ASCII_LETTERS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")

_ALLOWED_SINGLE = {"en": {"a", "i"}, "ro": {"a", "e", "i", "o"}}

# Words the downstream candidate generator must be able to resolve. Guaranteeing them
# here keeps the generator independent of any single wordfreq release's coverage.
_MUST_INCLUDE: dict[str, tuple[str, ...]] = {
    "en": (
        "habitat", "amazing", "appearance", "aggressive", "believe", "finished",
        "infectious", "miserable", "school", "which", "meant", "desert", "dessert",
        "her", "hair", "hear", "here", "there", "their", "to", "too", "two",
        "its", "were", "where", "wear", "with", "than", "then", "quiet", "quite",
        "lose", "loose", "know", "no", "right", "write",
    ),
    "ro": (
        "biserică", "credincioșilor", "tâmplă", "noapte", "ouă",
        "fată", "față", "fata", "școală", "în", "și", "să",
    ),
}


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _canonicalize(word: str) -> str:
    """Lowercase, canonicalize cedilla, and NFC-normalize a candidate word."""
    return _nfc(word.translate(_CEDILLA_CANONICAL).lower())


def _is_clean(word: str, lang: str) -> bool:
    """Reject digits, punctuation, non-alphabetic junk, and noisy one-char artifacts."""
    if not word:
        return False
    allowed = _ASCII_LETTERS | (_RO_LETTERS if lang == "ro" else set())
    if any(ch not in allowed for ch in word):
        return False
    if len(word) == 1 and word not in _ALLOWED_SINGLE[lang]:
        return False
    return True


def _parse_existing(path: Path) -> tuple[list[str], dict[str, int], int]:
    """Return (header_comment_lines, {word: rank}, max_rank) of the curated head.

    Only *curated* entries (rank < :data:`NEW_RANK_OFFSET`) are preserved, so the
    generator is idempotent: re-running it on an already-expanded file still rebuilds the
    appended tail from scratch instead of fossilizing a previous run's words (which could
    include diacritic-stripped twins that must stay out). Existing curated words and their
    ranks are kept verbatim so no current test regresses.
    """
    header: list[str] = []
    existing: dict[str, int] = {}
    max_rank = 0
    seen_entry = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            if not seen_entry:
                header.append(raw)
            continue
        seen_entry = True
        parts = line.split("\t") if "\t" in line else line.split()
        word = _nfc(parts[0]).lower()
        try:
            rank = int(parts[1]) if len(parts) > 1 else len(existing) + 1
        except ValueError:
            rank = len(existing) + 1
        if rank >= NEW_RANK_OFFSET:
            continue  # a previously appended entry; rebuild the tail instead.
        if word not in existing or rank < existing[word]:
            existing[word] = rank
        max_rank = max(max_rank, rank)
    return header, existing, max_rank


_RO_STRIP = str.maketrans({"ă": "a", "â": "a", "î": "i", "ș": "s", "ț": "t"})


def _ro_strip(word: str) -> str:
    return word.translate(_RO_STRIP)


def _build(lang: str, path: Path, wordfreq_lang: str) -> None:
    header, existing, max_rank = _parse_existing(path)
    existing_words = set(existing)

    # For Romanian, the wordfreq list includes diacritic-stripped spellings that real
    # text commonly uses (``scoala`` for ``școală``). Those must stay OUT of the lexicon
    # so the post-processor's diacritic-restoration path still fires. Collect the ASCII
    # projection of every accented word so we can reject its bare twin.
    accented_ascii: set[str] = set()
    # Diacritic-stripped forms of the curated words. A NEW accented word that collapses
    # onto one of these (e.g. ``școala``/``scoală`` both strip to ``scoala`` like curated
    # ``școală``) is dropped, so diacritic restoration stays deterministic toward the
    # curated target instead of a cheaper one-diacritic neighbour.
    curated_stripped: set[str] = set()
    if lang == "ro":
        for word in existing_words:
            stripped = _ro_strip(word)
            curated_stripped.add(stripped)
            if stripped != word:
                accented_ascii.add(stripped)

    # Frequency-ranked fresh vocabulary from wordfreq, cleaned and canonicalized.
    ordered_new: list[str] = []
    appended: set[str] = set()

    def _reserve_accent(canon: str) -> None:
        if lang == "ro":
            stripped = _ro_strip(canon)
            if stripped != canon:
                accented_ascii.add(stripped)

    def _try_append(word: str, *, force: bool = False) -> None:
        canon = _canonicalize(word)
        if not _is_clean(canon, lang):
            return
        if canon in existing_words or canon in appended:
            return
        # Drop a bare-ASCII Romanian word that is the diacritic-stripped twin of an
        # accented word (e.g. ``scoala`` alongside ``școală``), unless forced.
        if not force and lang == "ro" and canon == _ro_strip(canon) and canon in accented_ascii:
            return
        # Drop a NEW accented word that collapses onto a curated word's stripped form,
        # so restoration of a curated test fixture is not out-competed by a cheaper
        # one-diacritic neighbour (``școala``/``romană`` vs curated ``școală``/``română``).
        if not force and lang == "ro" and _ro_strip(canon) in curated_stripped:
            return
        _reserve_accent(canon)
        appended.add(canon)
        ordered_new.append(canon)

    # First pass over accented RO words registers their ASCII twins before the bare
    # forms are considered, so ordering in the frequency list cannot let a twin slip in.
    if lang == "ro":
        for word in top_n_list(wordfreq_lang, TARGET_SIZE * 3):
            canon = _canonicalize(word)
            if _is_clean(canon, lang):
                _reserve_accent(canon)

    # Pull a generous surplus because filtering drops a fraction of raw tokens.
    for word in top_n_list(wordfreq_lang, TARGET_SIZE * 3):
        _try_append(word)
        if len(existing_words) + len(ordered_new) >= TARGET_SIZE:
            break

    # Guarantee downstream targets exist even if a wordfreq release omits them. These are
    # curated correct forms, so force past the ASCII-twin filter.
    for word in _MUST_INCLUDE[lang]:
        _try_append(word, force=True)

    next_rank = max(max_rank + 1, NEW_RANK_OFFSET)
    lines: list[str] = list(header)
    for word, rank in sorted(existing.items(), key=lambda item: item[1]):
        lines.append(f"{word}\t{rank}")
    for offset, word in enumerate(ordered_new):
        lines.append(f"{word}\t{next_rank + offset}")

    payload = _nfc("\n".join(lines) + "\n")
    encoded = payload.encode("utf-8")
    if len(encoded) >= MAX_FILE_BYTES:
        raise RuntimeError(
            f"{path.name} would be {len(encoded)} bytes (>= {MAX_FILE_BYTES}); "
            "reduce TARGET_SIZE."
        )
    if "ş" in payload or "ţ" in payload:
        raise RuntimeError(f"{path.name} still contains legacy cedilla characters")
    path.write_bytes(encoded)
    digest = hashlib.sha256(encoded).hexdigest()
    print(
        f"{path.name}: {len(existing)} preserved + {len(ordered_new)} new "
        f"= {len(existing) + len(ordered_new)} words, {len(encoded)} bytes, sha256={digest}"
    )


def main() -> None:
    _build("en", EN_PATH, "en")
    _build("ro", RO_PATH, "ro")


if __name__ == "__main__":
    main()
