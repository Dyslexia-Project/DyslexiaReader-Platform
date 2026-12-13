"""Compare OCR accuracy, reconstruction outcomes, and per-line latency across engines."""

from __future__ import annotations

import json
import re
import resource
import time
import unicodedata
from argparse import ArgumentParser
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ml_core.contextual_reranker import OnnxMaskedLmReranker
from ml_core.models.base import HandwritingRecognizer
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


def _peak_rss_mib() -> float:
    """Process peak resident set size in MiB (``ru_maxrss`` is KiB on Linux)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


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
        "peak_rss_mib": _peak_rss_mib(),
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
    parser.add_argument(
        "--engine", choices=("all", "both", "crnn", "trocr", "ppocrv6"), default="all"
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--ablate-reranker",
        action="store_true",
        help="Run each engine twice: rule_only (no reranker) and with_reranker (ONNX MLM)",
    )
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
    def _selected(engine_name: str) -> bool:
        # "all"/"both" run every engine; "both" is retained for backward compatibility.
        return args.engine in ("all", "both") or args.engine == engine_name

    # Import only the engines under test. Importing the CRNN trainer also loads Torch
    # when installed, which would inflate the PP-OCRv6 ONNX benchmark's process RSS.
    engine_types: dict[str, type[HandwritingRecognizer]] = {}
    if _selected("crnn"):
        from ml_core.models.crnn import CrnnOnnxRecognizer

        engine_types["crnn"] = CrnnOnnxRecognizer
    if _selected("trocr"):
        from ml_core.models.trocr_onnx import TrOcrOnnxRecognizer

        engine_types["trocr"] = TrOcrOnnxRecognizer
    if _selected("ppocrv6"):
        from ml_core.models.ppocr_v6_onnx import PpOcrV6OnnxRecognizer

        engine_types["ppocrv6"] = PpOcrV6OnnxRecognizer

    # One post-processor variant per run. With --ablate-reranker we contrast the fast
    # rule-only path against the ONNX masked-LM reranker path for every loaded engine.
    if args.ablate_reranker:
        reranker = OnnxMaskedLmReranker(model_dir=args.model_dir)
        variants = {
            "rule_only": DyslexiaPostProcessor(reranker=None),
            "with_reranker": DyslexiaPostProcessor(reranker=reranker),
        }
    else:
        variants = {"default": DyslexiaPostProcessor()}

    results: dict = {}
    for engine_name, engine_type in engine_types.items():
        engine = engine_type(model_dir=args.model_dir)
        # Key by the CLI engine name: crnn and ppocrv6 share the same engine_name label.
        if args.ablate_reranker:
            results[engine_name] = {
                variant_name: benchmark_engine(engine, samples, post_processor)
                for variant_name, post_processor in variants.items()
            }
        else:
            results[engine_name] = benchmark_engine(engine, samples, variants["default"])
    report = {"dataset": args.dataset, "split": "test", "engines": results}
    if args.ablate_reranker:
        report["reranker_loaded"] = reranker.is_loaded
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
