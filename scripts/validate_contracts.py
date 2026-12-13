"""Validate shared contract examples, including the desktop repository's sample."""

import argparse
import json
from pathlib import Path

from jsonschema import Draft7Validator


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "docs" / "contracts"


def load_json(path: Path):
    with path.open(encoding="utf-8") as source:
        return json.load(source)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--desktop-root", type=Path, required=True)
    parser.add_argument("--speech-response", type=Path)
    parser.add_argument("--document-response", type=Path)
    args = parser.parse_args()
    desktop = args.desktop_root

    examples = {
        "reading-profile": [
            CONTRACTS / "reading-profile.example.json",
            desktop / "docs/contracts/reading-profile.example.json",
            *(ROOT / "docs/sample-profiles").glob("*.json"),
        ],
        "speech-synthesis": [CONTRACTS / "speech-synthesis.example.json"],
        "document-extract-v1": [CONTRACTS / "document-extract-v1.example.json"],
    }
    if args.speech_response:
        examples["speech-synthesis"].append(args.speech_response)
    if args.document_response:
        examples["document-extract-v1"].append(args.document_response)
    failures = []
    for name, paths in examples.items():
        schema_paths = [
            CONTRACTS / f"{name}.schema.json",
            desktop / "docs/contracts" / f"{name}.schema.json",
        ]
        for schema_path in schema_paths:
            schema = load_json(schema_path)
            Draft7Validator.check_schema(schema)
            validator = Draft7Validator(schema)
            for path in paths:
                errors = sorted(validator.iter_errors(load_json(path)), key=lambda e: list(map(str, e.path)))
                if errors:
                    failures.extend(f"{path} against {schema_path}: {error.json_path}: {error.message}" for error in errors)
                else:
                    print(f"OK {path} against {schema_path}")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
