from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Protocol

BGE_MODEL = "BAAI/bge-m3"
BGE_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
BGE_FILES = (
    "config.json",
    "tokenizer*.json",
    "special_tokens_map.json",
    "sentencepiece.bpe.model",
    "pytorch_model.bin",
    "sparse_linear.pt",
    "colbert_linear.pt",
)


class EmbeddingUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Embedding:
    dense: list[float]
    sparse: dict[int, float]


class Encoder(Protocol):
    def encode(self, texts: list[str]) -> list[Embedding]: ...


class BgeM3Encoder:
    def __init__(self, model_id: str) -> None:
        self._model_id = model_id
        self._model = None
        self._lock = Lock()

    def encode(self, texts: list[str]) -> list[Embedding]:
        try:
            with self._lock:
                if self._model is None:
                    from FlagEmbedding import BGEM3FlagModel

                    model_path = self._model_id
                    if model_path == BGE_MODEL:
                        from huggingface_hub import snapshot_download

                        model_path = snapshot_download(
                            BGE_MODEL, revision=BGE_REVISION, allow_patterns=BGE_FILES
                        )
                    path = Path(model_path)
                    if not all(
                        (path / name).is_file()
                        for name in ("sparse_linear.pt", "colbert_linear.pt")
                    ):
                        raise EmbeddingUnavailable(
                            "The local BGE-M3 weights are incomplete"
                        )
                    self._model = BGEM3FlagModel(
                        model_path, devices="cpu", use_fp16=False
                    )
                output = self._model.encode(
                    texts,
                    batch_size=8,
                    max_length=2048,
                    return_dense=True,
                    return_sparse=True,
                    return_colbert_vecs=False,
                )
        except (ImportError, OSError, RuntimeError) as error:
            raise EmbeddingUnavailable("BGE-M3 is unavailable") from error
        return [
            Embedding(
                dense.tolist(),
                {int(index): float(weight) for index, weight in sparse.items()},
            )
            for dense, sparse in zip(
                output["dense_vecs"], output["lexical_weights"], strict=True
            )
        ]
