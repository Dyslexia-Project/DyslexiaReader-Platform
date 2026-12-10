"""Writer-disjoint sample preparation for synthetic and real handwriting lines."""

from __future__ import annotations

import json
import random
import unicodedata
from argparse import ArgumentParser, Namespace
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.schemas import CorrectionKind, DocumentLanguage
from training.augmentations import DyslexicAugmentPipeline, corrupt_text_pair

Split = Literal["train", "val", "test"]
_SPLITS: tuple[Split, ...] = ("train", "val", "test")
_FONT_NAMES = (
    "URWChanceryL-MediItal.otf",
    "Z003-MediumItalic.otf",
    "DejaVuSans-Oblique.ttf",
    "DejaVuSerif-Italic.ttf",
    "LiberationSerif-Italic.ttf",
    "DejaVuSans.ttf",
)
_CORPUS: dict[DocumentLanguage, tuple[str, ...]] = {
    "en-US": (
        "The blue bird is near the school.",
        "Please write your name on the page.",
        "My phone is beside the window.",
        "We took a photo in the garden.",
        "They followed the path at night.",
        "Put the book on the right shelf.",
        "The dog ran across the bridge.",
        "We packed bread and apples for lunch.",
    ),
    "ro-RO": (
        "Școala este aproape de piață.",
        "Eu scriu cu stiloul în caiet.",
        "Andrei citește o carte frumoasă.",
        "Mâine mergem la munte împreună.",
        "Pâinea proaspătă este pe masă.",
        "Copiii desenează păsări și flori.",
        "Am pus șapte creioane în ghiozdan.",
        "Ținem umbrela lângă ușă.",
    ),
}


@dataclass(slots=True)
class HandwritingSample:
    sample_id: str
    writer_id: str
    literal_text: str
    intended_text: str | None
    language: DocumentLanguage
    origin: str
    split: Split | None = None
    image: np.ndarray | None = field(default=None, repr=False, compare=False)
    correction_kind: CorrectionKind = "NONE"
    parent_id: str | None = None
    augmentations: tuple[str, ...] = ()


def split_by_writer(
    samples: Sequence[HandwritingSample],
    train_ratio: float = 0.8,
    val_ratio: float = 0.1,
    seed: int = 42,
) -> dict[Split, list[HandwritingSample]]:
    """Assign whole writer groups and return records with the assigned split."""
    if not (0 <= train_ratio <= 1 and 0 <= val_ratio <= 1 - train_ratio + 1e-12):
        raise ValueError("split ratios must be nonnegative and total at most one")
    ratios = (train_ratio, val_ratio, max(0.0, 1 - train_ratio - val_ratio))
    writers = sorted({sample.writer_id for sample in samples})
    random.Random(seed).shuffle(writers)
    expected = [len(writers) * ratio for ratio in ratios]
    counts = [int(value) for value in expected]
    priority = sorted(range(3), key=lambda index: expected[index] - counts[index], reverse=True)
    for index in priority[: len(writers) - sum(counts)]:
        counts[index] += 1
    active = [index for index, ratio in enumerate(ratios) if ratio > 1e-12]
    if len(writers) >= len(active):
        for index in active:
            if counts[index] == 0:
                donor = max(active, key=counts.__getitem__)
                counts[donor] -= 1
                counts[index] += 1

    writer_splits = {}
    offset = 0
    result: dict[Split, list[HandwritingSample]] = {split: [] for split in _SPLITS}
    for split, count in zip(_SPLITS, counts, strict=True):
        writer_splits.update(dict.fromkeys(writers[offset : offset + count], split))
        offset += count
    for sample in samples:
        split = writer_splits[sample.writer_id]
        result[split].append(replace(sample, split=split))
    return result


def build_split_manifest(
    splits: Mapping[Split, Sequence[str] | Sequence[HandwritingSample]], *, seed: int
) -> dict[str, object]:
    """Build a JSON-serializable writer split manifest and assert pairwise disjointness."""
    normalized: dict[Split, list[str]] = {}
    seen: set[str] = set()
    for split in _SPLITS:
        raw_items = splits.get(split, ())
        writers = sorted(
            {
                item.writer_id if isinstance(item, HandwritingSample) else str(item)
                for item in raw_items
            }
        )
        overlap = seen.intersection(writers)
        if overlap:
            raise ValueError(f"split manifest has overlapping writers: {sorted(overlap)}")
        seen.update(writers)
        normalized[split] = writers
    return {"seed": int(seed), "splits": normalized}


