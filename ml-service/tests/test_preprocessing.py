from io import BytesIO

import cv2
import numpy as np
import pytest
from PIL import Image

from ml_core.preprocessing import (
    _ink_mask,
    decode_image,
    deskew_image,
    inpaint_ruled_lines,
    normalize_polarity,
    preprocess_page,
    remove_shadows,
    segment_lines,
)


def _encoded(image: np.ndarray) -> bytes:
    stream = BytesIO()
    Image.fromarray(image).save(stream, format="PNG")
    return stream.getvalue()


def _three_lines() -> np.ndarray:
    page = np.full((220, 560), 255, dtype=np.uint8)
    for text, y in (("The blue bird", 55), ("writes the next line", 115), ("today", 175)):
        cv2.putText(page, text, (32, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 24, 2, cv2.LINE_AA)
    page[76, 17] = 0  # isolated speckle
    return page


def test_decode_applies_exif_orientation_and_returns_bgr(tmp_path, monkeypatch):
    source = Image.new("RGB", (20, 10), (200, 80, 30))
    exif = source.getexif()
    exif[274] = 6
    stream = BytesIO()
    source.save(stream, format="PNG", exif=exif)
    monkeypatch.chdir(tmp_path)
    image = decode_image(stream.getvalue())
    assert image.shape == (20, 10, 3)
    assert image[0, 0].tolist() == [30, 80, 200]
    assert list(tmp_path.iterdir()) == []


def test_transparent_background_and_invalid_images():
    image = np.array([[[0, 0, 0, 0], [0, 0, 0, 255]]], dtype=np.uint8)
    assert decode_image(_encoded(image))[0].tolist() == [[255, 255, 255], [0, 0, 0]]
    with pytest.raises(ValueError, match="unreadable image"):
        decode_image(b"invalid")


def test_normalize_polarity_inverts_dark_paper_only():
    white_paper = _three_lines()
    np.testing.assert_array_equal(normalize_polarity(white_paper), white_paper)
    np.testing.assert_array_equal(normalize_polarity(255 - white_paper), white_paper)


def test_normalize_polarity_inverts_white_ink_on_gray_120_paper():
    page = np.full((220, 560), 120, dtype=np.uint8)
    cv2.putText(
        page, "The blue bird", (32, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 250, 2, cv2.LINE_AA
    )
    ink_pixels = page > 160
    assert np.count_nonzero(ink_pixels) > 500

    normalized = normalize_polarity(page)
    assert np.median(normalized) > 125
    assert np.mean(normalized[ink_pixels]) < 40
    mask = _ink_mask(normalized)
    assert np.count_nonzero(mask[ink_pixels]) > np.count_nonzero(ink_pixels) * 0.7

    dark_ink_on_gray = np.full((220, 560), 120, dtype=np.uint8)
    cv2.putText(
        dark_ink_on_gray, "The blue bird", (32, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 15, 2
    )
    np.testing.assert_array_equal(normalize_polarity(dark_ink_on_gray), dark_ink_on_gray)


def test_remove_shadows_levels_paper_and_preserves_ink():
    clean = _three_lines()
    gradient = np.linspace(0.55, 1, clean.shape[1])
    shadowed = (clean * gradient).astype(np.uint8)
    restored = remove_shadows(shadowed)
    assert restored.dtype == np.uint8
    assert np.std(restored[clean == 255]) < np.std(shadowed[clean == 255]) / 3
    assert np.median(restored[clean < 30]) < 90


def test_inpaint_ruled_lines_removes_rules_and_preserves_vertical_strokes():
    page = np.full((120, 320), 245, dtype=np.uint8)
    page[49:52, 10:310] = 10
    page[30:91, 148:153] = 20

    cleaned = inpaint_ruled_lines(page)

    assert np.mean(cleaned[49:52, 20:130]) > 200
    assert np.max(cleaned[30:91, 148:153]) < 100
    assert cleaned[49:52, 148:153].mean() < 100


def test_inpaint_ruled_lines_removes_mid_gray_rule_and_preserves_vertical_stroke():
    page = np.full((120, 320), 245, dtype=np.uint8)
    page[49:52, 10:310] = 110
    page[30:91, 148:153] = 20

    cleaned = inpaint_ruled_lines(page)

    assert np.mean(cleaned[49:52, 20:130]) > 220
    assert np.mean(cleaned[49:52, 170:300]) > 220
    assert np.max(cleaned[30:91, 148:153]) < 100
    assert cleaned[49:52, 148:153].mean() < 100


def test_deskew_corrects_rotation_and_clamps_angle():
    image = _three_lines()
    height, width = image.shape
    transform = cv2.getRotationMatrix2D((width / 2, height / 2), 8.0, 1.0)
    tilted = cv2.warpAffine(image, transform, (width, height), borderValue=255)
    corrected, angle = deskew_image(tilted)
    assert angle == pytest.approx(-8.0, abs=1.0)
    assert corrected.shape == image.shape
    assert corrected[0, 0] == 255
    assert abs(deskew_image(tilted, max_angle=3.0)[1]) <= 3.0
    assert deskew_image(image)[1] == pytest.approx(0.0, abs=0.5)


def test_preprocess_orders_separate_lines_and_ignores_a_speckle():
    crops = preprocess_page(_encoded(255 - _three_lines()))
    assert [crop.line_index for crop in crops] == [0, 1, 2]
    for crop, baseline in zip(crops, (55, 115, 175), strict=True):
        x, y, width, height = crop.bbox
        assert x > 17
        assert y <= baseline < y + height
        assert crop.image.shape == (height + 8, width + 8)
        assert np.all(crop.image[:4] == 255)
        assert np.all(crop.image[-4:] == 255)
        assert np.median(crop.image) > 160


def test_single_line_and_blank_pages_fall_back_to_full_image():
    sample = _three_lines()[:70]
    for image in (sample, np.full_like(sample, 255), np.full((1, 1), 255, np.uint8)):
        crops = segment_lines(image)
        assert len(crops) == 1
        assert crops[0].bbox == (0, 0, image.shape[1], image.shape[0])
        assert crops[0].image is image


def test_continuous_vertical_stroke_is_not_split_into_multiple_crops():
    page = np.full((220, 320), 255, dtype=np.uint8)
    page[25:191, 150:158] = 15  # 166-px continuous vertical stroke

    crops = segment_lines(page)

    assert len(crops) == 1
    assert crops[0].bbox == (0, 0, page.shape[1], page.shape[0])


def test_merged_two_line_band_splits_across_thin_connecting_stroke():
    page = np.full((180, 560), 255, dtype=np.uint8)
    cv2.putText(page, "The blue bird", (32, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 20, 2, cv2.LINE_AA)
    cv2.putText(
        page, "writes the next line", (32, 115), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 20, 2, cv2.LINE_AA
    )
    page[45:115, 110:112] = 20  # 2-px connecting stroke between rows

    crops = segment_lines(page)

    assert len(crops) == 2
    assert crops[0].bbox[1] < 55 < crops[0].bbox[1] + crops[0].bbox[3]
    assert crops[1].bbox[1] < 115 < crops[1].bbox[1] + crops[1].bbox[3]
