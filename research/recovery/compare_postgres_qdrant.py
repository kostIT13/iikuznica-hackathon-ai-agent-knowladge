"""Compare PostgreSQL chunk IDs with Qdrant payload IDs without printing content."""

from __future__ import annotations

import argparse
import json
import os

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", action="append", required=True)
    args = parser.parse_args()
    qdrant_url = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
    comparisons = []
    for database in args.database:
        database_url = URL.create(
            "postgresql+psycopg",
            username="kuznica",
            password=os.getenv("POSTGRES_PASSWORD") or "kuznica",
            host="127.0.0.1",
            port=5432,
            database=database,
        )
        engine = create_engine(database_url)
        try:
            with engine.connect() as connection:
                rows = connection.execute(
                    text("SELECT id::text, version_id::text FROM chunks ORDER BY id")
                ).all()
            database_points = {row[0]: row[1] for row in rows}
            comparisons.append(
                {
                    "database": database,
                    "database_chunk_count": len(database_points),
                    "database_version_count": len(
                        {value for value in database_points.values()}
                    ),
                    "collections": compare_collections(qdrant_url, database_points),
                }
            )
        finally:
            engine.dispose()
    print(
        json.dumps(
            {"database_comparisons": comparisons},
            indent=2,
        )
    )
    return 0


def compare_collections(url: str, database_points: dict[str, str]) -> list[dict]:
    results = []
    with httpx.Client(base_url=url.rstrip("/"), timeout=20, trust_env=False) as client:
        response = client.get("/collections")
        response.raise_for_status()
        for entry in response.json()["result"]["collections"]:
            collection = entry["name"]
            points = {}
            offset = None
            while True:
                body = {"limit": 256, "with_payload": True, "with_vector": False}
                if offset is not None:
                    body["offset"] = offset
                page = client.post(
                    f"/collections/{collection}/points/scroll", json=body
                )
                page.raise_for_status()
                result = page.json()["result"]
                points.update(
                    {
                        str(item["id"]): item.get("payload", {}).get("version_id")
                        for item in result["points"]
                    }
                )
                offset = result.get("next_page_offset")
                if offset is None:
                    break
            intersection = set(database_points) & set(points)
            results.append(
                {
                    "collection": collection,
                    "point_count": len(points),
                    "id_intersection": len(intersection),
                    "version_payload_matches": sum(
                        database_points[key] == points[key] for key in intersection
                    ),
                    "postgres_only": len(set(database_points) - set(points)),
                    "qdrant_only": len(set(points) - set(database_points)),
                }
            )
    return results


if __name__ == "__main__":
    raise SystemExit(main())
