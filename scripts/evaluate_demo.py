"""Evaluate the synthetic demo against a running API."""

import argparse
import json
import math
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from uuid import uuid4

import httpx

EVALS = Path(__file__).resolve().parents[1] / "evals" / "demo"
PREFIX = "/api/v1"


def read_cases(filename):
    return json.loads((EVALS / filename).read_text(encoding="utf-8"))


def evidence(items):
    return [(item["version_id"], item["section"]) for item in items]


def ranked_evidence(citations):
    return [(item["version_id"], item["locator"].get("section")) for item in citations]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_chat(client, case):
    request = {
        "text": case["question"],
        "as_of": case["as_of"],
        "client_message_id": str(uuid4()),
    }
    started = perf_counter()
    first_stage_ms = None
    events = []
    with client.stream("POST", f"{PREFIX}/chat/stream", json=request) as response:
        response.raise_for_status()
        require(
            response.headers.get("content-type", "").startswith("text/event-stream"),
            "chat content type",
        )
        event_name = ""
        for line in response.iter_lines():
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                event = json.loads(line.removeprefix("data:"))
                require(event["type"] == event_name, "SSE event type")
                if event_name == "stage_changed" and first_stage_ms is None:
                    first_stage_ms = (perf_counter() - started) * 1000
                events.append(event)

    elapsed_ms = (perf_counter() - started) * 1000
    kinds = [event["type"] for event in events]
    require(
        len(kinds) >= 3
        and kinds[0] == "run_started"
        and kinds[-1] == "result"
        and set(kinds[1:-1]) == {"stage_changed"},
        "SSE start, stages, and terminal result",
    )
    keys = ("run_id", "conversation_id")
    for sequence, event in enumerate(events, 1):
        require(event["sequence"] == sequence, "SSE sequence")
        require(all(event[key] == events[0][key] for key in keys), "SSE IDs")
    result = events[-1]["result"]
    require(all(result[key] == events[0][key] for key in keys), "result IDs")
    stages = [event["stage"] for event in events[1:-1]]
    return result, stages, elapsed_ms, first_stage_ms


def evaluate_chat(client, case, llm):
    result, stages, elapsed_ms, first_stage_ms = read_chat(client, case)
    expected_status = case["expected_status"]
    citations = result["citations"]
    actual = set(ranked_evidence(citations))
    required = set(evidence(case["required_evidence"]))
    generation = result["generation_mode"]
    answer = result.get("answer", {})

    if case.get("check_generation"):
        require(("generating" in stages) == (llm != "off"), "generation stage")
        require(
            generation == ("api" if llm == "api" else "none"),
            f"generation mode {generation}, chat status {result['status']}",
        )
        if llm == "api":
            expected_status = "answered"
        require(required <= actual, "missing stage citation")
        phrase = case["required_excerpt"]
        require(
            any(phrase in item["excerpt"] for item in citations), "stage owner excerpt"
        )
        if llm == "api":
            require(
                phrase in answer.get("summary", "").casefold(),
                "API summary does not name the expected stage owner",
            )
    else:
        require(actual == required, "citations differ from expected evidence")

    require(result["status"] == expected_status, f"chat status {result['status']}")
    require(result["as_of"] == case["as_of"], "effective date")
    require(answer.get("role") == case.get("expected_role"), "signatory role")
    if case.get("expected_role"):
        require(generation == "template", "signatory template")
    else:
        require(bool(answer) == (expected_status == "answered"), "answer presence")
    if "amount" in case and expected_status == "answered":
        require(result["applied_conditions"]["amount"] == case["amount"], "amount")
    rendered = json.dumps(result, ensure_ascii=False).casefold()
    forbidden = case.get("forbidden_version_ids", []) + case.get("forbidden_text", [])
    require(
        all(term.casefold() not in rendered for term in forbidden), "restricted data"
    )
    return {
        "status": result["status"],
        "generation": generation,
        "elapsed_ms": round(elapsed_ms, 2),
        "first_stage_ms": round(first_stage_ms, 2),
    }


def evaluate_search(client, case, expected_mode):
    started = perf_counter()
    response = client.get(
        f"{PREFIX}/search",
        params={"q": case["query"], "as_of": case["as_of"], "limit": 10},
    )
    elapsed_ms = (perf_counter() - started) * 1000
    result = response.raise_for_status().json()
    require(result["mode"] == expected_mode, f"search reported {result['mode']}")
    require(result["as_of"] == case["as_of"], "effective date")
    ranked = ranked_evidence(result["citations"])
    missing = set(evidence(case["required_evidence"]))
    ranks = []
    for rank, citation in enumerate(ranked, 1):
        if citation in missing:
            ranks.append(rank)
            missing.remove(citation)
    count = len(case["required_evidence"])
    return {
        "recall_at_5": sum(rank <= 5 for rank in ranks) / count,
        "recall_at_10": len(ranks) / count,
        "reciprocal_rank_at_10": 1 / ranks[0] if ranks else 0.0,
        "elapsed_ms": round(elapsed_ms, 2),
    }


