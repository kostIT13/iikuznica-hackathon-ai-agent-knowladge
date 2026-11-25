import type { Result } from "./chat";
import { requireSuccess } from "./http";

export type Vote = "up" | "down";
export type JournalReason = "insufficient_evidence" | "conflicting_sources" | "search_only" | "technical_error";
export type FeedbackReport = {
  status_counts: Partial<Record<Result["status"] | "technical_error", number>>;
  votes: Record<Vote, number>;
  entries: { message_id: string; question: string | null; created_at: string; status: JournalReason }[];
  has_more: boolean;
};

export async function saveVote(runId: string, vote: Vote, signal: AbortSignal): Promise<void> {
  await requireSuccess(await fetch(`/api/v1/runs/${encodeURIComponent(runId)}/feedback`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ vote }), signal,
  }));
}

export async function getFeedbackReport(offset: number, limit: number, signal: AbortSignal): Promise<FeedbackReport> {
  const response = await requireSuccess(await fetch(`/api/v1/feedback/report?offset=${offset}&limit=${limit}`, {
    signal, cache: "no-store",
  }));
  return response.json();
}
