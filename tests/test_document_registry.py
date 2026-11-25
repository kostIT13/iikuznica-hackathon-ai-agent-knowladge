import asyncio
import os
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, update

from ai_kuznica.access.adapters.postgres.schema import sessions
from ai_kuznica.bootstrap import create_app
from ai_kuznica.config import Settings
from ai_kuznica.documents.adapters.filesystem.sources import markdown_fingerprint
from ai_kuznica.documents.adapters.postgres.schema import (
    chunks,
    document_acl,
    document_versions,
    documents,
)


def test_document_registry_checks_session_publication_and_grants(tmp_path) -> None:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is needed for the PostgreSQL integration test")

    source = tmp_path / "regulation.md"
    source.write_text("Пункт из демо-документа.", encoding="utf-8")
    chunk_id = uuid4()
    document_id = f"test-{chunk_id.hex}"
    version_id = f"{document_id}-01"
    citation_path = f"/api/v1/citations/{chunk_id}"
    source_path = f"/api/v1/documents/{document_id}/versions/{version_id}/file"
    history_path = f"/api/v1/documents/{document_id}/versions"
    engine = create_engine(database_url)
    settings = Settings(
        database_url=database_url,
        document_files_root=tmp_path,
        demo_employee_code="test-employee",
        demo_specialist_code="test-specialist",
    )
    session_tokens: list[str] = []
    with engine.begin() as connection:
        connection.execute(
            documents.insert().values(
                id=document_id, title="Тестовый регламент", number="Р-01"
            )
        )
        connection.execute(
            document_versions.insert().values(
                id=version_id,
                document_id=document_id,
                effective_from=date(2020, 1, 1),
                effective_to=date(2020, 2, 1),
                source_path=source.name,
                source_sha256=markdown_fingerprint(source.read_bytes()),
                published=False,
            )
        )
        connection.execute(
            document_acl.insert().values(document_id=document_id, profile="specialist")
        )
        connection.execute(
            chunks.insert().values(
                id=chunk_id,
                version_id=version_id,
                position=0,
                section="3.1",
                excerpt=source.read_text(encoding="utf-8"),
            )
        )

    async def verify() -> None:
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with (
                httpx.AsyncClient(
                    transport=transport, base_url="http://test"
                ) as employee,
                httpx.AsyncClient(
                    transport=transport, base_url="http://test"
                ) as specialist,
            ):
                unauthenticated = await employee.get(
                    citation_path, headers={"X-Profile": "specialist"}
                )
                assert unauthenticated.status_code == 401
                assert unauthenticated.json()["error"]["code"] == "AUTH_REQUIRED"
                bad_request = await employee.post(
                    "/api/v1/demo/session",
                    json={"code": "test-employee", "profile": "specialist"},
                )
                assert bad_request.status_code == 422
                assert bad_request.json()["error"]["code"] == "INVALID_REQUEST"

                for client, profile in (
                    (employee, "employee"),
                    (specialist, "specialist"),
                ):
                    login = await client.post(
                        "/api/v1/demo/session", json={"code": f"test-{profile}"}
                    )
                    assert login.status_code == 200
                    assert login.json() == {"profile": profile}
                    assert "httponly" in login.headers["set-cookie"].lower()
                    session_tokens.append(client.cookies["kuznica_session"])

                pending = await specialist.get(citation_path)
                assert pending.status_code == 404
                assert (await specialist.get(history_path)).status_code == 404
                with engine.begin() as connection:
                    connection.execute(
                        update(document_versions)
                        .where(document_versions.c.id == version_id)
                        .values(published=True)
                    )

                restricted = await employee.get(citation_path)
                missing = await employee.get(f"/api/v1/citations/{uuid4()}")
                assert restricted.status_code == missing.status_code == 404
                assert restricted.json() == missing.json() == pending.json()
                assert (await employee.get(source_path)).status_code == 404
                denied_history = await employee.get(history_path)
                missing_history = await employee.get(
                    "/api/v1/documents/missing/versions"
                )
                assert denied_history.status_code == missing_history.status_code == 404
                assert denied_history.json() == missing_history.json()

                history = await specialist.get(history_path, params={"section": "3.1"})
                assert history.headers["cache-control"] == "no-store"
                assert history.json() == [
                    {
                        "version_id": version_id,
                        "version_status": "archived",
                        "effective_from": "2020-01-01",
                        "effective_to": "2020-02-01",
                        "preview_chunk_id": str(chunk_id),
                        "source_url": source_path,
                        "media_type": "text/plain",
                    }
                ]

                citation = await specialist.get(citation_path)
                assert citation.status_code == 200
                assert citation.headers["cache-control"] == "no-store"
                assert citation.json() == {
                    "chunk_id": str(chunk_id),
                    "version_id": version_id,
                    "document_title": "Тестовый регламент",
                    "document_number": "Р-01",
                    "version_status": "archived",
                    "effective_from": "2020-01-01",
                    "effective_to": "2020-02-01",
                    "locator": {"kind": "section", "section": "3.1"},
                    "excerpt": source.read_text(encoding="utf-8"),
                    "source_url": source_path,
                }
                original = await specialist.get(source_path)
                assert original.status_code == 200
                assert original.text == citation.json()["excerpt"]
                source.write_text("Другая редакция.", encoding="utf-8")
                assert (await specialist.get(source_path)).status_code == 404
                assert (await specialist.get(citation_path)).json() == citation.json()
                assert (
                    await specialist.get(source_path.replace(document_id, "wrong", 1))
                ).status_code == 404

                with engine.begin() as connection:
                    connection.execute(
                        delete(document_acl).where(
                            document_acl.c.document_id == document_id
                        )
                    )
                assert (await specialist.get(citation_path)).status_code == 404
                assert (await specialist.get(source_path)).status_code == 404
                assert (await specialist.get(history_path)).status_code == 404

                with engine.begin() as connection:
                    token = sha256(session_tokens[-1].encode()).hexdigest()
                    connection.execute(
                        update(sessions)
                        .where(sessions.c.token_hash == token)
                        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
                    )
                assert (await specialist.get(citation_path)).status_code == 401

    try:
        asyncio.run(verify())
    finally:
        with engine.begin() as connection:
            connection.execute(delete(documents).where(documents.c.id == document_id))
            for token in session_tokens:
                connection.execute(
                    delete(sessions).where(
                        sessions.c.token_hash == sha256(token.encode()).hexdigest()
                    )
                )
        engine.dispose()


