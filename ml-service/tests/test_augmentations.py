import json
from argparse import Namespace

import cv2
import numpy as np
import pytest
from PIL import Image

from training.augmentations import (
    DyslexicAugmentPipeline,
    baseline_wave_jitter,
    corrupt_text_pair,
    elastic_stroke_warp,
    notebook_shadow_and_lines,
    random_dark_inversion,
    variable_word_spacing,
)
from training.dataset import (
    HandwritingSample,
    SyntheticHandwritingGenerator,
    load_gnhk_lines,
    load_split_manifest,
    samples_and_manifest_for_split,
    samples_for_split,
    save_split_manifest,
    split_by_writer,
)


@pytest.fixture
def line():
    image = np.full((52, 200), 255, dtype=np.uint8)
    cv2.putText(image, "blue     bird", (8, 39), cv2.FONT_HERSHEY_SIMPLEX, 0.75, 12, 2)
    return image


@pytest.mark.parametrize(
    "transform",
    [elastic_stroke_warp, baseline_wave_jitter, variable_word_spacing, notebook_shadow_and_lines],
)
def test_visual_augmentations_preserve_image_contract(transform, line):
    original = line.copy()
    transformed = transform(line, np.random.default_rng(42))
    assert transformed.dtype == line.dtype
    assert transformed.shape == line.shape
    assert not np.array_equal(transformed, line)
    assert np.count_nonzero(transformed < 75) > 50
    np.testing.assert_array_equal(line, original)


def test_dark_inversion_obeys_probability(line):
    np.testing.assert_array_equal(random_dark_inversion(line, probability=1.0), 255 - line)
    np.testing.assert_array_equal(random_dark_inversion(line, probability=0.0), line)


def test_pipeline_is_composable_and_reproducible(line):
    pipeline = DyslexicAugmentPipeline(((baseline_wave_jitter, 1.0), (elastic_stroke_warp, 0.0)))
    result, operations = pipeline.apply(line, np.random.default_rng(10))
    assert operations == ("baseline_wave_jitter",)
    np.testing.assert_array_equal(result, pipeline(line, np.random.default_rng(10)))


@pytest.mark.parametrize(
    ("intended", "language", "kind", "valid_literal"),
    [
        ("bad", "en-US", "MIRROR_REVERSAL", {"dad", "bab"}),
        ("the", "en-US", "TRANSPOSITION", {"hte", "teh"}),
        ("Phone!", "en-US", "PHONETIC_SPELLING", {"Fone!"}),
        ("Eu!", "ro-RO", "PHONETIC_SPELLING", {"Ieu!"}),
        ("școală", "ro-RO", "DIACRITIC_RESTORATION", {"scoala"}),
        ("Și", "ro-RO", "NONE", {"Și"}),
    ],
)
def test_corrupt_text_pairs_keep_original_intention(intended, language, kind, valid_literal):
    literal, clean, actual_kind = corrupt_text_pair(
        intended, language, np.random.default_rng(2), kind=kind
    )
    assert literal in valid_literal
    assert clean == intended
    assert actual_kind == kind


def test_unavailable_corruption_returns_identity():
    assert corrupt_text_pair("123", kind="TRANSPOSITION") == ("123", "123", "NONE")
    assert corrupt_text_pair("phone", unchanged_probability=1.0) == ("phone", "phone", "NONE")


def test_split_by_writer_is_reproducible_and_disjoint():
    originals = [
        HandwritingSample(f"{writer}:{line}", str(writer), "text", "text", "en-US", "synthetic")
        for writer in range(10)
        for line in range(3)
    ]
    split = split_by_writer(originals)
    assert split == split_by_writer(originals)
    writer_sets = [{sample.writer_id for sample in samples} for samples in split.values()]
    assert list(map(len, writer_sets)) == [8, 1, 1]
    assert sum(map(len, writer_sets)) == len(set.union(*writer_sets))
    assert all(sample.split == name for name, samples in split.items() for sample in samples)
    assert all(sample.split is None for sample in originals)


