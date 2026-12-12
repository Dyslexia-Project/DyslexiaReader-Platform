"""Label-preserving image augmentations and paired synthetic text corruptions."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

import cv2
import numpy as np

from app.schemas import CorrectionKind, DocumentLanguage

_MIRROR = {"b": "d", "d": "b", "p": "q", "q": "p"}
_DIACRITICS = str.maketrans("ăâîșțĂÂÎȘȚ", "aaistAAIST")
_PHONETIC_EN = {
    "phone": "fone",
    "photo": "foto",
    "night": "nite",
    "write": "rite",
    "right": "rite",
    "school": "skool",
}
_PHONETIC_RO = {"eu": "ieu", "este": "ieste"}
_WORD = re.compile(r"[^\W\d_]+")


def _generator(rng: np.random.Generator | None) -> np.random.Generator:
    return rng if rng is not None else np.random.default_rng()


def elastic_stroke_warp(
    image: np.ndarray, rng: np.random.Generator | None = None, *, strength: float = 1.4
) -> np.ndarray:
    """Apply a smooth, local displacement with limited stroke distortion."""
    rng = _generator(rng)
    height, width = image.shape[:2]
    ys, xs = np.indices((height, width), dtype=np.float32)
    grid = (max(2, height // 12 + 1), max(2, width // 12 + 1))
    shifts = [
        cv2.resize(
            rng.uniform(-strength, strength, grid).astype(np.float32),
            (width, height),
            interpolation=cv2.INTER_CUBIC,
        )
        for _ in range(2)
    ]
    return cv2.remap(
        image, xs + shifts[0], ys + shifts[1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )


def baseline_wave_jitter(
    image: np.ndarray, rng: np.random.Generator | None = None, *, amplitude: float = 2.5
) -> np.ndarray:
    """Vary the baseline along a line while keeping horizontal glyph order."""
    rng = _generator(rng)
    height, width = image.shape[:2]
    ys, xs = np.indices((height, width), dtype=np.float32)
    wavelength = max(24, width * rng.uniform(0.35, 0.9))
    offset = amplitude * np.sin(xs * (2 * np.pi / wavelength) + rng.uniform(0, 2 * np.pi))
    return cv2.remap(
        image,
        xs,
        (ys + offset).astype(np.float32),
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )


def variable_word_spacing(
    image: np.ndarray, rng: np.random.Generator | None = None, *, variation: float = 0.35
) -> np.ndarray:
    """Vary wide blank column gaps without cutting through glyph strokes."""
    rng = _generator(rng)
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if image.ndim == 3 else image
    paper = np.median(gray)
    dark_paper = paper < 110
    ink = gray > paper + 35 if dark_paper else gray < paper - 35
    occupied = np.any(ink, axis=0)
    bounds = np.flatnonzero(np.diff(occupied.astype(np.int8), prepend=1, append=1))
    height, width = gray.shape
    parts = []
    start = 0
    for left, right in bounds.reshape(-1, 2):
        gap = int(right - left)
        if left == 0 or right == width or gap < max(4, height // 12):
            continue
        parts.append(image[:, start:left])
        target_width = max(1, round(gap * rng.uniform(1 - variation, 1 + variation)))
        parts.append(cv2.resize(image[:, left:right], (target_width, height)))
        start = right
    if not parts:
        return image.copy()
    parts.append(image[:, start:])
    stretched = np.concatenate(parts, axis=1)
    return cv2.resize(stretched, (width, height), interpolation=cv2.INTER_LINEAR)


def notebook_shadow_and_lines(
    image: np.ndarray, rng: np.random.Generator | None = None
) -> np.ndarray:
    """Add pale ruling and a smooth, offset lighting gradient."""
    rng = _generator(rng)
    height, width = image.shape[:2]
    ys, xs = np.indices((height, width), dtype=np.float32)
    center_x = width * rng.uniform(-0.2, 1.2)
    center_y = height * rng.uniform(-0.4, 1.4)
    distance = ((xs - center_x) / width) ** 2 + ((ys - center_y) / height) ** 2
    shade = 1 - rng.uniform(0.06, 0.25) * np.exp(-2.5 * distance)
    spacing = int(rng.integers(16, 29))
    ruling = np.ones_like(shade)
    ruling[int(rng.integers(spacing)) :: spacing] = rng.uniform(0.85, 0.95)
    multiplier = shade * ruling
    if image.ndim == 3:
        multiplier = multiplier[..., None]
    return np.clip(image.astype(np.float32) * multiplier, 0, 255).astype(np.uint8)


def random_dark_inversion(
    image: np.ndarray, rng: np.random.Generator | None = None, *, probability: float = 0.15
) -> np.ndarray:
    """Simulate light-ink notes on a dark background."""
    return cv2.bitwise_not(image) if _generator(rng).random() < probability else image.copy()


_Transform = Callable[[np.ndarray, np.random.Generator], np.ndarray]


def _invert(image: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    return random_dark_inversion(image, rng, probability=1.0)


class DyslexicAugmentPipeline:
    """Compose independent image transforms, optionally tracking the ones applied."""

    def __init__(self, operations: Sequence[tuple[_Transform, float]] | None = None) -> None:
        self.operations = (
            tuple(operations)
            if operations is not None
            else (
                (variable_word_spacing, 0.5),
                (elastic_stroke_warp, 0.75),
                (baseline_wave_jitter, 0.65),
                (notebook_shadow_and_lines, 0.5),
                (_invert, 0.15),
            )
        )
        if any(not 0 <= probability <= 1 for _, probability in self.operations):
            raise ValueError("transform probabilities must be in [0, 1]")

    def apply(
        self, image: np.ndarray, rng: np.random.Generator | None = None
    ) -> tuple[np.ndarray, tuple[str, ...]]:
        rng = _generator(rng)
        result = image.copy()
        applied = []
        for transform, probability in self.operations:
            if rng.random() < probability:
                result = transform(result, rng)
                applied.append(
                    transform.__name__
                    if transform is not _invert
                    else random_dark_inversion.__name__
                )
        return result, tuple(applied)

    def __call__(self, image: np.ndarray, rng: np.random.Generator | None = None) -> np.ndarray:
        return self.apply(image, rng)[0]


def corrupt_text_pair(
    intended_text: str,
    language: DocumentLanguage = "en-US",
    rng: np.random.Generator | None = None,
    *,
    kind: CorrectionKind | None = None,
    unchanged_probability: float = 0.3,
) -> tuple[str, str, CorrectionKind]:
    """Make one simulated edit and preserve the original as the intended target."""
    rng = _generator(rng)
    if not 0 <= unchanged_probability <= 1:
        raise ValueError("unchanged_probability must be in [0, 1]")
    if kind == "NONE" or (kind is None and rng.random() < unchanged_probability):
        return intended_text, intended_text, "NONE"

    candidates: dict[CorrectionKind, list[tuple[int, int, str]]] = {
        "MIRROR_REVERSAL": [],
        "TRANSPOSITION": [],
        "PHONETIC_SPELLING": [],
        "DIACRITIC_RESTORATION": [],
    }
    phonetic = {}
    if language != "ro-RO":
        phonetic.update(_PHONETIC_EN)
    if language in {"ro-RO", "bilingual-en-ro"}:
        phonetic.update(_PHONETIC_RO)
    for match in _WORD.finditer(intended_text):
        word = match.group()
        start, end = match.span()
        for index, character in enumerate(word):
            if character in _MIRROR:
                position = start + index
                candidates["MIRROR_REVERSAL"].append((position, position + 1, _MIRROR[character]))
        for index, (first, second) in enumerate(zip(word, word[1:], strict=False)):
            if first.lower() != second.lower():
                position = start + index
                candidates["TRANSPOSITION"].append((position, position + 2, second + first))
        alternative = phonetic.get(word.lower())
        if alternative:
            if word.isupper():
                alternative = alternative.upper()
            elif word.istitle():
                alternative = alternative.capitalize()
            candidates["PHONETIC_SPELLING"].append((start, end, alternative))
        if language in {"ro-RO", "bilingual-en-ro"}:
            unmarked = word.translate(_DIACRITICS)
            if unmarked != word:
                candidates["DIACRITIC_RESTORATION"].append((start, end, unmarked))

    available = [label for label, edits in candidates.items() if edits and kind in (None, label)]
    if not available:
        return intended_text, intended_text, "NONE"
    label = available[int(rng.integers(len(available)))]
    edits = candidates[label]
    start, end, replacement = edits[int(rng.integers(len(edits)))]
    return intended_text[:start] + replacement + intended_text[end:], intended_text, label
