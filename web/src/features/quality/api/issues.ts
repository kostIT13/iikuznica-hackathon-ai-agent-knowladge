import type { Citation } from "../../../entities/citation";
import type { Profile } from "../../../entities/session";
import { requireSuccess } from "../../../shared/api/http";

export type QualityIssue = {
  id: string;
  run_id: string;
  conversation_id: string;
  question: string;
  reason: "insufficient_evidence" | "conflicting_sources";
  created_at: string;
  source_chunk_ids: string[];
};

export type QualityIssueReport = { issues: QualityIssue[]; has_more: boolean };

export async function getQualityIssues(
  offset: number,
  limit: number,
  signal: AbortSignal,
): Promise<QualityIssueReport> {
  const response = await requireSuccess(await fetch(
    `/api/v1/quality/issues?offset=${offset}&limit=${limit}`,
    { signal, cache: "no-store" },
  ));
  return response.json() as Promise<QualityIssueReport>;
}

export async function findQualityEvidence(
  query: string,
  signal: AbortSignal,
): Promise<Citation[]> {
  const params = new URLSearchParams({ query });
  const response = await requireSuccess(await fetch(`/api/v1/quality/evidence?${params}`, {
    signal,
    cache: "no-store",
  }));
  const report = await response.json() as { citations: Citation[] };
  return report.citations;
}

export async function publishQualityAnswer(
  issueId: string,
  input: { answer: string; citation_ids: string[]; profiles: Profile[] },
): Promise<void> {
  await requireSuccess(await fetch(`/api/v1/quality/issues/${encodeURIComponent(issueId)}/publish`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  }));
}
