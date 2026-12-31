"""Download PP-OCRv6 small ONNX weights and their CTC character dictionary."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from urllib.request import Request, urlopen

_RECOGNITION_REPO = "PaddlePaddle/PP-OCRv6_small_rec_onnx"
_DETECTION_REPO = "PaddlePaddle/PP-OCRv6_small_det_onnx"
_USER_AGENT = "dyslexia-ml-service/ppocrv6-downloader"

# Romanian comma-below letters the recognition dictionary must cover.
_ROMANIAN_REQUIRED = set("ăâîșțĂÂÎȘȚ")


def _download(repo: str, filename: str, destination: Path) -> None:
    url = f"https://huggingface.co/{repo}/resolve/main/{filename}?download=true"
    temporary = destination.with_name(destination.name + ".part")
    request = Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urlopen(request, timeout=60) as response, temporary.open("wb") as output:
            shutil.copyfileobj(response, output, length=1024 * 1024)
        temporary.replace(destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _parse_character_dict(config: str) -> list[str]:
    characters: list[str] = []
    in_dictionary = False
    for line in config.splitlines():
        if line.strip() == "character_dict:":
            in_dictionary = True
            continue
        if not in_dictionary:
            continue
        if not line.startswith("  - "):
            if characters:
                break
            continue

        value = line[4:]
        if value.startswith("'") and value.endswith("'"):
            value = value[1:-1].replace("''", "'")
        elif value.startswith('"'):
            value = json.loads(value)
        if not value or "\n" in value or "\r" in value:
            raise ValueError("invalid character entry in PP-OCRv6 inference.yml")
        characters.append(value)
    if not characters:
        raise ValueError("PP-OCRv6 inference.yml has no character_dict entries")
    return characters


def download(output_dir: Path, *, with_detector: bool = False) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Downloading PP-OCRv6 small recognition model to {output_dir}")
    _download(_RECOGNITION_REPO, "inference.onnx", output_dir / "inference.onnx")
    _download(_RECOGNITION_REPO, "inference.yml", output_dir / "inference.yml")
    characters = _parse_character_dict((output_dir / "inference.yml").read_text(encoding="utf-8"))
    # The ONNX CTC head includes a trailing space class omitted by inference.yml.
    if " " not in characters:
        characters.append(" ")
    (output_dir / "dict.txt").write_text("\n".join(characters) + "\n", encoding="utf-8")
    print(f"Saved {len(characters)} CTC characters to {output_dir / 'dict.txt'}")

    # Verify the Romanian comma-below charset is present; the default Paddle recognition
    # dictionary ships Chinese+English and omits ăâîșțĂÂÎȘȚ, which silently degrades
    # ro-RO / bilingual recognition. Warn loudly so a Latin/RO weight set can be used.
    missing = _ROMANIAN_REQUIRED - set(characters)
    if missing:
        print(
            "WARNING: PP-OCRv6 dictionary is missing Romanian characters "
            f"{''.join(sorted(missing))}. ro-RO / bilingual-en-ro recognition will be "
            "degraded; download the Latin recognition weights instead.",
            file=sys.stderr,
        )
    else:
        print("Romanian charset check passed: all of ăâîșțĂÂÎȘȚ are present.")

    if with_detector:
        print(f"Downloading optional PP-OCRv6 small detector to {output_dir / 'det.onnx'}")
        _download(_DETECTION_REPO, "inference.onnx", output_dir / "det.onnx")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("models/ppocrv6"))
    parser.add_argument(
        "--with-detector",
        action="store_true",
        help="also download PP-OCRv6 small detector ONNX weights",
    )
    args = parser.parse_args()
    download(args.output_dir, with_detector=args.with_detector)


if __name__ == "__main__":
    main()