def test_conflict_report_excludes_contiguous_and_unauthorized_editions() -> None:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is needed for the PostgreSQL integration test")

    engine = create_engine(database_url)
    prefix = f"report-{uuid4().hex}"
    public, private, contiguous = [
        prefix + suffix for suffix in ("-public", "-private", "-contiguous")
    ]
    start, middle, end = date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)
    intervals = [
        (public, "a", start, end, True),
        (public, "b", middle, None, True),
        (public, "unpublished", start, None, False),
        (private, "a", start, None, True),
        (private, "b", middle, None, True),
        (contiguous, "a", start, middle, True),
        (contiguous, "b", middle, None, True),
    ]
    settings = Settings(
        database_url=database_url,
        demo_employee_code="conflict-employee",
        demo_specialist_code="conflict-specialist",
    )
    path = "/api/v1/documents/edition-conflicts"
    tokens = []
    try:
        with engine.begin() as connection:
            connection.execute(
                documents.insert(),
                [{"id": key, "title": key} for key in (public, private, contiguous)],
            )
            connection.execute(
                document_versions.insert(),
                [
                    {
                        "id": f"{key}-{suffix}",
                        "document_id": key,
                        "effective_from": begin,
                        "effective_to": finish,
                        "published": published,
                        "source_path": "test.md",
                    }
                    for key, suffix, begin, finish, published in intervals
                ],
            )
            connection.execute(
                document_acl.insert(),
                [
                    {"document_id": public, "profile": "employee"},
                    {"document_id": public, "profile": "specialist"},
                    {"document_id": private, "profile": "specialist"},
                    {"document_id": contiguous, "profile": "employee"},
                ],
            )
            connection.execute(
                chunks.insert(),
                [
                    {
                        "id": uuid4(),
                        "version_id": public + suffix,
                        "position": 0,
                        "section": "2.1",
                        "page": None,
                        "excerpt": "Проверяемый пункт",
                    }
                    for suffix in ("-a", "-b")
                ],
            )

        with TestClient(create_app(settings)) as client:
            assert client.get(path).status_code == 401
            for role in ("employee", "specialist"):
                assert client.post(
                    "/api/v1/demo/session", json={"code": f"conflict-{role}"}
                ).is_success
                tokens.append(client.cookies["kuznica_session"])
                response = client.get(path, params={"limit": 1})
                assert response.status_code == 200
                assert response.headers["cache-control"] == "no-store"
                report = response.json()
                assert report["has_more"] is (role == "specialist")
                if role == "employee":
                    (item,) = report["conflicts"]
                    assert item["document_id"] == public
                    assert (item["overlap_from"], item["overlap_to"]) == (
                        "2026-11-01",
                        "2026-12-01",
                    )
                    assert [edition["version_id"] for edition in item["versions"]] == [
                        public + "-a",
                        public + "-b",
                    ]
                    assert item["versions"][0]["preview"] == {
                        "locator": {"kind": "section", "section": "2.1"},
                        "excerpt": "Проверяемый пункт",
                    }
                else:
                    next_page = client.get(
                        path, params={"offset": 1, "limit": 1}
                    ).json()
                    assert next_page["has_more"] is False
                    assert next_page["conflicts"][0]["document_id"] == public
                    (hidden,) = report["conflicts"]
                    assert (
                        hidden["document_id"] == private
                        and hidden["overlap_to"] is None
                    )
                    assert hidden["versions"][0]["preview"] is None
            with engine.begin() as connection:
                connection.execute(
                    delete(document_acl).where(document_acl.c.document_id == private)
                )
            assert [
                item["document_id"] for item in client.get(path).json()["conflicts"]
            ] == [public]
    finally:
        with engine.begin() as connection:
            connection.execute(
                delete(documents).where(
                    documents.c.id.in_((public, private, contiguous))
                )
            )
            connection.execute(
                delete(sessions).where(
                    sessions.c.token_hash.in_(
                        [sha256(token.encode()).hexdigest() for token in tokens]
                    )
                )
            )
        engine.dispose()
