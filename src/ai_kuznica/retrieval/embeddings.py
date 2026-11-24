from dataclasses import dataclass
from threading import Lock
from typing import Protocol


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

                    self._model = BGEM3FlagModel(
                        self._model_id, devices="cpu", use_fp16=False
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
