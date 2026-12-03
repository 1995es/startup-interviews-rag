"""`Embedder` with BGE-M3 on the local machine, through FlagEmbedding's
`BGEM3FlagModel` (step 3.1 of docs/indexing.md).

- One pass gives the dense vectors and the lexical weights (the sparse
  vectors). The adapter does not ask for the ColBERT vectors.
- The model loads on the first `embed` call. `dimension` is a constant, so
  a run that embeds nothing does not load the model.
- The first load downloads the model from the Hugging Face Hub (about
  2.3 GB, no token). The download skips the ONNX export and the images,
  which the model does not use. Later loads use the local cache.
- FlagEmbedding picks the device: CUDA, MPS or CPU. `fp16` is used only on
  CUDA.
"""

from collections.abc import Callable
from typing import Any

from startup_interviews_rag.application.ports.embedding import Embedder, EmbeddingError
from startup_interviews_rag.domain.indexing import Embedding, SparseVector

DEFAULT_MODEL = "BAAI/bge-m3"
DIMENSION = 1024

# The model limit: no chunk text is cut.
MAX_LENGTH = 8192
# FlagEmbedding's default (256) puts all the texts of an episode in one
# batch, padded to the longest chunk, and runs a probe pass on that batch.
BATCH_SIZE = 16

# Files of the Hub repository that the model does not use. Without this
# filter, the first download is about 4.6 GB in place of 2.3 GB.
HUB_IGNORE_PATTERNS = ["onnx/*", "imgs/*"]

# What torch, FlagEmbedding and the Hub download raise for a model that does
# not load or does not encode: no network, no disk space, no memory.
LIBRARY_ERRORS = (OSError, RuntimeError, ValueError)


class BgeM3Embedder(Embedder):
    """`model_factory` builds the model on the first `embed` call. The model
    has the `BGEM3FlagModel.encode` interface."""

    def __init__(self, model_factory: Callable[[], Any]) -> None:
        self._factory = model_factory
        self._model: Any = None

    @property
    def dimension(self) -> int:
        return DIMENSION

    def embed(self, texts: list[str]) -> list[Embedding]:
        if not texts:
            return []
        try:
            if self._model is None:
                self._model = self._factory()
            output = self._model.encode(
                texts,
                batch_size=BATCH_SIZE,
                max_length=MAX_LENGTH,
                return_dense=True,
                return_sparse=True,
                return_colbert_vecs=False,
            )
        except LIBRARY_ERRORS as exc:
            raise EmbeddingError(f"{DEFAULT_MODEL}: {type(exc).__name__}: {exc}") from exc
        return [
            Embedding([float(x) for x in dense], sparse_vector(weights))
            for dense, weights in zip(output["dense_vecs"], output["lexical_weights"], strict=True)
        ]


def sparse_vector(lexical_weights: dict[str, float]) -> SparseVector:
    """FlagEmbedding gives the weights by token ID as a string: {"123": 0.3}."""
    return SparseVector(
        indices=[int(token) for token in lexical_weights],
        values=[float(weight) for weight in lexical_weights.values()],
    )


def download_model(download: Callable[..., str] | None = None) -> str:
    """Downloads the model, or finds it in the local cache, and returns its
    folder. `download` replaces `huggingface_hub.snapshot_download` in tests."""
    if download is None:
        from huggingface_hub import snapshot_download as download
    return download(DEFAULT_MODEL, ignore_patterns=HUB_IGNORE_PATTERNS)


def load_model() -> Any:
    """The real model factory. It imports torch and FlagEmbedding."""
    import torch
    from FlagEmbedding import BGEM3FlagModel

    return BGEM3FlagModel(download_model(), use_fp16=torch.cuda.is_available())
