import math

import numpy as np
import pytest

from ml_core.contextual_reranker import (
    CLS_TOKEN,
    MASK_TOKEN,
    PAD_TOKEN,
    SEP_TOKEN,
    UNK_TOKEN,
    OnnxMaskedLmReranker,
    SlotCandidateRequest,
    WordPieceTokenizer,
)

# Cased vocabulary exercising English words, Romanian accents, subwords and punctuation.
_VOCAB_TOKENS = [
    PAD_TOKEN,
    UNK_TOKEN,
    CLS_TOKEN,
    SEP_TOKEN,
    MASK_TOKEN,
    "I",
    "have",
    "blond",
    "hair",
    "blue",
    "eyes",
    "Hair",  # distinct cased entry
    ",",
    ".",
    "merg",
    "la",
    "pentru",
    "lumină",
    "biserică",
    "bise",
    "##ric",
    "##ă",
    "##rin",
    "##r",
    "##ică",
    "ă",
    "â",
    "î",
    "ș",
    "ț",
    "play",
    "##ing",
    "##ful",
]


def _write_vocab(tmp_path):
    vocab_path = tmp_path / "vocab.txt"
    vocab_path.write_text("\n".join(_VOCAB_TOKENS) + "\n", encoding="utf-8")
    return vocab_path


@pytest.fixture
def tokenizer(tmp_path):
    return WordPieceTokenizer.from_vocab_file(_write_vocab(tmp_path))


def test_wordpiece_preserves_case(tokenizer):
    # "Hair" and "hair" are distinct cased entries and must not be folded together.
    assert tokenizer.tokenize("hair") == ["hair"]
    assert tokenizer.tokenize("Hair") == ["Hair"]


def test_wordpiece_preserves_romanian_accents(tokenizer):
    # Accented single-char tokens survive untouched (never lowercased or stripped).
    assert tokenizer.tokenize("ă â î ș ț") == ["ă", "â", "î", "ș", "ț"]
    assert tokenizer.tokenize("biserică") == ["biserică"]
    assert tokenizer.tokenize("lumină") == ["lumină"]


def test_wordpiece_greedy_subword_split(tokenizer):
    # "biserin" is out-of-vocab as a whole; greedy longest-prefix yields ## pieces.
    assert tokenizer.tokenize("biserin") == ["bise", "##rin"]
    assert tokenizer.tokenize("playful") == ["play", "##ful"]
    assert tokenizer.tokenize("playing") == ["play", "##ing"]


def test_wordpiece_splits_on_punctuation(tokenizer):
    assert tokenizer.tokenize("hair, blue") == ["hair", ",", "blue"]
    assert tokenizer.tokenize("eyes.") == ["eyes", "."]


def test_wordpiece_unknown_word_maps_to_unk(tokenizer):
    # A character with no vocab coverage falls back to a single [UNK].
    assert tokenizer.tokenize("xyz123") == [UNK_TOKEN]
    assert tokenizer.encode("xyz123") == [tokenizer.unk_id]


def test_wordpiece_encode_roundtrip(tokenizer):
    ids = tokenizer.encode("I have blond hair")
    assert ids == [tokenizer.vocab[t] for t in ("I", "have", "blond", "hair")]


def test_missing_weights_graceful_fallback(tmp_path):
    # No model file and no tokenizer: cleanly unloaded, empty scores.
    reranker = OnnxMaskedLmReranker(tmp_path)
    assert reranker.is_loaded is False
    assert reranker.score_slots([]) == {}
    request = SlotCandidateRequest(0, "left", "right", ["hair", "her"])
    assert reranker.score_slots([request]) == {}


def test_missing_model_with_vocab_still_unloaded(tmp_path):
    # vocab.txt present but no ONNX weights still reports unloaded.
    _write_vocab(tmp_path)
    reranker = OnnxMaskedLmReranker(tmp_path)
    assert reranker.is_loaded is False
    assert reranker.score_slots([SlotCandidateRequest(0, "a", "b", ["hair"])]) == {}


@pytest.mark.parametrize("with_weights", [False, True])
def test_corrupt_vocab_graceful_fallback(tmp_path, with_weights):
    (tmp_path / "vocab.txt").write_text("the\n", encoding="utf-8")
    if with_weights:
        (tmp_path / "model_int8.onnx").touch()
    reranker = OnnxMaskedLmReranker(tmp_path)
    assert reranker.is_loaded is False


