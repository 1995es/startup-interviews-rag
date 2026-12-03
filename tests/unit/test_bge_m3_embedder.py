"""The BGE-M3 adapter against a fake model: request shape and output
mapping, with no model and no network."""

import pytest

from startup_interviews_rag.application.ports.embedding import EmbeddingError
from startup_interviews_rag.domain.indexing import SparseVector
from startup_interviews_rag.infrastructure.embedding.bge_m3_embedder import (
    BgeM3Embedder,
    download_model,
)


class FakeModel:
    """Answers like `BGEM3FlagModel.encode`, with one output for each text."""

    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[list[str], dict]] = []
        self._error = error

    def encode(self, sentences, **kwargs):
        self.calls.append((sentences, kwargs))
        if self._error:
            raise self._error
        return {
            "dense_vecs": [[0.5, 0.25] for _ in sentences],
            "lexical_weights": [{"123": 0.3, "7": 0.1} for _ in sentences],
        }


def make(model: FakeModel | None = None):
    model = model or FakeModel()
    built: list[FakeModel] = []

    def factory():
        built.append(model)
        return model

    return BgeM3Embedder(factory), model, built


def test_lexical_weights_become_a_sparse_vector():
    embedder, _, _ = make()
    [embedding] = embedder.embed(["hola"])
    assert embedding.sparse == SparseVector([123, 7], [0.3, 0.1])


def test_dense_output_becomes_plain_floats():
    embedder, _, _ = make()
    [embedding] = embedder.embed(["hola"])
    assert embedding.dense == [0.5, 0.25]
    assert all(type(x) is float for x in embedding.dense)
    assert embedder.dimension == 1024


def test_no_texts_do_not_build_or_call_the_model():
    embedder, model, built = make()
    assert embedder.embed([]) == []
    assert built == [] and model.calls == []


def test_the_model_is_built_on_the_first_call_only():
    embedder, _, built = make()
    assert built == []
    embedder.embed(["a"])
    embedder.embed(["b", "c"])
    assert len(built) == 1


def test_the_request_asks_for_dense_and_sparse_vectors_only():
    embedder, model, _ = make()
    embedder.embed(["a", "b"])
    [(sentences, kwargs)] = model.calls
    assert sentences == ["a", "b"]
    assert kwargs == {
        "batch_size": 16,
        "max_length": 8192,
        "return_dense": True,
        "return_sparse": True,
        "return_colbert_vecs": False,
    }


def test_dimension_does_not_build_the_model():
    embedder, _, built = make()
    assert embedder.dimension == 1024
    assert built == []


def test_the_download_skips_the_onnx_export_and_the_images():
    calls = []

    def download(repo_id, **kwargs):
        calls.append((repo_id, kwargs))
        return "/cache/bge-m3"

    assert download_model(download) == "/cache/bge-m3"
    assert calls == [("BAAI/bge-m3", {"ignore_patterns": ["onnx/*", "imgs/*"]})]


def test_a_model_error_becomes_an_embedding_error():
    embedder, _, _ = make(FakeModel(RuntimeError("CUDA out of memory")))
    with pytest.raises(EmbeddingError, match="CUDA out of memory"):
        embedder.embed(["a"])


def test_a_model_that_does_not_load_becomes_an_embedding_error():
    def factory():
        raise OSError("no network")

    with pytest.raises(EmbeddingError, match="no network"):
        BgeM3Embedder(factory).embed(["a"])