def check_isolation(employee, specialist):
    case = {
        "question": "Кто подписывает агентский договор для ООО «Альфа» на 5 млн ₽?",
        "as_of": "2026-11-15",
    }
    result, _, _, _ = read_chat(specialist, case)
    restricted = next(
        (
            item
            for item in result["citations"]
            if item["version_id"] == "agency-exception-2026-07"
        ),
        None,
    )
    require(restricted is not None, "specialist did not receive the exception")
    paths = (
        f"{PREFIX}/runs/{result['run_id']}",
        f"{PREFIX}/citations/{restricted['chunk_id']}",
        restricted["source_url"],
        f"{PREFIX}/documents/agency-exception/versions",
    )
    for path in paths:
        require(specialist.get(path).status_code == 200, "specialist access")
        require(
            employee.get(path).status_code == 404, "employee access to restricted data"
        )
    for client in (employee, specialist):
        response = client.get(
            f"{PREFIX}/search",
            params={"q": "П-07 пункт 2.1", "as_of": case["as_of"], "limit": 10},
        )
        versions = {
            item["version_id"]
            for item in response.raise_for_status().json()["citations"]
        }
        require(
            (restricted["version_id"] in versions) == (client is specialist),
            "search visibility of restricted citation",
        )
    return {"paths_checked": len(paths), "search_profiles_checked": 2}


def record(check, *args):
    try:
        return check(*args)
    except httpx.HTTPStatusError as exc:
        return {"error": f"HTTP {exc.response.status_code}"}
    except (ValueError, KeyError, TypeError, httpx.RequestError) as exc:
        return {
            "error": type(exc).__name__ if not isinstance(exc, ValueError) else str(exc)
        }


def latency(samples):
    if not samples:
        return {"samples": 0}
    ordered = sorted(samples)
    return {
        "samples": len(samples),
        "p50_ms": round(median(samples), 2),
        "p95_ms": ordered[math.ceil(0.95 * len(samples)) - 1],
    }


def metrics(rows, mode):
    report = {}
    for group in ("numbered", "paraphrased"):
        subset = [row for row in rows if row.get("group") == group]
        if subset:
            report[group] = search_metrics(subset)
    relevant = (
        rows
        if mode == "hybrid"
        else [row for row in rows if row.get("group") == "numbered"]
    )
    report["acceptance"] = search_metrics(relevant)
    return report


def search_metrics(rows):
    if not rows or any("error" in row for row in rows):
        return None
    return {
        "queries": len(rows),
        "recall_at_5": round(mean(row["recall_at_5"] for row in rows), 4),
        "recall_at_10": round(mean(row["recall_at_10"] for row in rows), 4),
        "mrr_at_10": round(mean(row["reciprocal_rank_at_10"] for row in rows), 4),
    }


def run(base_url, mode, llm, generation_runs=1):
    cases = read_cases("acceptance.json")
    with ExitStack() as stack:
        clients = {}
        for profile in ("employee", "specialist"):
            code = os.environ.get(f"DEMO_{profile.upper()}_CODE")
            if not code:
                raise ValueError(f"DEMO_{profile.upper()}_CODE is required")
            client = stack.enter_context(httpx.Client(base_url=base_url, timeout=60))
            session = client.post(f"{PREFIX}/demo/session", json={"code": code})
            require(
                session.is_success and session.json()["profile"] == profile,
                f"{profile} login",
            )
            clients[profile] = client
        clients["employee"].get("/health/ready").raise_for_status()
        isolation = record(check_isolation, clients["employee"], clients["specialist"])
        chat = {
            case["id"]: record(evaluate_chat, clients[case["profile"]], case, llm)
            for case in read_cases("signatory.json") + cases["chat"]
        }
        generation = {}
        if llm == "api":
            generation = {
                case["id"]: [
                    chat[case["id"]],
                    *[
                        record(evaluate_chat, clients[case["profile"]], case, llm)
                        for _ in range(generation_runs - 1)
                    ],
                ]
                for case in cases["chat"]
                if case.get("check_generation")
            }
        search = {
            case["id"]: {
                "group": case["group"],
                **record(evaluate_search, clients[case["profile"]], case, mode),
            }
            for case in cases["search"]
        }
    ranking = metrics(list(search.values()), mode)
    timings = {
        "chat": latency(
            [row["elapsed_ms"] for row in chat.values() if "elapsed_ms" in row]
        ),
        "first_sse_stage": latency(
            [row["first_stage_ms"] for row in chat.values() if "first_stage_ms" in row]
        ),
        "search": latency(
            [row["elapsed_ms"] for row in search.values() if "elapsed_ms" in row]
        ),
    }
    acceptance = ranking["acceptance"]
    generation_results = [row for rows in generation.values() for row in rows]
    passed = (
        all(
            "error" not in row
            for row in [
                isolation,
                *chat.values(),
                *search.values(),
                *generation_results,
            ]
        )
        and acceptance is not None
        and acceptance["recall_at_10"] >= 0.85
        and timings["chat"]["p95_ms"] <= 8000
    )
    if llm == "api":
        timings["generation_cases"] = latency(
            [row["elapsed_ms"] for row in generation_results if "elapsed_ms" in row]
        )
        passed = passed and timings["generation_cases"].get("p95_ms", math.inf) <= 8000
    return {
        "passed": passed,
        "search_mode": mode,
        "llm": llm,
        "isolation": isolation,
        "ranking": ranking,
        "latency": timings,
        "chat": chat,
        "search": search,
        "generation_cases": generation,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--search-mode", choices=("exact", "hybrid"), default="exact")
    parser.add_argument("--llm", choices=("off", "fallback", "api"), default="off")
    parser.add_argument(
        "--generation-runs",
        type=int,
        default=1,
        help="number of independent runs per live generation case (default: 1)",
    )
    args = parser.parse_args()
    if args.generation_runs < 1 or (args.generation_runs != 1 and args.llm != "api"):
        parser.error(
            "--generation-runs must be positive and requires --llm api to repeat"
        )
    try:
        report = run(args.base_url, args.search_mode, args.llm, args.generation_runs)
    except (ValueError, KeyError, httpx.HTTPError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print(f"Evaluation setup failed: {message}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
