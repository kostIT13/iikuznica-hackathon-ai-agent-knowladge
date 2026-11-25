"""Assert the public API behavior at one boundary of a demo failure drill."""

import argparse
import os
import sys
from uuid import uuid4

import httpx

from scripts.evaluate_demo import read_chat, require

DATE = "2026-11-15"
REVIEW_VERSION = "agency-review-2026-01"
SEMANTIC_QUESTION = "Кому поручено согласовать проект договора?"
EXPECTED_STATES = {
    "warming": (503, "ok", "warming_up"),
    "qdrant-down": (503, "unavailable", "ready"),
    "llm-fallback": (200, "ok", "ready"),
}


def check(base_url: str, phase: str) -> None:
    code = os.environ.get("DEMO_EMPLOYEE_CODE")
    require(code, "DEMO_EMPLOYEE_CODE is required")
    with httpx.Client(base_url=base_url, timeout=12) as client:
        require(client.get("/health/live").status_code == 200, "API liveness")
        readiness = client.get("/health/ready")
        status, qdrant, embeddings = EXPECTED_STATES[phase]
        require(
            readiness.status_code == status
            and readiness.json()["postgres"] == "ok"
            and readiness.json()["qdrant"] == qdrant
            and readiness.json()["embeddings"] == embeddings,
            "unexpected dependency status",
        )
        session = client.post("/api/v1/demo/session", json={"code": code})
        require(
            session.is_success and session.json()["profile"] == "employee", "demo login"
        )
        exact = (
            client.get("/api/v1/search", params={"q": "Р-18 пункт 2.3", "as_of": DATE})
            .raise_for_status()
            .json()
        )
        require(
            exact["mode"] == ("hybrid" if phase == "llm-fallback" else "exact")
            and any(
                citation["version_id"] == REVIEW_VERSION
                for citation in exact["citations"]
            ),
            "expected review citation is missing",
        )
        if phase in {"warming", "qdrant-down"}:
            semantic = client.get(
                "/api/v1/search",
                params={
                    "q": SEMANTIC_QUESTION,
                    "as_of": DATE,
                },
            )
            require(
                semantic.status_code == 503, "semantic query should report an outage"
            )
            edition, _, _, _ = read_chat(
                client, {"question": "Какая редакция Р-12 действует?", "as_of": DATE}
            )
            require(
                edition["status"] == "search_only"
                and any(
                    item["version_id"] == "agency-policy-2026-02"
                    for item in edition["citations"]
                ),
                "current edition should remain available",
            )
            semantic_chat = client.post(
                "/api/v1/chat/stream",
                json={
                    "text": SEMANTIC_QUESTION,
                    "client_message_id": str(uuid4()),
                    "as_of": DATE,
                },
            )
            require(
                semantic_chat.status_code == 503
                and semantic_chat.json()["error"]["code"] == "SERVICE_UNAVAILABLE",
                "chat should report an outage for semantic questions",
            )
            return
        result, stages, _, _ = read_chat(
            client,
            {"question": "Кто ответственный за этап проверки по Р-18?", "as_of": DATE},
        )
        require(
            "generating" in stages
            and result["status"] == "search_only"
            and result["generation_mode"] == "none"
            and any(
                citation["version_id"] == REVIEW_VERSION
                and citation["locator"].get("section") == "2.3"
                for citation in result["citations"]
            ),
            "expected citation fallback after generation",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=EXPECTED_STATES)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    try:
        check(args.base_url, args.phase)
    except ValueError as error:
        print(f"{args.phase}: {error}", file=sys.stderr)
        return 1
    except (httpx.HTTPError, KeyError, TypeError) as error:
        print(f"{args.phase}: {type(error).__name__}", file=sys.stderr)
        return 1
    print(f"{args.phase}: passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
