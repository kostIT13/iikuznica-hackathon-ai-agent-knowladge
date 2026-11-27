import { ApiError, requireSuccess } from "../../../shared/api/http";
import { readSse } from "../../../shared/api/sse";
import type { ChatRequest, Result, Stage } from "../../../entities/chat";

type Ids = { run_id: string; conversation_id: string };

type Failure = { code: string; message: string };
type StreamEvent = Ids & { sequence: number } & (
  | { type: "run_started" }
  | { type: "stage_changed"; stage: Stage }
  | { type: "answer_delta"; text: string; citation_ids: string[] }
  | { type: "result"; result: Result }
  | { type: "cancelled" }
  | { type: "error"; error: Failure }
);
type RunSnapshot =
  | { run_id: string; conversation_id: string; status: "completed"; result: Result }
  | { run_id: string; conversation_id: string; status: "failed"; error: Failure }
  | { run_id: string; conversation_id: string; status: "running" | "cancelled" };

export async function sendChat(
  message: ChatRequest,
  signal: AbortSignal,
  onStage: (stage: Stage) => void,
  onRunStarted?: (run: Ids) => void,
  onAnswerDelta?: (delta: { text: string; citation_ids: string[] }) => void,
  retriedWithoutRun = false,
): Promise<Result> {
  let run: Ids | undefined;
  try {
    const response = await requireSuccess(await fetch("/api/v1/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(message),
      signal,
    }));
    if (!response.body || !response.headers.get("content-type")?.startsWith("text/event-stream")) {
      throw new Error("Unexpected stream response");
    }

    let sequence = 0;
    let generatingStarted = false;
    let answerStarted = false;
    const answerDeltas: string[] = [];
    const answerCitationIds = new Set<string>();
    for await (const frame of readSse(response.body)) {
      const event = parseStreamEvent(frame.event, frame.data);
      if (event.sequence !== ++sequence) {
        throw new Error("Unexpected stream event");
      }
      if (!run && event.type === "run_started") {
        run = { run_id: event.run_id, conversation_id: event.conversation_id };
        onRunStarted?.(run);
        continue;
      }
      if (!run || event.type === "run_started" || event.run_id !== run.run_id || event.conversation_id !== run.conversation_id) {
        throw new Error("Unknown run");
      }
      if (event.type === "stage_changed") {
        if (answerStarted) throw new Error("Stage event after answer delta");
        if (event.stage === "generating") generatingStarted = true;
        onStage(event.stage);
      }
      if (event.type === "answer_delta") {
        if (!generatingStarted || !event.text || event.citation_ids.length === 0) {
          throw new Error("Unverified answer delta");
        }
        answerStarted = true;
        answerDeltas.push(event.text);
        event.citation_ids.forEach((id) => answerCitationIds.add(id));
        onAnswerDelta?.({ text: event.text, citation_ids: event.citation_ids });
      }
      if (event.type === "cancelled") {
        throw new ApiError(409, "RUN_CANCELLED", "Выполнение остановлено.", event.run_id);
      }
      if (event.type === "result") {
        if (event.result.run_id !== run.run_id || event.result.conversation_id !== run.conversation_id) {
          throw new Error("Result belongs to another run");
        }
        if (answerDeltas.length > 0) {
          if (event.result.status !== "answered" || answerDeltas.join(" ") !== event.result.answer.summary) {
            throw new Error("Verified deltas differ from the final answer");
          }
          const finalCitationIds = new Set(event.result.citations.map((citation) => citation.chunk_id));
          if ([...answerCitationIds].some((id) => !finalCitationIds.has(id))) {
            throw new Error("Answer delta refers to a missing citation");
          }
        }
        return event.result;
      }
      if (event.type === "error") {
        const status = event.error.code === "RUN_IN_PROGRESS" || event.error.code === "RUN_CANCELLED"
          || event.error.code === "IDEMPOTENCY_CONFLICT" || event.error.code === "STALE_CLARIFICATION"
          ? 409
          : event.error.code === "NOT_FOUND" ? 404
          : event.error.code === "INVALID_REQUEST" ? 422
          : 503;
        throw new ApiError(status, event.error.code, event.error.message, event.run_id);
      }
    }
    throw new Error("Incomplete event stream");
  } catch (error) {
    if (signal.aborted) throw error;
    if (error instanceof ApiError) {
      if (error.code === "RUN_IN_PROGRESS" && error.runId) return restoreRun(error.runId, signal);
      throw error;
    }
    if (run) return restoreRun(run.run_id, signal);
    if (!retriedWithoutRun) {
      return sendChat(message, signal, onStage, onRunStarted, onAnswerDelta, true);
    }
    throw error;
  }
}

