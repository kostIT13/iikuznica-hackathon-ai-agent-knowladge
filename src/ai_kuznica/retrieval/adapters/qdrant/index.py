from hashlib import sha256
from uuid import UUID

import httpx

from ai_kuznica.retrieval.domain.models import Embedding


def _sparse(embedding: Embedding) -> dict:
    return {
        "indices": list(embedding.sparse),
        "values": list(embedding.sparse.values()),
    }


class QdrantIndex:
    def __init__(self, url: str, model_id: str) -> None:
        namespace = sha256(model_id.encode()).hexdigest()[:16]
        self._url = f"{url.rstrip('/')}/collections/kuznica-bge-v1-{namespace}"

    def upsert(self, entries: list[tuple[UUID, str, Embedding]]) -> None:
        if not entries:
            return
        with httpx.Client(timeout=15) as client:
            existing = client.get(self._url)
            if existing.status_code == 404:
                client.put(
                    self._url,
                    json={
                        "vectors": {
                            "dense": {
                                "size": len(entries[0][2].dense),
                                "distance": "Cosine",
                            }
                        },
                        "sparse_vectors": {"sparse": {}},
                    },
                ).raise_for_status()
            else:
                existing.raise_for_status()
            points = []
            for chunk_id, version_id, embedding in entries:
                vector = {"dense": embedding.dense}
                if embedding.sparse:
                    vector["sparse"] = _sparse(embedding)
                points.append(
                    {
                        "id": str(chunk_id),
                        "vector": vector,
                        "payload": {"version_id": version_id},
                    }
                )
            client.put(
                f"{self._url}/points", params={"wait": "true"}, json={"points": points}
            ).raise_for_status()

    def delete(self, chunk_ids: list[UUID]) -> None:
        if not chunk_ids:
            return
        response = httpx.post(
            f"{self._url}/points/delete",
            params={"wait": "true"},
            json={"points": [str(chunk_id) for chunk_id in chunk_ids]},
            timeout=15,
        )
        if response.status_code != 404:
            response.raise_for_status()

    def query(
        self, embedding: Embedding, versions: list[str], limit: int
    ) -> list[UUID]:
        if not versions:
            return []
        restriction = {"must": [{"key": "version_id", "match": {"any": versions}}]}
        vectors = {"dense": embedding.dense}
        if embedding.sparse:
            vectors["sparse"] = _sparse(embedding)
        response = httpx.post(
            f"{self._url}/points/query",
            json={
                "prefetch": [
                    {"using": name, "query": vector, "filter": restriction, "limit": 25}
                    for name, vector in vectors.items()
                ],
                "query": {"fusion": "rrf"},
                "filter": restriction,
                "limit": limit,
            },
            timeout=5,
        )
        response.raise_for_status()
        return [UUID(point["id"]) for point in response.json()["result"]["points"]]

    def query_channel(
        self,
        embedding: Embedding,
        versions: list[str],
        limit: int,
        channel: str,
    ) -> list[UUID]:
        if channel not in ("dense", "sparse"):
            raise ValueError("channel must be 'dense' or 'sparse'")
        if not versions:
            return []
        query = embedding.dense if channel == "dense" else _sparse(embedding)
        response = httpx.post(
            f"{self._url}/points/query",
            json={
                "query": query,
                "using": channel,
                "filter": {"must": [{"key": "version_id", "match": {"any": versions}}]},
                "limit": limit,
            },
            timeout=5,
        )
        response.raise_for_status()
        return [UUID(point["id"]) for point in response.json()["result"]["points"]]
