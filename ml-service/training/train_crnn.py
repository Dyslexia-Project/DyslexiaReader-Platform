"""Train the CRNN on literal line labels and export models/crnn_ctc.onnx."""

from __future__ import annotations

import random
from argparse import ArgumentParser
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
import torch
from torch import nn

from ml_core.models.crnn import (
    CHAR_TO_INDEX,
    IMAGE_HEIGHT,
    CrnnBiLstm,
    export_crnn_to_onnx,
    prepare_crnn_input,
)
from training.dataset import (
    HandwritingSample,
    add_dataset_arguments,
    samples_and_manifest_for_split,
    save_split_manifest,
)


def training_device() -> tuple[torch.device, str]:
    if torch.cuda.is_available():
        return torch.device("cuda"), "ROCm" if torch.version.hip else "CUDA"
    return torch.device("cpu"), "CPU"


def shuffled_batches(
    samples: Sequence[HandwritingSample], batch_size: int, epochs: int, seed: int
) -> Iterator[list[HandwritingSample]]:
    rng = random.Random(seed)
    indices = list(range(len(samples)))
    for _ in range(epochs):
        rng.shuffle(indices)
        for offset in range(0, len(indices), batch_size):
            yield [samples[index] for index in indices[offset : offset + batch_size]]


def _ctc_batch(
    samples: list[HandwritingSample],
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    images = []
    targets = []
    widths = []
    for sample in samples:
        image = prepare_crnn_input(sample.image)
        target = [CHAR_TO_INDEX[character] for character in sample.literal_text]
        repeats = sum(left == right for left, right in zip(target, target[1:], strict=False))
        widths.append(max(image.shape[-1], 4 * (len(target) + repeats)))
        images.append(image)
        targets.append(target)
    batch = np.ones((len(images), 1, IMAGE_HEIGHT, max(widths)), dtype=np.float32)
    for index, image in enumerate(images):
        batch[index, :, :, : image.shape[-1]] = image
    return (
        torch.from_numpy(batch),
        torch.tensor([index for target in targets for index in target], dtype=torch.long),
        torch.tensor([width // 4 for width in widths], dtype=torch.long),
        torch.tensor([len(target) for target in targets], dtype=torch.long),
    )


def main(argv: list[str] | None = None) -> None:
    parser = ArgumentParser(description=__doc__)
    add_dataset_arguments(parser)
    parser.add_argument("--smoke-test", action="store_true", help="use a small synthetic dataset")
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=1e-3)
    parser.add_argument("--output", type=Path, default=Path("models/crnn_ctc.onnx"))
    args = parser.parse_args(argv)
    if min(args.epochs, args.batch_size, args.max_steps or 1) < 1 or args.max_steps == 0:
        parser.error("--epochs, --batch-size, and --max-steps must be positive")
    if args.smoke_test:
        args.dataset, args.writers, args.lines_per_writer = "synthetic", 3, 4
        args.max_steps = args.max_steps or 1
        args.batch_size = min(args.batch_size, 2)

    device, device_name = training_device()
    if device.type == "cpu" and args.smoke_test:
        torch.set_num_threads(min(4, torch.get_num_threads()))
    torch.manual_seed(args.seed)
    try:
        source, split_manifest = samples_and_manifest_for_split(
            args, "train", augment=not args.no_augment
        )
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    samples = [
        sample
        for sample in source
        if sample.image is not None
        and sample.literal_text
        and all(character in CHAR_TO_INDEX for character in sample.literal_text)
    ]
    if not samples:
        parser.error("no training lines with supported CRNN characters")
    print(f"device={device_name} train_lines={len(samples)} skipped={len(source) - len(samples)}")

    model = CrnnBiLstm().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate)
    loss_fn = nn.CTCLoss(blank=0)
    batches = shuffled_batches(samples, args.batch_size, args.epochs, args.seed)
    for step, batch in enumerate(batches, start=1):
        images, targets, input_lengths, target_lengths = _ctc_batch(batch)
        optimizer.zero_grad(set_to_none=True)
        logits = model(images.to(device))
        loss = loss_fn(
            logits.log_softmax(dim=-1), targets.to(device), input_lengths, target_lengths
        )
        loss.backward()
        optimizer.step()
        print(f"step={step} ctc_loss={loss.item():.4f}", flush=True)
        if args.max_steps is not None and step >= args.max_steps:
            break
    output = export_crnn_to_onnx(model.cpu(), args.output)
    manifest_path = save_split_manifest(
        output.parent / "split_manifest.json",
        split_manifest["splits"],
        seed=split_manifest["seed"],
    )
    print(f"onnx={output}")
    print(f"split_manifest={manifest_path}")


if __name__ == "__main__":
    main()
