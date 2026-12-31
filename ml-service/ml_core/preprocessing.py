"""In-memory page cleanup and line segmentation for handwriting recognition."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageOps


@dataclass(slots=True)
class LineCrop:
    image: np.ndarray
    bbox: tuple[int, int, int, int]  # x, y, width, height in the deskewed page
    line_index: int


# Explicit pixel-bomb guard (mirrors the Java backend's 25 MP cap). A page above this
# size would make ``remove_shadows()`` dilation/CLAHE allocate roughly a gigabyte of RAM,
# so it is rejected before any RGB/NumPy conversion rather than relying on Pillow's much
# larger ~89 MP default DecompressionBomb limit.
MAX_IMAGE_PIXELS = 25_000_000


def decode_image(image_bytes: bytes) -> np.ndarray:
    """Decode a page to BGR, applying its EXIF orientation and compositing alpha.

    Rejects images whose ``width * height`` exceeds :data:`MAX_IMAGE_PIXELS` with a
    ``ValueError`` *before* converting to RGB/NumPy, so an oversized page cannot drive
    ``remove_shadows()`` into a multi-hundred-megabyte allocation.
    """
    try:
        with Image.open(BytesIO(image_bytes)) as source:
            width, height = source.size
            if width * height > MAX_IMAGE_PIXELS:
                raise ValueError(
                    f"image is {width}x{height} ({width * height} px); exceeds the "
                    f"{MAX_IMAGE_PIXELS} px limit"
                )
            oriented = ImageOps.exif_transpose(source)
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                rgba = oriented.convert("RGBA")
                oriented = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba)
            return cv2.cvtColor(np.asarray(oriented.convert("RGB")), cv2.COLOR_RGB2BGR)
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("invalid or unreadable image") from exc


def normalize_polarity(gray: np.ndarray) -> np.ndarray:
    """Return a dark-ink, light-paper grayscale image."""
    if gray.size == 0:
        return gray
    median = float(np.median(gray))
    if median < 110:
        return cv2.bitwise_not(gray)
    if median <= 140:
        low, high = np.percentile(gray, (0.5, 99.5))
        if (high - median) > (median - low) + 15.0:
            return cv2.bitwise_not(gray)
    return gray


def remove_shadows(gray: np.ndarray) -> np.ndarray:
    """Estimate the local paper luminance and divide it out."""
    size = int(np.clip(min(gray.shape) // 24, 9, 41)) | 1
    dilated = cv2.dilate(gray, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))
    background = cv2.medianBlur(dilated, size)
    corrected = cv2.divide(gray, np.maximum(background, 1), scale=255)
    clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8)).apply(corrected)
    return cv2.addWeighted(corrected, 0.75, clahe, 0.25, 0)


def _ink_mask(gray: np.ndarray) -> np.ndarray:
    block_size = int(np.clip(min(gray.shape) // 12, 15, 75)) | 1
    adaptive = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block_size, 12
    )
    threshold = max(0, float(np.median(gray)) - 20)
    adaptive[gray >= threshold] = 0
    return adaptive


def _ruled_line_mask(mask: np.ndarray, rule_kernel_w: int | None = None) -> np.ndarray:
    """Return horizontal rule pixels, excluding strong vertical handwriting strokes."""
    _, width = mask.shape
    if rule_kernel_w is None:
        rule_kernel_w = max(45, width // 8)
    if width < rule_kernel_w * 2:
        return np.zeros_like(mask)

    horizontal = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, np.ones((1, rule_kernel_w), dtype=np.uint8)
    )
    if np.count_nonzero(horizontal) == 0:
        return np.zeros_like(mask)

    rule_band = cv2.dilate(horizontal, np.ones((3, 1), dtype=np.uint8))
    vertical_strokes = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, np.ones((max(5, mask.shape[0] // 250), 1), dtype=np.uint8)
    )
    return cv2.bitwise_and(rule_band, cv2.bitwise_not(vertical_strokes))


def inpaint_ruled_lines(
    cleaned_gray: np.ndarray, *, max_rule_intensity: int = 115
) -> np.ndarray:
    """Remove dark horizontal notebook rules while preserving pencil and vertical strokes."""
    paper_level = float(np.median(cleaned_gray))
    # Only target genuinely dark horizontal rules (avoiding faint gray pencil strokes).
    dark_rule_threshold = min(max_rule_intensity, max(10, int(paper_level) - 120))
    dark_mask = np.where(cleaned_gray <= dark_rule_threshold, 255, 0).astype(np.uint8)
    rule_mask = _ruled_line_mask(dark_mask, rule_kernel_w=max(45, dark_mask.shape[1] // 8))
    if np.count_nonzero(rule_mask) == 0:
        return cleaned_gray
    return cv2.inpaint(cleaned_gray, rule_mask, inpaintRadius=3, flags=cv2.INPAINT_TELEA)


def deskew_image(gray: np.ndarray, max_angle: float = 15.0) -> tuple[np.ndarray, float]:
    """Straighten ink baselines and return the applied OpenCV rotation angle."""
    if max_angle < 0:
        raise ValueError("max_angle must be nonnegative")
    height, width = gray.shape
    scale = min(1.0, 900 / max(gray.shape))
    thumbnail = gray
    if scale < 1:
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        thumbnail = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
    ys, xs = np.nonzero(_ink_mask(thumbnail))
    if max_angle == 0 or len(xs) < 20 or np.ptp(xs) < 12:
        return gray, 0.0
    xs = xs.astype(np.float32) - thumbnail.shape[1] / 2
    ys = ys.astype(np.float32)
    row_offset = thumbnail.shape[1]

    def projection_score(angle: float) -> float:
        radians = np.deg2rad(angle)
        rows = np.rint(ys * np.cos(radians) - xs * np.sin(radians)).astype(np.int32)
        counts = np.bincount(rows + row_offset).astype(np.float64)
        return float(np.sum(counts * counts))

    coarse_angles = np.linspace(-max_angle, max_angle, max(3, 2 * int(max_angle) + 1))
    coarse_angle = max(coarse_angles, key=projection_score)
    fine_angles = np.linspace(
        max(-max_angle, coarse_angle - 1), min(max_angle, coarse_angle + 1), 9
    )
    angle = float(max(fine_angles, key=projection_score))
    if abs(angle) < 0.3 or projection_score(angle) < projection_score(0.0) * 1.02:
        return gray, 0.0
    rotation = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
    corrected = cv2.warpAffine(gray, rotation, (width, height), borderValue=255)
    return corrected, angle


def _remove_ruled_lines_from_mask(mask: np.ndarray) -> np.ndarray:
    """Suppress long horizontal notebook rules from the binary segmentation mask."""
    rule_band = _ruled_line_mask(mask)
    if np.count_nonzero(rule_band) == 0:
        return mask
    vertical_strokes = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, np.ones((max(5, mask.shape[0] // 250), 1), dtype=np.uint8)
    )
    cleaned = cv2.bitwise_and(mask, cv2.bitwise_not(rule_band))
    return cv2.bitwise_or(cleaned, vertical_strokes)


def _split_tall_band_by_valleys(
    mask: np.ndarray, top: int, bottom: int
) -> list[tuple[int, int]]:
    """Split a merged multi-line band using local minima of its smoothed horizontal projection."""
    band_h = bottom - top
    height, width = mask.shape
    if band_h < max(24, height // 24):
        return [(top, bottom)]

    profile = np.count_nonzero(mask[top:bottom], axis=1).astype(np.float32)
    smooth_k = min(31, max(5, (band_h // 60) | 1))
    kernel = np.ones(smooth_k, dtype=np.float32) / smooth_k
    smooth = np.convolve(profile, kernel, mode="same")

    peak_ref = float(np.percentile(smooth[smooth > 0], 75)) if np.any(smooth > 0) else 0.0
    if peak_ref <= 0:
        return [(top, bottom)]

    min_dist = max(12, min(65, height // 45))
    peaks: list[int] = []
    y = 1
    while y < band_h - 1:
        if smooth[y] >= 0.35 * peak_ref and smooth[y] > smooth[y - 1]:
            end = y
            while end + 1 < band_h - 1 and smooth[end + 1] == smooth[y]:
                end += 1
            if smooth[end] > smooth[end + 1]:
                mid = (y + end) // 2
                if peaks and mid - peaks[-1] < min_dist:
                    if smooth[mid] > smooth[peaks[-1]]:
                        peaks[-1] = mid
                else:
                    peaks.append(mid)
            y = end + 1
        else:
            y += 1

    if len(peaks) < 2:
        return [(top, bottom)]

    cuts = [0]
    prev_peak = peaks[0]
    for peak in peaks[1:]:
        valley = prev_peak + int(np.argmin(smooth[prev_peak : peak + 1]))
        if smooth[valley] <= 0.65 * min(smooth[prev_peak], smooth[peak]):
            cuts.append(valley)
            prev_peak = peak
        elif smooth[peak] > smooth[prev_peak]:
            prev_peak = peak
    cuts.append(band_h)

    if len(cuts) < 3:
        return [(top, bottom)]

    sub_bands: list[tuple[int, int]] = []
    min_line_h = max(8, height // 160)
    for c1, c2 in zip(cuts, cuts[1:], strict=False):
        if (
            c2 - c1 >= min_line_h
            and np.count_nonzero(mask[top + c1 : top + c2]) >= max(12, width // 5)
        ):
            sub_bands.append((top + c1, top + c2))
    return sub_bands if len(sub_bands) >= 2 else [(top, bottom)]


def segment_lines(cleaned_gray: np.ndarray) -> list[LineCrop]:
    """Return top-to-bottom lines with bounding boxes in cleaned page coordinates."""
    height, width = cleaned_gray.shape
    fallback = [LineCrop(cleaned_gray, (0, 0, width, height), 0)]
    mask = _remove_ruled_lines_from_mask(_ink_mask(cleaned_gray))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    areas = stats[:, cv2.CC_STAT_AREA]
    keep = areas >= max(3, height * width // 300_000)
    keep[0] = False
    mask = np.where(keep[labels], 255, 0).astype(np.uint8)
    closed = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, np.ones((1, max(3, width // 40)), dtype=np.uint8)
    )
    active_rows = np.count_nonzero(closed, axis=1) >= max(3, width // 180)
    # Join detached dots and accents to nearby rows of handwriting.
    row_gap = max(3, min(9, height // 90)) | 1
    joined = cv2.morphologyEx(
        active_rows.astype(np.uint8)[:, None], cv2.MORPH_CLOSE, np.ones((row_gap, 1), np.uint8)
    ).ravel()
    boundaries = np.flatnonzero(np.diff(joined.astype(np.int8), prepend=0, append=0))
    raw_bands = [
        (int(top), int(bottom))
        for top, bottom in boundaries.reshape(-1, 2)
        if bottom - top >= max(3, height // 250)
        and np.count_nonzero(mask[top:bottom]) >= max(12, width // 5)
    ]
    bands: list[tuple[int, int]] = []
    for top, bottom in raw_bands:
        if bottom - top > max(24, height // 24):
            bands.extend(_split_tall_band_by_valleys(mask, top, bottom))
        else:
            bands.append((top, bottom))
    # Keep tight single-line crops: only fall back to the full page when NO band was
    # detected at all. A single detected band (e.g. a Desktop Handwriting Snip of one
    # handwritten line) must produce its own tight bbox instead of the uncropped page,
    # which would otherwise crush glyph height to a few pixels after HTR resizing.
    if not bands:
        return fallback

    crops = []
    for index, (top, bottom) in enumerate(bands):
        # Generous vertical padding (~25% of band height) so detached Romanian breves,
        # circumflexes (ă/â/î) and commas below the baseline (ș/ț) are never clipped,
        # clamped to the midpoints toward neighbouring bands so lines never overlap.
        padding = max(3, (bottom - top) // 4)
        previous = (bands[index - 1][1] + top) // 2 if index else 0
        following = (bottom + bands[index + 1][0]) // 2 if index + 1 < len(bands) else height
        top, bottom = max(previous, top - padding), min(following, bottom + padding)
        _, columns = np.nonzero(mask[top:bottom])
        left, right = (
            max(0, int(columns.min()) - padding),
            min(width, int(columns.max()) + padding + 1),
        )
        crop = cleaned_gray[top:bottom, left:right]
        crop = cv2.copyMakeBorder(
            crop, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255
        )
        crops.append(
            LineCrop(
                crop, (left, top, right - left, bottom - top), index
            )
        )
    return crops


def preprocess_page(image_bytes: bytes) -> list[LineCrop]:
    gray = cv2.cvtColor(decode_image(image_bytes), cv2.COLOR_BGR2GRAY)
    cleaned = remove_shadows(normalize_polarity(gray))
    deskewed, _ = deskew_image(cleaned)
    # Use ultra-conservative dark-rule inpainting on real photos so gray pencil strokes stay crisp.
    return segment_lines(inpaint_ruled_lines(deskewed, max_rule_intensity=10))
