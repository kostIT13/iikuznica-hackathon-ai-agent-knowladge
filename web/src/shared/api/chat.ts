import { ApiError, requireSuccess } from "./http";
import { readSse } from "./sse";

export type Profile = "employee" | "specialist";
export type Stage = "routing" | "retrieving" | "checking_versions" | "generating";

export type Citation = {
  chunk_id: string;
  version_id: string;
  document_title: string;
  document_number?: string;
  version_status: "current" | "archived" | "future";
  effective_from: string;
  effective_to: string | null;
  locator:
    | { kind: "section"; section: string; subsection?: string | null; table_rows?: string | null }
    | { kind: "page"; page: number };
  excerpt: string;
  parent_excerpt?: string | null;
  source_url: string;
};

type Ids = { run_id: string; conversation_id: string };
export type RuleStep = {
  outcome: "applied" | "overridden" | "below_threshold";
  role: string;
  chunk_id: string;
  effective_from: string;
  effective_to: string | null;
  min_amount_inclusive: string | null;
  overrides_role: string | null;
};
export type Result = Ids & {
  as_of: string;
  generation_mode: "api" | "template" | "none";
  applied_conditions: {
    contract_type?: string;
    legal_entity?: string;
    amount?: string;
    currency?: "RUB";
    stage?: string;
  };
  citations: Citation[];
} & (
  | { status: "answered"; answer: { summary: string; role?: string; decision_trace?: RuleStep[] } }
  | { status: "needs_clarification"; clarification: { id: string; question: string; suggested_values?: string[] } }
  | { status: "insufficient_evidence" | "conflicting_sources" | "search_only" }
);

export type ChatRequest = {
  client_message_id: string;
} & (
  | { text: string; as_of?: string; conversation_id?: string }
  | { conversation_id: string; clarification_id: string; value: string }
);

type Failure = { code: string; message: string };
type StreamEvent = Ids & { sequence: number } & (
  | { type: "run_started" }
  | { type: "stage_changed"; stage: Stage }
  | { type: "result"; result: Result }
  | { type: "error"; error: Failure }
);
type RunSnapshot =
  | { status: "completed"; result: Result }
  | { status: "failed"; error: Failure }
  | { status: "running" | "cancelled" };

export async function startSession(code: string, signal: AbortSignal): Promise<Profile> {
  const response = await requireSuccess(await fetch("/api/v1/demo/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
    signal,
  }));
  const { profile } = await response.json();
  return profile;
}

export async function getCitation(id: string, signal: AbortSignal): Promise<Citation> {
  const response = await requireSuccess(await fetch("/api/v1/citations/" + encodeURIComponent(id), {
    signal,
    cache: "no-store",
  }));
  return response.json();
}

export async function sendChat(
  message: ChatRequest,
  signal: AbortSignal,
  onStage: (stage: Stage) => void,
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
    for await (const frame of readSse(response.body)) {
      const event: StreamEvent = JSON.parse(frame.data);
      if (frame.event !== event.type || event.sequence !== ++sequence) {
        throw new Error("Unexpected stream event");
      }
      if (!run && event.type === "run_started") {
        run = { run_id: event.run_id, conversation_id: event.conversation_id };
        continue;
      }
      if (!run || event.type === "run_started" || event.run_id !== run.run_id || event.conversation_id !== run.conversation_id) {
        throw new Error("Unknown run");
      }
      if (event.type === "stage_changed") onStage(event.stage);
      if (event.type === "result") {
        if (event.result.run_id !== run.run_id || event.result.conversation_id !== run.conversation_id) {
          throw new Error("Result belongs to another run");
        }
        return event.result;
      }
      if (event.type === "error") throw new ApiError(0, event.error.code, event.error.message);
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