def test_synthetic_samples_retain_writer_split_and_paired_labels():
    generator = SyntheticHandwritingGenerator(pipeline=DyslexicAugmentPipeline(()))
    split = generator.generate_dataset(writer_count=3, lines_per_writer=4)
    assert all(len(samples) == 4 for samples in split.values())
    writers = [{sample.writer_id for sample in samples} for samples in split.values()]
    assert len(set.union(*writers)) == 3
    assert any("ș" in sample.intended_text.lower() for group in split.values() for sample in group)
    for name, group in split.items():
        for sample in group:
            assert sample.split == name
            assert sample.origin == "synthetic"
            assert sample.sample_id == f"{sample.parent_id}:rendered"
            assert sample.image.ndim == 2
            assert sample.image.min() < 90
            assert (sample.literal_text == sample.intended_text) == (
                sample.correction_kind == "NONE"
            )


def test_gnhk_line_loader_orders_words_and_retains_page_writer(tmp_path):
    annotations = [
        {
            "text": "pens",
            "type": "H",
            "line_idx": 1,
            "polygon": {
                "x0": 45,
                "y0": 10,
                "x1": 60,
                "y1": 10,
                "x2": 60,
                "y2": 22,
                "x3": 45,
                "y3": 22,
            },
        },
        {
            "text": "blue",
            "type": "H",
            "line_idx": 1,
            "polygon": {
                "x0": 10,
                "y0": 11,
                "x1": 40,
                "y1": 11,
                "x2": 40,
                "y2": 23,
                "x3": 10,
                "y3": 23,
            },
        },
    ]
    Image.new("L", (80, 30), 255).save(tmp_path / "page.jpg")
    (tmp_path / "page.json").write_text(json.dumps(annotations), encoding="utf-8")
    (sample,) = load_gnhk_lines(tmp_path, writer_ids={"page.jpg": "writer-1"})
    assert sample.writer_id == "gnhk:writer-1"
    assert sample.literal_text == "blue pens"
    assert sample.intended_text is None
    assert sample.image.shape == (14, 51)


