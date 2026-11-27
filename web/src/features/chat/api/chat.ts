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
  | { status: "completed"; result: Result }
  | { status: "failed"; error: Failure }
  | { status: "running" | "cancelled" };

export async function sendChat(
  message: ChatRequest,
  signal: AbortSignal,
  onStage: (stage: Stage) => void,
  onRunStarted?: (run: Ids) => void,
  onAnswerDelta?: (delta: { text: string; citation_ids: string[] }) => void,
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
    const answerDeltas: string[] = [];
    const answerCitationIds = new Set<string>();
    for await (const frame of readSse(response.body)) {
      const event: StreamEvent = JSON.parse(frame.data);
      if (frame.event !== event.type || event.sequence !== ++sequence) {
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
      if (event.type === "stage_changed") onStage(event.stage);
      if (event.type === "answer_delta") {
        if (!event.text || event.citation_ids.length === 0) {
          throw new Error("Unverified answer delta");
        }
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
  const response = await requireSuccess(await fetch("/api/v1/runs/" + encodeURIComponent(runId), {
    signal,
    cache: "no-store",
  }));
  const snapshot: RunSnapshot = await response.json();
  if (snapshot.status === "completed") return snapshot.result;
  if (snapshot.status === "failed") throw new ApiError(0, snapshot.error.code, snapshot.error.message);
  if (snapshot.status === "running") {
    throw new ApiError(409, "RUN_IN_PROGRESS", "Запрос ещё выполняется. Проверьте результат повторно.", runId);
  }
  throw new ApiError(409, "RUN_CANCELLED", "Выполнение прервано. Отправьте запрос заново.");
}
