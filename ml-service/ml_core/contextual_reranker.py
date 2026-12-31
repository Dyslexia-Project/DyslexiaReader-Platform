"""Local INT8 ONNX masked-LM contextual reranker for spelling candidates.

Scores spelling candidates in context with a quantized masked language model
(``distilbert-base-multilingual-cased``) using only ``onnxruntime``, ``numpy``,
and the standard library. A pure-Python cased WordPiece tokenizer keeps the
reranker dependency-free at runtime; if ``tokenizers`` is installed and a
``tokenizer.json`` is present, the faster Rust tokenizer is used instead.
"""

from __future__ import annotations

import logging
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

logger = logging.getLogger(__name__)

PAD_TOKEN = "[PAD]"
UNK_TOKEN = "[UNK]"
CLS_TOKEN = "[CLS]"
SEP_TOKEN = "[SEP]"
MASK_TOKEN = "[MASK]"

MAX_CANDIDATE_SUBWORDS = 4
MAX_CONTEXT_WORDS = 20

# The PLL-word-l2r tie-breaker only fires when the single-pass scores of the top-2
# finalists are within this margin (a genuine tie); otherwise the single pass is decisive.
_L2R_TIEBREAK_MARGIN = 0.5


@dataclass(slots=True)
class SlotCandidateRequest:
    """One masked slot plus the candidate words competing to fill it."""

    slot_id: int
    left_context: str
    right_context: str
    candidates: list[str]


class ContextualReranker(Protocol):
    """Interface for scoring candidate words at masked slots in context."""

    @property
    def is_loaded(self) -> bool:
        """Return True when real model weights are available."""
        ...

    def score_slots(self, requests: list[SlotCandidateRequest]) -> dict[int, dict[str, float]]:
        """Return mean subword log-probabilities per candidate, keyed by slot id."""
        ...


def _is_punctuation(char: str) -> bool:
    """Treat Unicode punctuation and symbols as standalone tokens (BERT-style)."""
    category = unicodedata.category(char)
    return category.startswith("P") or category.startswith("S")


def _split_on_whitespace(text: str) -> list[str]:
    return text.split()


def _run_split_on_punctuation(token: str) -> list[str]:
    """Split a whitespace token so each punctuation/symbol char stands alone."""
    pieces: list[str] = []
    buffer: list[str] = []
    for char in token:
        if _is_punctuation(char):
            if buffer:
                pieces.append("".join(buffer))
                buffer = []
            pieces.append(char)
        else:
            buffer.append(char)
    if buffer:
        pieces.append("".join(buffer))
    return pieces