def _write_gnhk_fixture(root, writers: int = 4) -> dict[str, str]:
    writer_map: dict[str, str] = {}
    for index in range(writers):
        image = np.full((48, 160), 255, dtype=np.uint8)
        cv2.putText(
            image, f"blue {index}", (10, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.75, 18, 2, cv2.LINE_AA
        )
        name = f"page_{index}.png"
        Image.fromarray(image).save(root / name)
        annotations = [
            {
                "text": "blue",
                "type": "H",
                "line_idx": 0,
                "polygon": {
                    "x0": 8,
                    "y0": 8,
                    "x1": 90,
                    "y1": 8,
                    "x2": 90,
                    "y2": 40,
                    "x3": 8,
                    "y3": 40,
                },
            },
            {
                "text": str(index),
                "type": "H",
                "line_idx": 0,
                "polygon": {
                    "x0": 95,
                    "y0": 8,
                    "x1": 145,
                    "y1": 8,
                    "x2": 145,
                    "y2": 40,
                    "x3": 95,
                    "y3": 40,
                },
            },
        ]
        (root / f"page_{index}.json").write_text(json.dumps(annotations), encoding="utf-8")
        writer_map[name] = f"writer-{index}"
    return writer_map


def test_gnhk_train_samples_augment_while_val_and_test_stay_clean(tmp_path):
    writer_map = _write_gnhk_fixture(tmp_path, writers=4)
    writer_map_path = tmp_path / "writers.json"
    writer_map_path.write_text(json.dumps(writer_map), encoding="utf-8")
    args = Namespace(
        dataset="gnhk",
        gnhk_dir=tmp_path,
        writer_map=writer_map_path,
        font=None,
        writers=4,
        lines_per_writer=1,
        seed=42,
        no_augment=False,
    )
    deterministic_pipeline = DyslexicAugmentPipeline(((baseline_wave_jitter, 1.0),))

    train_aug = samples_for_split(args, "train", augment=True, pipeline=deterministic_pipeline)
    train_raw = samples_for_split(args, "train", augment=False, pipeline=deterministic_pipeline)
    val_samples = samples_for_split(args, "val", augment=True, pipeline=deterministic_pipeline)
    test_samples = samples_for_split(args, "test", augment=True, pipeline=deterministic_pipeline)

    assert train_aug and val_samples and test_samples
    for aug_sample, raw_sample in zip(train_aug, train_raw, strict=True):
        assert aug_sample.augmentations == ("baseline_wave_jitter",)
        assert not np.array_equal(aug_sample.image, raw_sample.image)
    for held_out in (*val_samples, *test_samples):
        assert held_out.augmentations == ()


def test_iam_train_samples_augment_while_val_and_test_stay_clean(tmp_path, monkeypatch, line):
    writer_map = {"train:0": "w-train", "validation:0": "w-val", "test:0": "w-test"}
    writer_map_path = tmp_path / "iam_writers.json"
    writer_map_path.write_text(json.dumps(writer_map), encoding="utf-8")

    def fake_load_iam(split="train", *, writer_ids=None, limit=None, require_writer_ids=False):
        if limit == 0:
            return []
        source_split = "validation" if split == "val" else split
        writer = (writer_ids or {}).get(f"{source_split}:0", "unknown")
        return [
            HandwritingSample(
                f"iam:{source_split}:0",
                f"iam:{writer}",
                "blue bird",
                None,
                "en-US",
                "writer-observed",
                split,
                line.copy(),
            )
        ]

    monkeypatch.setattr("training.dataset.load_iam_lines", fake_load_iam)
    args = Namespace(
        dataset="iam",
        gnhk_dir=None,
        writer_map=writer_map_path,
        font=None,
        writers=3,
        lines_per_writer=1,
        seed=42,
        no_augment=False,
    )
    deterministic_pipeline = DyslexicAugmentPipeline(((baseline_wave_jitter, 1.0),))

    (train_sample,) = samples_for_split(
        args, "train", augment=True, pipeline=deterministic_pipeline
    )
    (val_sample,) = samples_for_split(args, "val", augment=True, pipeline=deterministic_pipeline)
    (test_sample,) = samples_for_split(args, "test", augment=True, pipeline=deterministic_pipeline)

    assert train_sample.augmentations == ("baseline_wave_jitter",)
    assert not np.array_equal(train_sample.image, line)
    assert val_sample.augmentations == ()
    assert test_sample.augmentations == ()
    np.testing.assert_array_equal(val_sample.image, line)
    np.testing.assert_array_equal(test_sample.image, line)


def test_split_manifest_round_trips_and_pins_test_writers(tmp_path):
    args_seed_42 = Namespace(
        dataset="synthetic",
        gnhk_dir=None,
        writer_map=None,
        font=None,
        writers=6,
        lines_per_writer=2,
        seed=42,
        no_augment=False,
    )
    _, manifest = samples_and_manifest_for_split(args_seed_42, "train")
    manifest_path = save_split_manifest(
        tmp_path / "split_manifest.json", manifest["splits"], seed=manifest["seed"]
    )
    loaded = load_split_manifest(manifest_path)
    assert loaded == manifest
    assert set(loaded["splits"].keys()) == {"train", "val", "test"}

    args_seed_99 = Namespace(
        dataset="synthetic",
        gnhk_dir=None,
        writer_map=None,
        font=None,
        writers=6,
        lines_per_writer=2,
        seed=99,
        no_augment=False,
    )
    pinned_test = samples_for_split(args_seed_99, "test", split_manifest=manifest_path)
    assert pinned_test
    assert sorted({sample.writer_id for sample in pinned_test}) == loaded["splits"]["test"]
    assert not set(loaded["splits"]["train"]).intersection(
        {sample.writer_id for sample in pinned_test}
    )