export async function cancelChatRun(runId: string): Promise<{ status: string }> {
  const response = await requireSuccess(await fetch(
    "/api/v1/runs/" + encodeURIComponent(runId) + "/cancel",
    { method: "POST", cache: "no-store" },
  ));
  return response.json();
}

async function restoreRun(runId: string, signal: AbortSignal): Promise<Result> {
  for (let attempt = 0; attempt < 6; attempt += 1) {
    const response = await requireSuccess(await fetch("/api/v1/runs/" + encodeURIComponent(runId), {
      signal,
      cache: "no-store",
    }));
    const snapshot = parseRunSnapshot(await response.json(), runId);
    if (snapshot.status === "completed") return snapshot.result;
    if (snapshot.status === "failed") {
      const retryable = snapshot.error.code === "INTERNAL_ERROR" ||
        snapshot.error.code === "SERVICE_UNAVAILABLE";
      throw new ApiError(retryable ? 503 : 0, snapshot.error.code, snapshot.error.message, runId);
    }
    if (snapshot.status === "cancelled") {
      throw new ApiError(409, "RUN_CANCELLED", "Выполнение прервано. Отправьте запрос заново.", runId);
    }
    if (attempt < 5) await waitForRecovery(signal);
  }
  throw new ApiError(409, "RUN_IN_PROGRESS", "Запрос ещё выполняется. Проверьте результат повторно.", runId);
}

function parseStreamEvent(eventName: string, data: string): StreamEvent {
  const value: unknown = JSON.parse(data);
  if (!isRecord(value) || typeof value.type !== "string" || eventName !== value.type) {
    throw new Error("Unexpected stream event shape");
  }
  if (
    typeof value.run_id !== "string" ||
    value.run_id.length === 0 || typeof value.conversation_id !== "string" ||
    value.conversation_id.length === 0 || typeof value.sequence !== "number" ||
    !Number.isInteger(value.sequence) || value.sequence < 1
  ) {
    throw new Error("Invalid stream event identity");
  }
  switch (value.type) {
    case "run_started":
    case "cancelled":
      return value as StreamEvent;
    case "stage_changed":
      if (!isStage(value.stage)) throw new Error("Invalid stage event");
      return value as StreamEvent;
    case "answer_delta":
      if (
        typeof value.text !== "string" || value.text.length === 0 || value.text.length > 4000 ||
        !Array.isArray(value.citation_ids) || value.citation_ids.length === 0 ||
        !value.citation_ids.every((id) => typeof id === "string" && id.length > 0)
      ) throw new Error("Invalid answer delta");
      return value as StreamEvent;
    case "result":
      if (!isResult(value.result)) {
        throw new Error("Invalid result event");
      }
      return value as StreamEvent;
    case "error":
      if (
        !isRecord(value.error) || typeof value.error.code !== "string" ||
        typeof value.error.message !== "string"
      ) throw new Error("Invalid error event");
      return value as StreamEvent;
    default:
      throw new Error("Unknown stream event");
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStage(value: unknown): value is Stage {
  return value === "routing" || value === "retrieving" ||
    value === "checking_versions" || value === "generating";
}

function parseRunSnapshot(value: unknown, runId: string): RunSnapshot {
  if (
    !isRecord(value) || value.run_id !== runId || typeof value.conversation_id !== "string" ||
    value.conversation_id.length === 0 || typeof value.status !== "string"
  ) {
    throw new Error("Invalid run snapshot");
  }
  if (
    value.status === "completed" && isResult(value.result) && value.result.run_id === runId &&
    value.result.conversation_id === value.conversation_id
  ) {
    return value as RunSnapshot;
  }
  if (
    value.status === "failed" && isRecord(value.error) &&
    typeof value.error.code === "string" && typeof value.error.message === "string"
  ) return value as RunSnapshot;
  if (value.status === "running" || value.status === "cancelled") return value as RunSnapshot;
  throw new Error("Invalid run snapshot state");
}

function isResult(value: unknown): value is Result {
  const statuses = [
    "answered", "needs_clarification", "insufficient_evidence",
    "conflicting_sources", "search_only",
  ];
  if (
    !isRecord(value) || typeof value.run_id !== "string" ||
    typeof value.conversation_id !== "string" || typeof value.status !== "string" ||
    !statuses.includes(value.status) ||
    !Array.isArray(value.citations) ||
    !value.citations.every((citation) => isRecord(citation) && typeof citation.chunk_id === "string")
  ) return false;
  return value.status !== "answered" ||
    (isRecord(value.answer) && typeof value.answer.summary === "string");
}

function waitForRecovery(signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(signal.reason);
      return;
    }
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", abort);
      resolve();
    }, 400);
    const abort = () => {
      clearTimeout(timer);
      reject(signal.reason);
    };
    signal.addEventListener("abort", abort, { once: true });
  });
}