class WordPieceTokenizer:
    """Cased WordPiece tokenizer compatible with multilingual BERT vocabularies.

    Case and Romanian accents (``ă â î ș ț``) are preserved: the vocabulary is
    cased, so lowercasing or stripping accents would push words to ``[UNK]``.
    """

    def __init__(self, vocab: dict[str, int]) -> None:
        if not vocab:
            raise ValueError("WordPiece vocabulary must not be empty")
        self.vocab = vocab
        self.ids_to_tokens = {index: token for token, index in vocab.items()}
        for special in (PAD_TOKEN, UNK_TOKEN, CLS_TOKEN, SEP_TOKEN, MASK_TOKEN):
            if special not in vocab:
                raise ValueError(f"vocabulary is missing required special token {special}")
        self.unk_id = vocab[UNK_TOKEN]
        self.pad_id = vocab[PAD_TOKEN]
        self.cls_id = vocab[CLS_TOKEN]
        self.sep_id = vocab[SEP_TOKEN]
        self.mask_id = vocab[MASK_TOKEN]
        self._max_input_chars_per_word = 100

    @classmethod
    def from_vocab_file(cls, vocab_path: str | Path) -> WordPieceTokenizer:
        path = Path(vocab_path)
        vocab: dict[str, int] = {}
        with path.open(encoding="utf-8") as handle:
            for index, line in enumerate(handle):
                token = line.rstrip("\n")
                # A trailing "\r" is stripped but legitimate whitespace tokens are kept.
                if token.endswith("\r"):
                    token = token[:-1]
                vocab[token] = index
        return cls(vocab)

    def _tokenize_to_strings(self, text: str) -> list[str]:
        tokens: list[str] = []
        for whitespace_token in _split_on_whitespace(text):
            for word in _run_split_on_punctuation(whitespace_token):
                tokens.extend(self._wordpiece(word))
        return tokens

    def _wordpiece(self, word: str) -> list[str]:
        """Greedy longest-prefix WordPiece with ``##`` continuation markers."""
        if len(word) > self._max_input_chars_per_word:
            return [UNK_TOKEN]
        sub_tokens: list[str] = []
        start = 0
        length = len(word)
        while start < length:
            end = length
            current: str | None = None
            while start < end:
                piece = word[start:end]
                if start > 0:
                    piece = "##" + piece
                if piece in self.vocab:
                    current = piece
                    break
                end -= 1
            if current is None:
                return [UNK_TOKEN]
            sub_tokens.append(current)
            start = end
        return sub_tokens

    def tokenize(self, text: str) -> list[str]:
        """Return WordPiece string tokens for ``text`` (no special tokens added)."""
        return self._tokenize_to_strings(text)

    def convert_tokens_to_ids(self, tokens: list[str]) -> list[int]:
        return [self.vocab.get(token, self.unk_id) for token in tokens]

    def encode(self, text: str) -> list[int]:
        """Return subword ids for ``text`` without special tokens."""
        return self.convert_tokens_to_ids(self._tokenize_to_strings(text))


class _RustTokenizerAdapter:
    """Wrap ``tokenizers.Tokenizer`` behind the WordPieceTokenizer surface."""

    def __init__(self, tokenizer) -> None:
        self._tokenizer = tokenizer
        vocab = tokenizer.get_vocab()
        self.pad_id = vocab[PAD_TOKEN]
        self.unk_id = vocab[UNK_TOKEN]
        self.cls_id = vocab[CLS_TOKEN]
        self.sep_id = vocab[SEP_TOKEN]
        self.mask_id = vocab[MASK_TOKEN]

    def tokenize(self, text: str) -> list[str]:
        return self._tokenizer.encode(text, add_special_tokens=False).tokens

    def encode(self, text: str) -> list[int]:
        return self._tokenizer.encode(text, add_special_tokens=False).ids


def load_tokenizer(model_dir: Path):
    """Pick the Rust tokenizer when available, else the pure-Python WordPiece.

    Returns an object exposing ``tokenize``, ``encode`` and the special-token
    ids used by the reranker.
    """
    tokenizer_json = model_dir / "tokenizer.json"
    if tokenizer_json.is_file():
        try:
            from tokenizers import Tokenizer

            return _RustTokenizerAdapter(Tokenizer.from_file(str(tokenizer_json)))
        except Exception as exc:  # pragma: no cover - optional fast path
            logger.warning("tokenizer.json fast path unavailable (%s)", type(exc).__name__)
    vocab_file = model_dir / "vocab.txt"
    if vocab_file.is_file():
        return WordPieceTokenizer.from_vocab_file(vocab_file)
    return None


@dataclass(slots=True)
class _MaskedSequence:
    """One ``[CLS] left [MASK]*m right [SEP]`` sequence awaiting a forward pass."""

    slot_id: int
    candidates: list[tuple[str, list[int]]]
    mask_positions: list[int]
    input_ids: list[int]


def _log_softmax(logits: np.ndarray) -> np.ndarray:
    """Numerically stable log-softmax along the last axis."""
    shifted = logits - logits.max(axis=-1, keepdims=True)
    log_sum_exp = np.log(np.exp(shifted).sum(axis=-1, keepdims=True))
    return shifted - log_sum_exp