def save_split_manifest(
    path: str | Path,
    splits: Mapping[Split, Sequence[str] | Sequence[HandwritingSample]],
    *,
    seed: int,
) -> Path:
    """Persist a writer split manifest alongside a trained checkpoint."""
    manifest = build_split_manifest(splits, seed=seed)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return target


def load_split_manifest(path: str | Path) -> dict[str, object]:
    """Load and validate a persisted writer split manifest."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("split manifest must be a JSON object")
    seed = data.get("seed")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("split manifest requires an integer 'seed'")
    raw_splits = data.get("splits")
    if not isinstance(raw_splits, dict):
        raise ValueError("split manifest requires a 'splits' mapping")
    parsed: dict[Split, list[str]] = {}
    for split in _SPLITS:
        entries = raw_splits.get(split)
        if not isinstance(entries, list) or not all(isinstance(item, str) for item in entries):
            raise ValueError(f"split manifest 'splits.{split}' must be a list of writer IDs")
        parsed[split] = entries
    return build_split_manifest(parsed, seed=seed)


def split_by_manifest(
    samples: Sequence[HandwritingSample], manifest: Mapping[str, object]
) -> dict[Split, list[HandwritingSample]]:
    """Assign samples strictly according to a pinned writer split manifest."""
    raw_splits = manifest.get("splits")
    if not isinstance(raw_splits, Mapping):
        raise ValueError("split manifest requires a 'splits' mapping")
    validated = build_split_manifest(raw_splits, seed=int(manifest.get("seed", 0)))
    writer_splits: dict[str, Split] = {}
    for split in _SPLITS:
        for writer_id in validated["splits"][split]:
            writer_splits[writer_id] = split
    result: dict[Split, list[HandwritingSample]] = {split: [] for split in _SPLITS}
    for sample in samples:
        assigned = writer_splits.get(sample.writer_id)
        if assigned is not None:
            result[assigned].append(replace(sample, split=assigned))
    return result


def augment_real_samples(
    samples: Sequence[HandwritingSample],
    *,
    seed: int = 42,
    pipeline: DyslexicAugmentPipeline | None = None,
) -> list[HandwritingSample]:
    """Apply visual dyslexic augmentations to real handwriting line samples."""
    active_pipeline = pipeline if pipeline is not None else DyslexicAugmentPipeline()
    augmented_samples: list[HandwritingSample] = []
    for sample in samples:
        if sample.image is None:
            augmented_samples.append(sample)
            continue
        rng = np.random.default_rng(
            random.Random(f"{seed}:augment:{sample.sample_id}").getrandbits(64)
        )
        augmented, operations = active_pipeline.apply(sample.image, rng)
        augmented_samples.append(
            replace(
                sample,
                image=augmented,
                augmentations=sample.augmentations + operations,
            )
        )
    return augmented_samples


def _find_fonts(font_paths: Sequence[str | Path] | None) -> tuple[str, ...]:
    fonts = []
    for path in font_paths or _FONT_NAMES:
        try:
            font = ImageFont.truetype(str(path), 28)
        except OSError:
            if font_paths:
                raise
            continue
        missing = bytes(font.getmask("\u0378"))
        if all(bytes(font.getmask(char)) != missing for char in "ăâîșțĂÂÎȘȚ"):
            fonts.append(str(path))
        elif font_paths:
            raise ValueError(f"font {path} lacks Romanian glyphs")
    if not fonts:
        raise FileNotFoundError("provide a TrueType/OpenType font with Romanian diacritics")
    return tuple(fonts)


class SyntheticHandwritingGenerator:
    """Render bilingual literal glyphs using reproducible font and ink profiles."""

    def __init__(
        self,
        font_paths: Sequence[str | Path] | None = None,
        pipeline: DyslexicAugmentPipeline | None = None,
        *,
        seed: int = 42,
        unchanged_probability: float = 0.3,
    ) -> None:
        self._fonts = _find_fonts(font_paths)
        self._pipeline = pipeline if pipeline is not None else DyslexicAugmentPipeline()
        self._seed = seed
        self._unchanged_probability = unchanged_probability

    def render_sample(self, sample: HandwritingSample) -> HandwritingSample:
        """Render a prepared sample while retaining its preassigned writer split."""
        rng = np.random.default_rng(
            random.Random(f"{self._seed}:{sample.sample_id}").getrandbits(64)
        )
        writer = random.Random(f"{self._seed}:{sample.writer_id}")
        literal, intended, kind = corrupt_text_pair(
            sample.literal_text,
            sample.language,
            rng,
            unchanged_probability=self._unchanged_probability,
        )
        font = ImageFont.truetype(writer.choice(self._fonts), writer.randint(26, 36))
        left, top, right, bottom = font.getbbox(literal)
        margin = 12
        paper = int(rng.integers(239, 256))
        image = Image.new(
            "L", (max(1, right - left) + 2 * margin, bottom - top + 2 * margin), paper
        )
        ImageDraw.Draw(image).text(
            (margin - left, margin - top), literal, fill=writer.randint(15, 65), font=font
        )
        augmented, operations = self._pipeline.apply(np.asarray(image), rng)
        return replace(
            sample,
            sample_id=f"{sample.sample_id}:rendered",
            parent_id=sample.sample_id,
            literal_text=literal,
            intended_text=intended,
            correction_kind=kind,
            augmentations=operations,
            image=augmented,
        )

    def _build_originals(
        self, *, writer_count: int = 16, lines_per_writer: int = 8
    ) -> list[HandwritingSample]:
        if writer_count < 1 or lines_per_writer < 1:
            raise ValueError("writer_count and lines_per_writer must be positive")
        originals = []
        for writer in range(writer_count):
            for line in range(lines_per_writer):
                language: DocumentLanguage = "en-US" if (line + writer) % 2 == 0 else "ro-RO"
                texts = _CORPUS[language]
                text = texts[(line // 2 + writer) % len(texts)]
                originals.append(
                    HandwritingSample(
                        f"synthetic:{writer}:{line}",
                        f"synthetic:{writer}",
                        text,
                        text,
                        language,
                        "synthetic",
                    )
                )
        return originals

    def generate_dataset(
        self, *, writer_count: int = 16, lines_per_writer: int = 8, split: Split | None = None
    ) -> dict[Split, list[HandwritingSample]]:
        """Split synthetic writer profiles before generating any perturbed examples."""
        originals = self._build_originals(
            writer_count=writer_count, lines_per_writer=lines_per_writer
        )
        groups = split_by_writer(originals, seed=self._seed)
        return {
            name: [self.render_sample(sample) for sample in records]
            for name, records in groups.items()
            if split is None or name == split
        }


def load_iam_lines(
    split: Split = "train",
    *,
    writer_ids: Mapping[str, str] | None = None,
    limit: int | None = None,
    require_writer_ids: bool = False,
) -> list[HandwritingSample]:
    """Load Teklia/IAM-line and keep unknown writers in one shared writer group.

    The published dataset has image and text fields. A writer map can supply optional
    identities keyed by the original split and row position, for example "train:0".
    """
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError("loading IAM-line requires the train extra with datasets") from exc

    source_split = "validation" if split == "val" else split
    source = load_dataset("Teklia/IAM-line", split=source_split)
    if require_writer_ids and any(
        not (writer_ids or {}).get(f"{source_split}:{index}") for index in range(len(source))
    ):
        raise ValueError(f"IAM writer map must cover all {source_split} records")
    if limit is not None:
        source = source.select(range(min(limit, len(source))))
    samples = []
    for index, row in enumerate(source):
        key = f"{source_split}:{index}"
        writer = (writer_ids or {}).get(key) or "unknown"
        image = np.asarray(row["image"].convert("L"))
        text = unicodedata.normalize("NFC", row["text"])
        samples.append(
            HandwritingSample(
                f"iam:{key}", f"iam:{writer}", text, None, "en-US", "writer-observed", split, image
            )
        )
    return samples


def _gnhk_box(polygon: dict[str, int]) -> tuple[int, int, int, int]:
    xs = [polygon[f"x{index}"] for index in range(4)]
    ys = [polygon[f"y{index}"] for index in range(4)]
    return int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))


def load_gnhk_lines(
    root: str | Path, *, writer_ids: Mapping[str, str] | None = None
) -> list[HandwritingSample]:
    """Crop GNHK line images from matching image/JSON pairs in an extracted directory."""
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(root)
    suffixes = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
    images = sorted(path for path in root.rglob("*") if path.suffix.lower() in suffixes)
    samples = []
    for image_path in images:
        annotation_path = image_path.with_suffix(".json")
        if not annotation_path.is_file():
            continue
        annotations = json.loads(annotation_path.read_text(encoding="utf-8"))
        by_line = defaultdict(list)
        for word in annotations:
            by_line[word["line_idx"]].append(word)
        key = image_path.relative_to(root).as_posix()
        if writer_ids is not None and not writer_ids.get(key):
            raise ValueError(f"GNHK writer map is missing {key}")
        writer = (writer_ids or {}).get(key) or "unknown"
        with Image.open(image_path) as source:
            gray = source.convert("L")
            for line_idx, words in sorted(by_line.items()):
                if any(
                    word["type"] != "H" or word["text"] in {"%math%", "%SC%", "%NA%"}
                    for word in words
                ):
                    continue
                entries = sorted(
                    ((_gnhk_box(word["polygon"]), word["text"]) for word in words),
                    key=lambda entry: entry[0][0],
                )
                left, top, right, bottom = zip(*(box for box, _ in entries), strict=True)
                bounds = (
                    max(0, min(left)),
                    max(0, min(top)),
                    min(gray.width, max(right) + 1),
                    min(gray.height, max(bottom) + 1),
                )
                if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
                    continue
                text = unicodedata.normalize("NFC", " ".join(word for _, word in entries))
                samples.append(
                    HandwritingSample(
                        f"gnhk:{key}:{line_idx}",
                        f"gnhk:{writer}",
                        text,
                        None,
                        "en-GB",
                        "writer-observed",
                        image=np.asarray(gray.crop(bounds)),
                    )
                )
    return samples


def add_dataset_arguments(parser: ArgumentParser) -> None:
    parser.add_argument("--dataset", choices=("synthetic", "iam", "gnhk"), default="synthetic")
    parser.add_argument(
        "--gnhk-dir", type=Path, help="directory with extracted GNHK image/JSON pairs"
    )
    parser.add_argument("--writer-map", type=Path, help="JSON dataset record-to-writer mapping")
    parser.add_argument("--font", action="append", help="synthetic TrueType/OpenType font path")
    parser.add_argument(
        "--writers", type=int, default=16, help="number of synthetic writer profiles"
    )
    parser.add_argument("--lines-per-writer", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--no-augment",
        action="store_true",
        help="disable visual augmentations on real training splits",
    )


def _synthetic_writer_count_for_manifest(
    requested_writers: int, manifest: Mapping[str, object]
) -> int:
    max_index = -1
    splits = manifest.get("splits", {})
    if isinstance(splits, Mapping):
        for entries in splits.values():
            for writer_id in entries:
                if isinstance(writer_id, str) and writer_id.startswith("synthetic:"):
                    suffix = writer_id.split(":", 1)[1]
                    if suffix.isdigit():
                        max_index = max(max_index, int(suffix))
    return max(requested_writers, max_index + 1)


def samples_and_manifest_for_split(
    args: Namespace,
    split: Split,
    *,
    limit: int | None = None,
    augment: bool | None = None,
    pipeline: DyslexicAugmentPipeline | None = None,
    split_manifest: str | Path | None = None,
) -> tuple[list[HandwritingSample], dict[str, object]]:
    """Resolve the requested CLI corpus, returning the split samples and writer manifest."""
    if augment is None:
        should_augment = split == "train" and not getattr(args, "no_augment", False)
    else:
        should_augment = bool(augment) and split == "train"

    manifest_path = split_manifest if split_manifest is not None else getattr(
        args, "split_manifest", None
    )
    pinned_manifest = load_split_manifest(manifest_path) if manifest_path is not None else None

    if args.dataset == "synthetic":
        generator = SyntheticHandwritingGenerator(font_paths=args.font, seed=args.seed)
        writer_count = (
            _synthetic_writer_count_for_manifest(args.writers, pinned_manifest)
            if pinned_manifest is not None
            else args.writers
        )
        originals = generator._build_originals(
            writer_count=writer_count, lines_per_writer=args.lines_per_writer
        )
        if pinned_manifest is not None:
            groups = split_by_manifest(originals, pinned_manifest)
            manifest = pinned_manifest
        else:
            groups = split_by_writer(originals, seed=args.seed)
            manifest = build_split_manifest(groups, seed=args.seed)
        samples = [generator.render_sample(sample) for sample in groups[split][:limit]]
        return samples, manifest

    writer_map = None
    if args.writer_map is not None:
        writer_map = json.loads(args.writer_map.read_text(encoding="utf-8"))

    if args.dataset == "iam":
        if split != "train" and writer_map is None:
            raise ValueError("IAM evaluation needs a verified original-row writer map")
        train_writers = {
            f"iam:{writer}"
            for key, writer in (writer_map or {}).items()
            if key.startswith("train:")
        }
        val_writers = {
            f"iam:{writer}"
            for key, writer in (writer_map or {}).items()
            if key.startswith("validation:")
        }
        test_writers = {
            f"iam:{writer}"
            for key, writer in (writer_map or {}).items()
            if key.startswith("test:")
        }
        if split != "train":
            # Check the whole training split's provenance without decoding its images.
            load_iam_lines("train", writer_ids=writer_map, limit=0, require_writer_ids=True)
            eval_writers = val_writers if split == "val" else test_writers
            if train_writers.intersection(eval_writers):
                raise ValueError("IAM source splits overlap by writer")
        samples = load_iam_lines(
            split,
            writer_ids=writer_map,
            limit=None if pinned_manifest is not None else limit,
            require_writer_ids=writer_map is not None,
        )
        if split != "train" and any(sample.writer_id in train_writers for sample in samples):
            raise ValueError("IAM source splits overlap by writer")
        if pinned_manifest is not None:
            allowed_writers = set(pinned_manifest["splits"][split])
            samples = [sample for sample in samples if sample.writer_id in allowed_writers][:limit]
            manifest = pinned_manifest
        elif writer_map is not None:
            manifest = build_split_manifest(
                {
                    "train": sorted(train_writers),
                    "val": sorted(val_writers),
                    "test": sorted(test_writers),
                },
                seed=args.seed,
            )
        else:
            manifest = build_split_manifest(
                {
                    "train": [sample.writer_id for sample in samples] if split == "train" else [],
                    "val": [sample.writer_id for sample in samples] if split == "val" else [],
                    "test": [sample.writer_id for sample in samples] if split == "test" else [],
                },
                seed=args.seed,
            )
    else:
        if args.gnhk_dir is None:
            raise ValueError("--gnhk-dir is required when using GNHK")
        all_samples = load_gnhk_lines(args.gnhk_dir, writer_ids=writer_map)
        if pinned_manifest is not None:
            groups = split_by_manifest(all_samples, pinned_manifest)
            manifest = pinned_manifest
        else:
            groups = split_by_writer(all_samples, seed=args.seed)
            manifest = build_split_manifest(groups, seed=args.seed)
        samples = groups[split][:limit]

    if should_augment:
        samples = augment_real_samples(samples, seed=args.seed, pipeline=pipeline)
    return samples, manifest


def samples_for_split(
    args: Namespace,
    split: Split,
    *,
    limit: int | None = None,
    augment: bool | None = None,
    pipeline: DyslexicAugmentPipeline | None = None,
    split_manifest: str | Path | None = None,
) -> list[HandwritingSample]:
    """Resolve the requested CLI corpus and return one split."""
    samples, _ = samples_and_manifest_for_split(
        args,
        split,
        limit=limit,
        augment=augment,
        pipeline=pipeline,
        split_manifest=split_manifest,
    )
    return samples