def _build_synthetic_mlm(model_path, vocab_size, weight, *, gathered):
    """Export a tiny masked-LM: logits[b, t, :] = weight[input_ids[b, t], :].

    A Gather over a [vocab, vocab] table gives per-token logits that are
    deterministic and depend on the token id, enough to verify batched
    single- and multi-subword scoring and stable ranking.
    """
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    weight_initializer = numpy_helper.from_array(
        weight.astype(np.float32), name="embedding_table"
    )
    input_ids = helper.make_tensor_value_info(
        "input_ids", TensorProto.INT64, ["batch_size", "sequence_length"]
    )
    attention_mask = helper.make_tensor_value_info(
        "attention_mask", TensorProto.INT64, ["batch_size", "sequence_length"]
    )
    inputs = [input_ids, attention_mask]
    nodes = []
    token_input = "input_ids"
    output_axis = "sequence_length"
    if gathered:
        output_axis = "mask_count"
        inputs.append(helper.make_tensor_value_info(
            "mask_positions", TensorProto.INT64, ["batch_size", output_axis]
        ))
        token_input = "masked_token_ids"
        nodes.append(helper.make_node(
            "GatherElements", ["input_ids", "mask_positions"], [token_input], axis=1
        ))
    nodes.append(helper.make_node("Gather", ["embedding_table", token_input], ["logits"], axis=0))
    logits = helper.make_tensor_value_info(
        "logits", TensorProto.FLOAT, ["batch_size", output_axis, vocab_size]
    )
    # attention_mask is declared as an input but unused, matching real MLM signatures.
    identity = helper.make_node("Identity", ["attention_mask"], ["_unused_mask"])
    unused = helper.make_tensor_value_info(
        "_unused_mask", TensorProto.INT64, ["batch_size", "sequence_length"]
    )
    graph = helper.make_graph(
        [*nodes, identity],
        "synthetic_mlm",
        inputs,
        [logits, unused],
        [weight_initializer],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 9
    onnx.checker.check_model(model)
    onnx.save(model, str(model_path))


@pytest.fixture(params=[False, True], ids=["legacy", "gathered"])
def reranker(tmp_path, request):
    _write_vocab(tmp_path)
    vocab_size = len(_VOCAB_TOKENS)
    index = {token: i for i, token in enumerate(_VOCAB_TOKENS)}

    # All mask positions carry the [MASK] id, so one logit row drives every score.
    # Make that row favour specific subword ids to give a deterministic ranking.
    weight = np.full((vocab_size, vocab_size), -8.0, dtype=np.float32)
    mask_row = index[MASK_TOKEN]
    favoured = {
        "hair": 6.0,
        "blue": 5.0,
        "eyes": 2.0,
        "biserică": 6.0,
        "bise": 4.0,
        "##ric": 4.0,
        "##ă": 4.0,
        "##rin": -3.0,
        "play": 3.0,
        "##ing": 3.0,
        "##ful": 1.0,
    }
    for token, value in favoured.items():
        weight[mask_row, index[token]] = value

    _build_synthetic_mlm(tmp_path / "model_int8.onnx", vocab_size, weight, gathered=request.param)
    return OnnxMaskedLmReranker(tmp_path, max_seq_len=32, batch_size=4)


def test_reranker_loads_synthetic_model(reranker):
    assert reranker.is_loaded is True


def test_single_subword_scoring_and_ranking(reranker):
    request = SlotCandidateRequest(
        slot_id=7,
        left_context="I have blond",
        right_context=", blue eyes",
        candidates=["hair", "blue", "eyes"],
    )
    scores = reranker.score_slots([request])

    assert set(scores) == {7}
    assert set(scores[7]) == {"hair", "blue", "eyes"}
    # Finite negative log-probabilities.
    for value in scores[7].values():
        assert math.isfinite(value)
        assert value < 0.0
    # Deterministic ranking follows the favoured logits.
    assert scores[7]["hair"] > scores[7]["blue"] > scores[7]["eyes"]


def test_multi_subword_scoring_m2_and_m3(reranker):
    # "playful" -> play ##ful (m=2); "playing" -> play ##ing (m=2); both scoreable.
    # "biserică" is a single vocab token (m=1); its misspelling splits to m>=2/m=3.
    request = SlotCandidateRequest(
        slot_id=3,
        left_context="merg la",
        right_context="pentru lumină",
        candidates=["biserică", "playful", "playing"],
    )
    scores = reranker.score_slots([request])

    assert set(scores[3]) == {"biserică", "playful", "playing"}
    for value in scores[3].values():
        assert math.isfinite(value)
        assert value < 0.0
    # play (3.0) + ##ing (3.0) averages above play (3.0) + ##ful (1.0).
    assert scores[3]["playing"] > scores[3]["playful"]


def test_multi_subword_m3_candidate(reranker, tokenizer):
    # A candidate that greedily splits into three subwords exercises the m=3 path.
    three_piece = "playfuling"  # -> play ##ful ##ing
    assert tokenizer.tokenize(three_piece) == ["play", "##ful", "##ing"]

    request = SlotCandidateRequest(
        slot_id=1,
        left_context="merg la",
        right_context="pentru",
        candidates=[three_piece, "biserin"],
    )
    scores = reranker.score_slots([request])

    assert three_piece in scores[1]
    # "biserin" -> bise ##rin (m=2), both in vocab, so it is scoreable.
    assert "biserin" in scores[1]
    for value in scores[1].values():
        assert math.isfinite(value)
        assert value < 0.0
    # play (3.0) + ##ful (1.0) + ##ing (3.0) averages above bise + penalised ##rin.
    assert scores[1][three_piece] > scores[1]["biserin"]


def test_unscoreable_candidates_are_skipped(reranker):
    request = SlotCandidateRequest(
        slot_id=2,
        left_context="I have",
        right_context="eyes",
        candidates=["hair", "xyz123", ""],
    )
    scores = reranker.score_slots([request])
    # [UNK]-only ("xyz123") and empty candidates are dropped; "hair" survives.
    assert set(scores[2]) == {"hair"}


def test_l2r_tiebreak_fires_only_for_differing_subword_counts(reranker, monkeypatch):
    # Two finalists within the tie margin that differ in subword count trigger a
    # best-effort l2r re-score (extra single-row passes).
    import ml_core.contextual_reranker as cr

    # Force a huge margin so the top-2 are always treated as tied, and count forward
    # passes to confirm the tie-break runs when the finalists differ in subword count.
    monkeypatch.setattr(cr, "_L2R_TIEBREAK_MARGIN", 1_000.0)
    passes = []
    run = reranker._session.run

    def track(output_names, feeds):
        passes.append(feeds["input_ids"].shape[0])
        return run(output_names, feeds)

    monkeypatch.setattr(reranker._session, "run", track)
    # "biserică" (1 subword) vs "playful" (2 subwords): differing counts -> tie-break.
    request = SlotCandidateRequest(0, "merg la", "pentru lumină", ["biserică", "playful"])
    scores = reranker.score_slots([request])

    assert set(scores[0]) == {"biserică", "playful"}
    for value in scores[0].values():
        assert math.isfinite(value)
    # The initial batched pass plus extra single-row l2r passes ran.
    assert len(passes) > 1


def test_l2r_tiebreak_skipped_for_equal_subword_counts(reranker, monkeypatch):
    import ml_core.contextual_reranker as cr

    monkeypatch.setattr(cr, "_L2R_TIEBREAK_MARGIN", 1_000.0)
    passes = []
    run = reranker._session.run

    def track(output_names, feeds):
        passes.append(feeds["input_ids"].shape[0])
        return run(output_names, feeds)

    monkeypatch.setattr(reranker._session, "run", track)
    # "playful" and "playing" both split into 2 subwords: equal counts -> no tie-break.
    request = SlotCandidateRequest(0, "merg la", "pentru", ["playful", "playing"])
    scores = reranker.score_slots([request])

    assert set(scores[0]) == {"playful", "playing"}
    # Only the single batched scoring pass ran; no extra l2r passes.
    assert len(passes) == 1


def test_batched_scoring_across_multiple_slots(reranker, monkeypatch):
    requests = [
        SlotCandidateRequest(10, "I have blond", "blue eyes", ["hair", "eyes"]),
        SlotCandidateRequest(20, "merg la", "pentru lumină", ["biserică", "playful"]),
        SlotCandidateRequest(30, "I have", "eyes", ["blue"]),
    ]
    observed_rows = []
    run = reranker._session.run

    def track_batch(output_names, feeds):
        observed_rows.append(feeds["input_ids"].shape[0])
        return run(output_names, feeds)

    monkeypatch.setattr(reranker._session, "run", track_batch)
    scores = reranker.score_slots(requests)

    assert set(scores) == {10, 20, 30}
    assert set(scores[10]) == {"hair", "eyes"}
    assert set(scores[20]) == {"biserică", "playful"}
    assert set(scores[30]) == {"blue"}
    # The main scoring pass runs as a single padded batch of all 4 slot/subword rows.
    # (A best-effort l2r tie-break may add extra single-row passes only for genuinely
    # tied finalists that differ in subword count; the first pass is always the batch.)
    assert observed_rows[0] == 4
    # Determinism: identical request yields identical scores.
    repeat = reranker.score_slots(requests)
    assert repeat == scores
