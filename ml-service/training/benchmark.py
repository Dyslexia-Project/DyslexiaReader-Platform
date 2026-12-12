"""Compare OCR accuracy, reconstruction outcomes, and per-line latency across engines."""

from __future__ import annotations

import json
import re
import time
import unicodedata
from argparse import ArgumentParser
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ml_core.models.base import HandwritingRecognizer
from ml_core.models.crnn import CrnnOnnxRecognizer
from ml_core.models.trocr_onnx import TrOcrOnnxRecognizer
from ml_core.postprocessor import DyslexiaPostProcessor
from training.dataset import HandwritingSample, add_dataset_arguments, samples_for_split


def _edit_distance(reference: Sequence[str], hypothesis: Sequence[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for row, expected in enumerate(reference, start=1):
        current = [row]
        for column, actual in enumerate(hypothesis, start=1):
            current.append(
                min(
                    previous[column] + 1,
                    current[column - 1] + 1,
                    previous[column - 1] + (expected != actual),
                )
            )
        previous = current
    return previous[-1]


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


@dataclass(slots=True)
class _Evaluation:
    sample: HandwritingSample
    raw: str
    reconstructed: str
    abstentions: int
    word_opportunities: int
    latency_ms: float


def _error_rates(pairs: list[tuple[str, str]]) -> tuple[float | None, float | None]:
    char_errors = char_total = word_errors = word_total = 0
    for reference, hypothesis in pairs:
        char_errors += _edit_distance(reference, hypothesis)
        char_total += len(reference)
        expected, actual = reference.split(), hypothesis.split()
        word_errors += _edit_distance(expected, actual)
        word_total += len(expected)
    return _rate(char_errors, char_total), _rate(word_errors, word_total)


def _summarize(rows: list[_Evaluation]) -> dict[str, int | float | None]:
    literal = [(row.sample.literal_text, row.raw) for row in rows]
    reconstructed = [
        (row.sample.intended_text, row.reconstructed)
        for row in rows
        if row.sample.intended_text is not None
    ]
    identity = [row for row in rows if row.sample.intended_text == row.sample.literal_text]
    # Among known identity lines, count where reconstruction increases the character error.
    overcorrected = sum(
        _edit_distance(row.sample.literal_text, row.reconstructed)
        > _edit_distance(row.sample.literal_text, row.raw)
        for row in identity
    )
    cer, wer = _error_rates(literal)
    intended_cer, intended_wer = _error_rates(reconstructed)
    p50, p95 = np.percentile([row.latency_ms for row in rows], [50, 95])
    return {
        "lines": len(rows),
        "cer": cer,
        "wer": wer,
        "reconstructed_cer": intended_cer,
        "reconstructed_wer": intended_wer,
        "overcorrection_rate": _rate(overcorrected, len(identity)),
        "overcorrection_opportunities": len(identity),
        "abstention_rate": _rate(
            sum(row.abstentions for row in rows), sum(row.word_opportunities for row in rows)
        ),
        "p50_latency_ms": float(p50),
        "p95_latency_ms": float(p95),
    }


def benchmark_engine(
    engine: HandwritingRecognizer,
    samples: list[HandwritingSample],
    post_processor: DyslexiaPostProcessor,
) -> dict:
    """Measure warmed-up recognition and reconstruction on held-out line images."""
    if not engine.is_loaded:
        return {"weights_loaded": False, "metrics": None}
    if not samples or any(sample.image is None for sample in samples):
        raise ValueError("the benchmark requires labeled line images")
    engine.recognize_lines([samples[0].image])
    rows = []
    languages = defaultdict(list)
    kinds = defaultdict(list)
    for sample in samples:
        started = time.perf_counter_ns()
        predictions = engine.recognize_lines([sample.image])
        processed = post_processor.process_lines(predictions, language=sample.language)
        latency_ms = (time.perf_counter_ns() - started) / 1e6
        raw = unicodedata.normalize("NFC", predictions[0].text)
        reconstructed = unicodedata.normalize("NFC", processed.reconstructed_text)
        raw_words = len(re.findall(r"\w+", raw))
        abstentions = sum(span.correctionKind == "LOW_CONFIDENCE" for span in processed.word_spans)
        row = _Evaluation(
            sample,
            raw,
            reconstructed,
            min(raw_words, abstentions) if raw_words else 1,
            max(1, raw_words),
            latency_ms,
        )
        rows.append(row)
        languages[sample.language].append(row)
        kinds[sample.correction_kind].append(row)
    return {
        "weights_loaded": True,
        "metrics": _summarize(rows),
        "by_language": {language: _summarize(group) for language, group in languages.items()},
        "by_correction_kind": {kind: _summarize(group) for kind, group in kinds.items()},
    }


def main(argv: list[str] | None = None) -> None:
    parser = ArgumentParser(description=__doc__)
    add_dataset_arguments(parser)
    parser.add_argument("--model-dir", type=Path, default=Path("models"))
    parser.add_argument("--engine", choices=("both", "crnn", "trocr"), default="both")
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--split-manifest",
        type=Path,
        help="JSON split manifest pinning train/val/test writers",
    )
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    try:
        samples = samples_for_split(
            args, "test", limit=args.limit, augment=False, split_manifest=args.split_manifest
        )
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    if not samples:
        parser.error("no held-out lines; supply enough synthetic writers or a real writer map")
    engine_types = {"crnn": CrnnOnnxRecognizer, "trocr": TrOcrOnnxRecognizer}
    results = {}
    post_processor = DyslexiaPostProcessor()
    for engine_name, engine_type in engine_types.items():
        if args.engine in ("both", engine_name):
            engine = engine_type(model_dir=args.model_dir)
            results[engine.engine_name] = benchmark_engine(engine, samples, post_processor)
    print(json.dumps({"dataset": args.dataset, "split": "test", "engines": results}, indent=2))


if __name__ == "__main__":
    main()
