"""Embedding module: hashing fallback, model discovery/install, and the E5 ONNX code path
exercised with a tiny synthetic ONNX graph (the real weights are not needed)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from dtu02405 import offline
from dtu02405.search import embedding as emb
from dtu02405.search.embedding import (
    MODEL_NAME, E5OnnxEmbedder, Embedder, HashingEmbedder, fetch_model, find_model_dir,
    import_model, load_embedder, verify_model,
)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.delenv(emb.MODEL_DIR_ENV, raising=False)
    monkeypatch.setenv("DTU02405_DATA", str(tmp_path / "default-data"))
    emb._cache.clear()
    yield
    emb._cache.clear()


def _fake_model_files(d: Path) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "model.onnx").write_bytes(b"fake onnx")
    (d / "tokenizer.json").write_text("{}")
    return d


# ---------------------------------------------------------------- hashing


def test_hashing_shapes_norm_determinism():
    h = HashingEmbedder()
    assert isinstance(h, Embedder)
    assert h.model_id == "hashing-ngram-v1" and h.dim == 512
    texts = ["Sandsynligheden for at finde en siddeplads", "Ventetiden er eksponentialfordelt", ""]
    a = h.embed_passages(texts)
    assert a.shape == (3, 512) and a.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(a[:2], axis=1), 1.0, rtol=1e-5)
    assert np.all(a[2] == 0)
    np.testing.assert_array_equal(a, HashingEmbedder().embed_passages(texts))
    np.testing.assert_array_equal(h.embed_queries(texts[:1]), a[:1])
    assert h.embed_queries([]).shape == (0, 512)


def test_hashing_similar_danish_closer_than_unrelated():
    h = HashingEmbedder()
    q, sim, other = h.embed_passages([
        "Hvad er sandsynligheden for at finde en siddeplads i toget?",
        "Find sandsynligheden for at pendleren finder en siddeplads.",
        "Ventetiden er eksponentialfordelt med rate 2; find variansen.",
    ])
    assert q @ sim > q @ other + 0.1


def test_hashing_accent_folding():
    h = HashingEmbedder()
    acc, plain, unrelated = h.embed_passages([
        "sandsynlighed for at få en plads på toget",
        "sandsynlighed for at faa en plads pa toget",
        "variansen af en eksponentialfordelt ventetid",
    ])
    assert acc @ plain > 0.95
    assert acc @ plain > acc @ unrelated + 0.3


# ---------------------------------------------------------------- discovery / verify / install


def test_find_model_dir_none_and_env(monkeypatch, tmp_path):
    assert find_model_dir(tmp_path / "data") is None
    env_dir = _fake_model_files(tmp_path / "usb" / "m")
    monkeypatch.setenv(emb.MODEL_DIR_ENV, str(env_dir))
    assert find_model_dir(tmp_path / "data") == env_dir


def test_find_model_dir_data_dir_and_incomplete(tmp_path):
    d = tmp_path / "data" / "models" / MODEL_NAME
    d.mkdir(parents=True)
    (d / "model.onnx").write_bytes(b"x")
    assert find_model_dir(tmp_path / "data") is None  # tokenizer.json missing
    (d / "tokenizer.json").write_text("{}")
    assert find_model_dir(tmp_path / "data") == d


def test_import_model_writes_manifest_and_verify_detects_mismatch(tmp_path):
    src = _fake_model_files(tmp_path / "usb")
    dest = import_model(src, tmp_path / "data" / "models")
    assert dest == tmp_path / "data" / "models" / MODEL_NAME
    manifest = json.loads((dest / "manifest.json").read_text())
    assert manifest["model_id"] == MODEL_NAME
    assert set(manifest["files"]) == {"model.onnx", "tokenizer.json"}
    assert manifest["files"]["model.onnx"]["bytes"] == len(b"fake onnx")
    assert verify_model(dest)[0]
    (dest / "model.onnx").write_bytes(b"tampered")
    ok, msg = verify_model(dest)
    assert not ok and "mismatch" in msg


def test_import_model_hf_snapshot_layout(tmp_path):
    src = tmp_path / "snap"
    (src / "onnx").mkdir(parents=True)
    (src / "onnx" / "model.onnx").write_bytes(b"m")
    (src / "tokenizer.json").write_text("{}")
    dest = import_model(src, tmp_path / "models")
    assert (dest / "model.onnx").read_bytes() == b"m"
    with pytest.raises(FileNotFoundError):
        import_model(tmp_path / "empty", tmp_path / "models2")


def test_verify_model_missing_files(tmp_path):
    ok, msg = verify_model(tmp_path)
    assert not ok and "missing" in msg


def test_load_embedder_falls_back(tmp_path):
    e = load_embedder(tmp_path / "data")
    assert isinstance(e, HashingEmbedder)
    with pytest.raises(RuntimeError):
        load_embedder(tmp_path / "data", allow_fallback=False)


def test_load_embedder_falls_back_on_broken_model(tmp_path):
    import_model(_fake_model_files(tmp_path / "usb"), tmp_path / "data" / "models")
    assert isinstance(load_embedder(tmp_path / "data"), HashingEmbedder)


def test_fetch_model_refuses_when_offline(tmp_path):
    offline.install()
    try:
        with pytest.raises(RuntimeError, match="offline"):
            fetch_model(tmp_path / "models")
    finally:
        offline.uninstall()
    assert not (tmp_path / "models").exists()


# ---------------------------------------------------------------- E5 code path on a tiny fake model

DIM = 8
VOCAB = ["<pad>", "<unk>", "query", "passage", ":", "sandsynlighed", "for", "at", "fa", "plads",
         "ventetid", "varians", "toget"]


def _build_tiny_model(d: Path, with_token_type: bool) -> np.ndarray:
    onnx = pytest.importorskip("onnx")
    from onnx import TensorProto, helper, numpy_helper
    from tokenizers import Tokenizer, models, pre_tokenizers

    d.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    table = rng.normal(size=(len(VOCAB), DIM)).astype(np.float32)
    inputs = [helper.make_tensor_value_info("input_ids", TensorProto.INT64, ["b", "s"]),
              helper.make_tensor_value_info("attention_mask", TensorProto.INT64, ["b", "s"])]
    nodes = [helper.make_node("Gather", ["table", "input_ids"], ["gathered"], axis=0),
             helper.make_node("Cast", ["attention_mask"], ["mask_f"], to=TensorProto.FLOAT)]
    if with_token_type:
        inputs.append(helper.make_tensor_value_info("token_type_ids", TensorProto.INT64, ["b", "s"]))
        nodes += [helper.make_node("Cast", ["token_type_ids"], ["tt_f"], to=TensorProto.FLOAT),
                  helper.make_node("Unsqueeze", ["tt_f", "axes"], ["tt_3"]),
                  helper.make_node("Add", ["gathered", "tt_3"], ["last_hidden_state"])]
    else:
        nodes.append(helper.make_node("Identity", ["gathered"], ["last_hidden_state"]))
    outputs = [  # decoy output first: the embedder must pick last_hidden_state by name
        helper.make_tensor_value_info("mask_f", TensorProto.FLOAT, ["b", "s"]),
        helper.make_tensor_value_info("last_hidden_state", TensorProto.FLOAT, ["b", "s", DIM]),
    ]
    inits = [numpy_helper.from_array(table, "table"),
             numpy_helper.from_array(np.array([-1], dtype=np.int64), "axes")]
    graph = helper.make_graph(nodes, "tiny", inputs, outputs, initializer=inits)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    onnx.save(model, str(d / "model.onnx"))

    tok = Tokenizer(models.WordLevel({w: i for i, w in enumerate(VOCAB)}, unk_token="<unk>"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    tok.enable_padding(pad_id=0, pad_token="<pad>")
    tok.enable_truncation(max_length=64)
    tok.save(str(d / "tokenizer.json"))
    return table


def _expected(table: np.ndarray, words: list[str]) -> np.ndarray:
    v = table[[VOCAB.index(w) for w in words]].mean(axis=0)
    return v / np.linalg.norm(v)


@pytest.mark.parametrize("with_token_type", [False, True])
def test_e5_onnx_tiny_model(tmp_path, with_token_type):
    d = tmp_path / "m"
    table = _build_tiny_model(d, with_token_type)
    e = E5OnnxEmbedder(d, max_tokens=64, threads=1)
    assert e.dim == DIM and e.model_id == MODEL_NAME
    texts = ["sandsynlighed for at fa plads", "ventetid", "varians toget toget"]
    p = e.embed_passages(texts)
    q = e.embed_queries(texts)
    assert p.shape == (3, DIM) and p.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(p, axis=1), 1.0, rtol=1e-5)
    # mean pooling ignores padding: the short text must equal its unpadded embedding
    np.testing.assert_allclose(p[1], _expected(table, ["passage", ":", "ventetid"]), atol=1e-5)
    np.testing.assert_allclose(q[1], _expected(table, ["query", ":", "ventetid"]), atol=1e-5)
    np.testing.assert_allclose(e.embed_passages(["ventetid"])[0], p[1], atol=1e-6)
    assert e.embed_passages([]).shape == (0, DIM)


def test_e5_truncation_and_batching(tmp_path):
    d = tmp_path / "m"
    table = _build_tiny_model(d, False)
    e = E5OnnxEmbedder(d, max_tokens=3)
    e.batch_size = 2
    out = e.embed_passages(["varians toget ventetid"] * 5)
    np.testing.assert_allclose(out, np.tile(_expected(table, ["passage", ":", "varians"]), (5, 1)), atol=1e-5)


def test_load_embedder_uses_and_caches_e5(tmp_path):
    src = tmp_path / "usb"
    _build_tiny_model(src, False)
    import_model(src, tmp_path / "data" / "models")
    a = load_embedder(tmp_path / "data", allow_fallback=False)
    assert isinstance(a, E5OnnxEmbedder)
    assert load_embedder(tmp_path / "data") is a
