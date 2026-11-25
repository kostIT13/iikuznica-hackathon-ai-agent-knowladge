import { requireSuccess } from "../../../shared/api/http";
import type { FeedbackReport, Vote } from "../../../entities/feedback";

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
