import logging
from threading import Lock, Thread
from typing import Literal

from ai_kuznica.retrieval.domain.models import Embedding, EmbeddingUnavailable
from ai_kuznica.retrieval.ports.encoder import Encoder

WarmupStatus = Literal["warming_up", "ready", "unavailable"]
logger = logging.getLogger(__name__)


class StartupEncoder:
    def __init__(self, encoder: Encoder) -> None:
        self._encoder = encoder
        self._status: WarmupStatus = "warming_up"
        self._worker: Thread | None = None
        self._lock = Lock()

    @property
    def status(self) -> WarmupStatus:
        with self._lock:
            return self._status

    def start(self) -> None:
        with self._lock:
            if self._worker is not None:
                return
            self._worker = Thread(
                target=self._warm_up, name="bge-m3-warmup", daemon=True
            )
            self._worker.start()

    def encode(self, texts: list[str]) -> list[Embedding]:
        if self.status != "ready":
            raise EmbeddingUnavailable("BGE-M3 warmup has not succeeded")
        return self._encoder.encode(texts)

    def _warm_up(self) -> None:
        try:
            (probe,) = self._encoder.encode(["Проверка поиска по документам"])
            if not probe.dense or not probe.sparse:
                raise EmbeddingUnavailable("Missing dense or sparse probe vector")
        except Exception as error:
            logger.error("BGE-M3 warmup failed (%s)", type(error).__name__)
            status: WarmupStatus = "unavailable"
        else:
            status = "ready"
        with self._lock:
            self._status = status
