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
export type VerifiedAnswer = {
  id: string;
  issue_id: string;
  revision_number: number;
  question: string;
  answer: string;
  profiles: Profile[];
  review_due: string;
};

export async function getVerifiedAnswers(signal: AbortSignal): Promise<VerifiedAnswer[]> {
  const response = await requireSuccess(await fetch("/api/v1/quality/answers", {
    signal, cache: "no-store",
  }));
  return response.json() as Promise<VerifiedAnswer[]>;
}

export async function retireVerifiedAnswer(answerId: string, reason: string): Promise<void> {
  await requireSuccess(await fetch(`/api/v1/quality/answers/${encodeURIComponent(answerId)}/retire`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reason }),
  }));
}

export async function reviewVerifiedAnswer(answerId: string): Promise<void> {
  await requireSuccess(await fetch(`/api/v1/quality/answers/${encodeURIComponent(answerId)}/review`, {
    method: "PUT", cache: "no-store",
  }));
}

export async function reviseVerifiedAnswer(answerId: string, answer: string): Promise<void> {
  await requireSuccess(await fetch(`/api/v1/quality/answers/${encodeURIComponent(answerId)}/revise`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answer }),
  }));
}

export async function dismissQualityIssue(issueId: string, reason: string): Promise<void> {
  await requireSuccess(await fetch(`/api/v1/quality/issues/${encodeURIComponent(issueId)}/dismiss`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reason }),
  }));
}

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