class OnnxMaskedLmReranker:
    """Score candidates at masked slots with a quantized ONNX masked LM."""

    def __init__(
        self,
        model_dir: str | Path = "models",
        *,
        intra_op_threads: int = 4,
        max_seq_len: int = 96,
        batch_size: int = 4,
    ) -> None:
        self._max_seq_len = max_seq_len
        self._batch_size = batch_size
        self._session = None
        self._tokenizer = None
        self._input_names: tuple[str, ...] = ()
        self._uses_mask_positions = False

        root = Path(model_dir)
        weights_dir = root / "reranker" if (root / "reranker").is_dir() else root
        model_path = next(
            (
                path
                for path in (weights_dir / "model_int8.onnx", weights_dir / "model.onnx")
                if path.is_file()
            ),
            None,
        )
        if model_path is None:
            return

        try:
            tokenizer = load_tokenizer(weights_dir)
            if tokenizer is None:
                return

            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = intra_op_threads
            # Disabling the CPU arena keeps peak RSS low on 8-16 GB machines.
            options.enable_cpu_mem_arena = False
            # The shared vocabulary initializer is already quantized. Prepacking it
            # for MatMul creates a second resident copy beside the embedding table.
            options.add_session_config_entry("session.disable_prepacking", "1")
            session = ort.InferenceSession(
                str(model_path),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            input_names = tuple(node.name for node in session.get_inputs())
            if "input_ids" not in input_names or set(input_names) - {
                "input_ids", "attention_mask", "mask_positions"
            }:
                raise ValueError("unsupported reranker input signature")
        except Exception as exc:
            logger.warning("reranker load failed (%s)", type(exc).__name__)
            return

        self._session = session
        self._tokenizer = tokenizer
        self._input_names = input_names
        self._uses_mask_positions = "mask_positions" in input_names

    @property
    def is_loaded(self) -> bool:
        return self._session is not None

    def _trim_context(self, text: str, *, keep_right: bool) -> list[int]:
        """Tokenize context, keeping the words nearest the masked slot."""
        words = text.split()
        if len(words) > MAX_CONTEXT_WORDS:
            words = words[-MAX_CONTEXT_WORDS:] if keep_right else words[:MAX_CONTEXT_WORDS]
        return self._tokenizer.encode(" ".join(words)) if words else []

    def _group_candidates(
        self, candidates: list[str]
    ) -> dict[int, list[tuple[str, list[int]]]]:
        """Tokenize scoreable candidates for one slot into subword id groups."""
        groups: dict[int, list[tuple[str, list[int]]]] = defaultdict(list)
        for candidate in candidates:
            stripped = candidate.strip()
            if not stripped:
                continue
            subword_ids = self._tokenizer.encode(stripped)
            mask_count = len(subword_ids)
            if mask_count == 0 or mask_count > MAX_CANDIDATE_SUBWORDS:
                continue
            if all(token_id == self._tokenizer.unk_id for token_id in subword_ids):
                continue
            groups[mask_count].append((candidate, subword_ids))
        return groups

    def score_slots(self, requests: list[SlotCandidateRequest]) -> dict[int, dict[str, float]]:
        if self._session is None or not requests:
            return {}

        results: dict[int, dict[str, float]] = {request.slot_id: {} for request in requests}
        sequences: list[_MaskedSequence] = []
        for request in requests:
            left_ids = self._trim_context(request.left_context, keep_right=True)
            right_ids = self._trim_context(request.right_context, keep_right=False)
            # One model row per slot and subword count. All candidates in the group
            # share the same masked input and probability distribution.
            for mask_count, group in self._group_candidates(request.candidates).items():
                body = (
                    [self._tokenizer.cls_id]
                    + left_ids
                    + [self._tokenizer.mask_id] * mask_count
                    + right_ids
                    + [self._tokenizer.sep_id]
                )
                if len(body) > self._max_seq_len:
                    body, mask_positions = self._truncate_around_mask(
                        left_ids, right_ids, mask_count
                    )
                else:
                    first_mask = 1 + len(left_ids)
                    mask_positions = list(range(first_mask, first_mask + mask_count))
                sequences.append(
                    _MaskedSequence(
                        slot_id=request.slot_id,
                        candidates=group,
                        mask_positions=mask_positions,
                        input_ids=body,
                    )
                )

        # Bucket similar sequence lengths together to reduce padding in the encoder.
        sequences.sort(key=lambda sequence: len(sequence.input_ids))
        for start in range(0, len(sequences), self._batch_size):
            batch = sequences[start : start + self._batch_size]
            self._run_batch(batch, results)

        # Lightweight PLL-word-l2r tie-breaker. The single-pass score averages marginal
        # masked log-probs, which systematically favours candidates that split into fewer
        # subwords. To correct this WITHOUT the 3x-8x blow-up of running l2r for every
        # candidate, only the top-2 finalists of each slot are re-scored, and only when
        # they differ in subword count (so a 1-subword word and a 3-subword word compete
        # fairly). This touches at most two candidates per slot.
        self._apply_l2r_tiebreak(requests, results)
        return results

    def _apply_l2r_tiebreak(
        self, requests: list[SlotCandidateRequest], results: dict[int, dict[str, float]]
    ) -> None:
        request_by_slot = {request.slot_id: request for request in requests}
        for slot_id, scores in results.items():
            if len(scores) < 2:
                continue
            ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
            (top_word, top_score), (second_word, second_score) = ranked[0], ranked[1]
            # Only a genuine tie needs breaking: skip when the finalists are already well
            # separated (the single-pass score is decisive). This also keeps the tie-break
            # from firing on clearly-ranked slots and inflating the forward-pass count.
            if top_score - second_score > _L2R_TIEBREAK_MARGIN:
                continue
            request = request_by_slot.get(slot_id)
            if request is None:
                continue
            subwords = self._subwords_for(request.candidates)
            top_ids = subwords.get(top_word)
            second_ids = subwords.get(second_word)
            if top_ids is None or second_ids is None:
                continue
            # Only break the tie when the two finalists differ in subword count.
            if len(top_ids) == len(second_ids):
                continue
            left_ids = self._trim_context(request.left_context, keep_right=True)
            right_ids = self._trim_context(request.right_context, keep_right=False)
            for word, ids in ((top_word, top_ids), (second_word, second_ids)):
                l2r = self._pll_word_l2r(left_ids, right_ids, ids)
                if l2r is not None:
                    scores[word] = l2r

    def _subwords_for(self, candidates: list[str]) -> dict[str, list[int]]:
        """Map each scoreable candidate to its subword ids (same filter as scoring)."""
        mapping: dict[str, list[int]] = {}
        for mask_count, group in self._group_candidates(candidates).items():
            for candidate, subword_ids in group:
                mapping[candidate] = subword_ids
            _ = mask_count
        return mapping

    def _pll_word_l2r(
        self, left_ids: list[int], right_ids: list[int], subword_ids: list[int]
    ) -> float | None:
        """Left-to-right pseudo-log-likelihood for one candidate word.

        Reveals the candidate's subwords one at a time from the left: subword ``i`` is
        scored with subwords ``0..i-1`` filled in and ``i..k-1`` still masked, then its
        gold id is placed before scoring the next. The returned value is the mean per-
        subword log-prob, directly comparable to the single-pass score. Uses ``k`` forward
        passes for a ``k``-subword word; called only for the two finalists of a tie slot.
        """
        k = len(subword_ids)
        if k == 0:
            return None
        total = 0.0
        for i in range(k):
            revealed = subword_ids[:i]
            masked = [self._tokenizer.mask_id] * (k - i)
            body = (
                [self._tokenizer.cls_id]
                + left_ids
                + revealed
                + masked
                + right_ids
                + [self._tokenizer.sep_id]
            )
            if len(body) > self._max_seq_len:
                body, positions = self._truncate_around_mask(
                    left_ids + revealed, right_ids, k - i
                )
                target_pos = positions[0]
            else:
                target_pos = 1 + len(left_ids) + i
            logits = self._forward_single(body)
            if logits is None:
                return None
            log_probs = _log_softmax(logits[target_pos])
            total += float(log_probs[subword_ids[i]])
        return total / k

    def _forward_single(self, input_ids: list[int]) -> np.ndarray | None:
        """Run one sequence through the model, returning [seq_len, vocab] logits."""
        length = len(input_ids)
        ids = np.array([input_ids], dtype=np.int64)
        attention = np.ones((1, length), dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": attention}
        if self._uses_mask_positions:
            # mask_positions is a required input; pass every position so the model returns
            # per-position logits (the gathered variant returns len==seq here).
            feeds["mask_positions"] = np.arange(length, dtype=np.int64)[None]
        try:
            logits = self._session.run(
                None, {name: feeds[name] for name in self._input_names}
            )[0]
        except Exception:  # pragma: no cover - defensive; tie-break is best-effort
            return None
        return logits[0]

    def _truncate_around_mask(
        self, left_ids: list[int], right_ids: list[int], mask_count: int
    ) -> tuple[list[int], list[int]]:
        """Shrink context symmetrically so the sequence fits ``max_seq_len``."""
        # Budget excludes [CLS], [SEP], and the mask tokens themselves.
        budget = max(self._max_seq_len - 2 - mask_count, 0)
        left_keep = min(len(left_ids), budget // 2 + budget % 2)
        right_keep = min(len(right_ids), budget - left_keep)
        left_keep = min(len(left_ids), budget - right_keep)
        left = left_ids[len(left_ids) - left_keep :] if left_keep else []
        right = right_ids[:right_keep] if right_keep else []
        body = (
            [self._tokenizer.cls_id]
            + left
            + [self._tokenizer.mask_id] * mask_count
            + right
            + [self._tokenizer.sep_id]
        )
        first_mask = 1 + len(left)
        mask_positions = list(range(first_mask, first_mask + mask_count))
        return body, mask_positions

    def _run_batch(
        self, batch: list[_MaskedSequence], results: dict[int, dict[str, float]]
    ) -> None:
        max_len = max(len(sequence.input_ids) for sequence in batch)
        input_ids = np.full((len(batch), max_len), self._tokenizer.pad_id, dtype=np.int64)
        attention_mask = np.zeros((len(batch), max_len), dtype=np.int64)
        if self._uses_mask_positions:
            max_masks = max(len(sequence.mask_positions) for sequence in batch)
            mask_positions = np.zeros((len(batch), max_masks), dtype=np.int64)
        for row, sequence in enumerate(batch):
            length = len(sequence.input_ids)
            input_ids[row, :length] = sequence.input_ids
            attention_mask[row, :length] = 1
            if self._uses_mask_positions:
                positions = sequence.mask_positions
                # Extra positions are gathered from an actual mask and discarded below.
                mask_positions[row, :] = positions[0]
                mask_positions[row, :len(positions)] = positions

        feeds = {"input_ids": input_ids, "attention_mask": attention_mask}
        if self._uses_mask_positions:
            feeds["mask_positions"] = mask_positions

        logits = self._session.run(None, {name: feeds[name] for name in self._input_names})[0]

        for row, sequence in enumerate(batch):
            positions = sequence.mask_positions
            mask_logits = (
                logits[row, :len(positions), :]
                if self._uses_mask_positions
                else logits[row, positions, :]
            )
            log_probs = _log_softmax(mask_logits)
            slot_scores = results[sequence.slot_id]
            for candidate, subword_ids in sequence.candidates:
                total = sum(float(log_probs[i, token_id]) for i, token_id in enumerate(subword_ids))
                slot_scores[candidate] = total / len(subword_ids)
