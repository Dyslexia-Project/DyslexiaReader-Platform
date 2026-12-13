"""Fine-tune a TrOCR checkpoint on literal labels and export interoperable ONNX graphs."""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

import torch
from PIL import Image

from ml_core.preprocessing import normalize_polarity
from training.dataset import (
    add_dataset_arguments,
    samples_and_manifest_for_split,
    save_split_manifest,
)
from training.train_crnn import shuffled_batches, training_device


def _smoke_checkpoint(texts: list[str]):
    """Make a small offline TrOCR model and a byte-level tokenizer for smoke training."""
    from tokenizers import Tokenizer, decoders, models, pre_tokenizers, processors, trainers
    from transformers import (
        RobertaTokenizerFast,
        TrOCRConfig,
        TrOCRProcessor,
        VisionEncoderDecoderConfig,
        VisionEncoderDecoderModel,
        ViTConfig,
        ViTImageProcessor,
    )

    tokenizer = Tokenizer(models.BPE(unk_token="<unk>"))
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    trainer = trainers.BpeTrainer(
        vocab_size=300,
        special_tokens=["<s>", "<pad>", "</s>", "<unk>", "<mask>"],
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
    )
    tokenizer.train_from_iterator(texts, trainer)
    tokenizer.post_processor = processors.RobertaProcessing(
        ("</s>", tokenizer.token_to_id("</s>")),
        ("<s>", tokenizer.token_to_id("<s>")),
        add_prefix_space=False,
    )
    fast_tokenizer = RobertaTokenizerFast(tokenizer_object=tokenizer)
    image_processor = ViTImageProcessor(size={"height": 32, "width": 32})
    processor = TrOCRProcessor(image_processor=image_processor, tokenizer=fast_tokenizer)
    encoder = ViTConfig(
        image_size=32,
        patch_size=8,
        hidden_size=32,
        num_hidden_layers=1,
        num_attention_heads=4,
        intermediate_size=64,
    )
    decoder = TrOCRConfig(
        vocab_size=len(fast_tokenizer),
        d_model=32,
        decoder_layers=1,
        decoder_attention_heads=4,
        decoder_ffn_dim=64,
        is_decoder=True,
        add_cross_attention=True,
        max_position_embeddings=128,
        pad_token_id=fast_tokenizer.pad_token_id,
        eos_token_id=fast_tokenizer.eos_token_id,
        bos_token_id=fast_tokenizer.bos_token_id,
    )
    config = VisionEncoderDecoderConfig.from_encoder_decoder_configs(
        encoder,
        decoder,
        decoder_start_token_id=fast_tokenizer.eos_token_id,
        pad_token_id=fast_tokenizer.pad_token_id,
        eos_token_id=fast_tokenizer.eos_token_id,
    )
    return VisionEncoderDecoderModel(config), processor


def _load_checkpoint(name: str):
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel

    model = VisionEncoderDecoderModel.from_pretrained(name)
    processor = TrOCRProcessor.from_pretrained(name, use_fast=False)
    return model, processor


def _export_onnx(model, processor, output: Path, *, quantize_int8: bool) -> None:
    from optimum.onnxruntime import ORTModelForVision2Seq

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp)
        checkpoint = staging / "checkpoint"
        exported = staging / "exported"
        model.cpu().eval().save_pretrained(checkpoint)
        processor.save_pretrained(checkpoint)
        ort_model = ORTModelForVision2Seq.from_pretrained(
            checkpoint, export=True, provider="CPUExecutionProvider", local_files_only=True
        )
        ort_model.save_pretrained(exported)
        processor.save_pretrained(exported)
        if quantize_int8:
            from onnxruntime.quantization import QuantType, quantize_dynamic

            for path in exported.glob("*.onnx"):
                quantized = staging / path.name
                quantize_dynamic(
                    path,
                    quantized,
                    weight_type=QuantType.QInt8,
                    op_types_to_quantize=["MatMul", "Gemm"],
                )
                quantized.replace(path)
        output.mkdir(parents=True, exist_ok=True)
        for path in exported.iterdir():
            path.replace(output / path.name)


def main(argv: list[str] | None = None) -> None:
    parser = ArgumentParser(description=__doc__)
    add_dataset_arguments(parser)
    parser.add_argument("--model", default="microsoft/trocr-small-handwritten")
    parser.add_argument("--smoke-test", action="store_true", help="use a tiny offline TrOCR model")
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=5e-5)
    parser.add_argument("--output", type=Path, default=Path("models/trocr"))
    parser.add_argument("--quantize-int8", action="store_true")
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
    samples = [sample for sample in source if sample.image is not None and sample.literal_text]
    if not samples:
        parser.error("no training lines with literal text")
    if args.smoke_test:
        model, processor = _smoke_checkpoint([sample.literal_text for sample in samples])
    else:
        model, processor = _load_checkpoint(args.model)
    model.to(device).train()
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate)
    print(f"device={device_name} train_lines={len(samples)} skipped={len(source) - len(samples)}")

    batches = shuffled_batches(samples, args.batch_size, args.epochs, args.seed)
    for step, batch in enumerate(batches, start=1):
        images = [
            Image.fromarray(normalize_polarity(sample.image)).convert("RGB") for sample in batch
        ]
        inputs = processor(images=images, return_tensors="pt").pixel_values.to(device)
        text_batch = processor.tokenizer(
            [sample.literal_text for sample in batch], padding=True, return_tensors="pt"
        )
        labels = text_batch.input_ids.masked_fill(text_batch.attention_mask == 0, -100).to(device)
        optimizer.zero_grad(set_to_none=True)
        loss = model(pixel_values=inputs, labels=labels).loss
        loss.backward()
        optimizer.step()
        print(f"step={step} cross_entropy={loss.item():.4f}", flush=True)
        if args.max_steps is not None and step >= args.max_steps:
            break
    _export_onnx(model, processor, args.output, quantize_int8=args.quantize_int8)
    manifest_path = save_split_manifest(
        args.output / "split_manifest.json",
        split_manifest["splits"],
        seed=split_manifest["seed"],
    )
    print(f"onnx={args.output} int8={args.quantize_int8}")
    print(f"split_manifest={manifest_path}")


if __name__ == "__main__":
    main()
