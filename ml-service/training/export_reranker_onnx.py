"""Export a multilingual masked-LM to INT8 ONNX for the contextual reranker.

Exports ``distilbert-base-multilingual-cased`` (or another DistilBERT masked LM) to
ONNX with dynamic batch, sequence and mask axes, applies dynamic INT8 weight
quantization, saves ``vocab.txt`` and ``tokenizer.json`` next to it, and runs a
short English + Romanian sanity probe.

Usage::

    python -m training.export_reranker_onnx \\
        --model-id distilbert-base-multilingual-cased \\
        --output-dir models/reranker
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import numpy as np
import torch
from torch import nn

DEFAULT_MODEL_ID = "distilbert-base-multilingual-cased"


class _TiedWordEmbeddings(nn.Module):
    """Keep vocabulary columns shared by the embedding lookup and vocabulary projection."""

    def __init__(self, weight: torch.Tensor) -> None:
        super().__init__()
        self.weight = nn.Parameter(weight.detach().T.contiguous(), requires_grad=False)

    def forward(self, input_ids: torch.Tensor) -> torch.Tensor:
        selected = self.weight.index_select(1, input_ids.flatten()).T
        return selected.reshape(*input_ids.shape, self.weight.shape[0])


class MaskedPositionLMWrapper(nn.Module):
    """Run the encoder on the sentence and predict vocabulary logits only at masks."""

    def __init__(self, model: nn.Module) -> None:
        super().__init__()
        self.encoder = model.base_model
        self.vocab_transform = model.vocab_transform
        self.activation = model.activation
        self.vocab_layer_norm = model.vocab_layer_norm
        self.vocab_projector = model.vocab_projector

        if model.get_input_embeddings().weight is model.vocab_projector.weight:
            # A full transpose between quantized Gather and MatMul can leave the
            # vocabulary projection in FP32. Look up columns of the shared weight.
            self.encoder.set_input_embeddings(_TiedWordEmbeddings(model.vocab_projector.weight))
            self.vocab_bias = model.vocab_projector.bias
            self.vocab_projector = None

    def forward(
        self, input_ids: torch.Tensor, attention_mask: torch.Tensor, mask_positions: torch.Tensor
    ) -> torch.Tensor:
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        indices = mask_positions.unsqueeze(-1).expand(-1, -1, hidden.shape[-1])
        masked = torch.gather(hidden, dim=1, index=indices)
        transformed = self.vocab_layer_norm(self.activation(self.vocab_transform(masked)))
        if self.vocab_projector is not None:
            return self.vocab_projector(transformed)
        weight = self.encoder.get_input_embeddings().weight
        return transformed @ weight + self.vocab_bias


def _mib(path: Path) -> float:
    return path.stat().st_size / (1024 * 1024)


def export(
    model_id: str, output_dir: Path, *, opset: int = 17, run_probe: bool = True
) -> Path:
    """Export, quantize to INT8, and persist the tokenizer. Returns INT8 path."""
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from transformers import AutoModelForMaskedLM, AutoTokenizer

    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Loading masked-LM {model_id}")
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    model = AutoModelForMaskedLM.from_pretrained(model_id)
    if model.config.model_type != "distilbert":
        raise ValueError("the gathered export requires a DistilBERT masked-LM checkpoint")
    wrapper = MaskedPositionLMWrapper(model).eval()

    sample = tokenizer(
        ["I have blond [MASK] [MASK] today", "merg la [MASK] [MASK] pentru lumină"],
        return_tensors="pt",
        padding=True,
    )
    sample_masks = (sample["input_ids"] == tokenizer.mask_token_id).nonzero()
    sample_positions = sample_masks[:, 1].reshape(2, 2)
    input_names = ["input_ids", "attention_mask", "mask_positions"]
    dynamic_axes = {
        "input_ids": {0: "batch_size", 1: "sequence_length"},
        "attention_mask": {0: "batch_size", 1: "sequence_length"},
        "mask_positions": {0: "batch_size", 1: "mask_count"},
        "logits": {0: "batch_size", 1: "mask_count"},
    }

    int8_path = output_dir / "model_int8.onnx"
    with tempfile.TemporaryDirectory(dir=output_dir) as workdir:
        staging = Path(workdir)
        tokenizer_dir = staging / "tokenizer"
        tokenizer.save_pretrained(tokenizer_dir)
        fp32_path = staging / "model.onnx"
        print(f"Exporting ONNX graph (opset {opset})")
        torch.onnx.export(
            wrapper,
            (sample["input_ids"], sample["attention_mask"], sample_positions),
            str(fp32_path),
            input_names=input_names,
            output_names=["logits"],
            dynamic_axes=dynamic_axes,
            opset_version=opset,
            do_constant_folding=True,
        )
        staged_int8 = staging / int8_path.name
        print("Quantizing weights to INT8")
        quantize_dynamic(
            model_input=str(fp32_path),
            model_output=str(staged_int8),
            weight_type=QuantType.QInt8,
        )
        if run_probe:
            sanity_probe(staged_int8, tokenizer_dir)
        for asset in tokenizer_dir.iterdir():
            asset.replace(output_dir / asset.name)
        staged_int8.replace(int8_path)

    print(f"Saved {int8_path.name} ({_mib(int8_path):.2f} MiB)")
    print(f"Saved vocab.txt and tokenizer.json to {output_dir}")
    return int8_path


def _score_word(session, tokenizer, text: str, word: str) -> float:
    """Mean subword log-prob of ``word`` at the single [MASK] in ``text``."""
    subword_ids = tokenizer(word, add_special_tokens=False)["input_ids"]
    template = tokenizer(text, add_special_tokens=True)["input_ids"]
    mask_index = template.index(tokenizer.mask_token_id)
    input_ids = (
        template[:mask_index]
        + [tokenizer.mask_token_id] * len(subword_ids)
        + template[mask_index + 1 :]
    )
    arr = np.asarray([input_ids], dtype=np.int64)
    mask_positions = np.arange(mask_index, mask_index + len(subword_ids), dtype=np.int64)
    feeds = {
        "input_ids": arr,
        "attention_mask": np.ones_like(arr),
        "mask_positions": mask_positions[None],
    }
    logits = session.run(None, feeds)[0][0]
    total = 0.0
    for offset, token_id in enumerate(subword_ids):
        row = logits[offset].astype(np.float64)
        row = row - row.max()
        log_probs = row - np.log(np.exp(row).sum())
        total += float(log_probs[token_id])
    return total / len(subword_ids)


def sanity_probe(int8_path: Path, output_dir: Path) -> None:
    """Confirm the INT8 model prefers the sensible EN and RO candidates."""
    import onnxruntime as ort
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(output_dir)
    session = ort.InferenceSession(str(int8_path), providers=["CPUExecutionProvider"])

    en_text = "I have blond [MASK], blue eyes"
    hair = _score_word(session, tokenizer, en_text, "hair")
    her = _score_word(session, tokenizer, en_text, "her")
    print(f"EN probe logP(hair)={hair:.3f} logP(her)={her:.3f}")
    assert hair > her, "English sanity probe expected hair to score above her"

    ro_text = "merg la [MASK] pentru lumină"
    biserica = _score_word(session, tokenizer, ro_text, "biserică")
    biserin = _score_word(session, tokenizer, ro_text, "biserin")
    print(f"RO probe: logP(biserică)={biserica:.3f} logP(biserin)={biserin:.3f}")
    assert biserica > biserin, "Romanian sanity probe expected biserică to score above biserin"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-id", default=DEFAULT_MODEL_ID)
    parser.add_argument("--output-dir", type=Path, default=Path("models/reranker"))
    parser.add_argument("--opset", type=int, default=17, choices=(17, 18))
    parser.add_argument(
        "--skip-probe", action="store_true", help="skip the EN/RO sanity probe"
    )
    args = parser.parse_args(argv)

    export(args.model_id, args.output_dir, opset=args.opset, run_probe=not args.skip_probe)


if __name__ == "__main__":
    main()
