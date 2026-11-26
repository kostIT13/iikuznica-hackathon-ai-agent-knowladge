export type QualityIssue = {
  id: string;
  run_id: string;
  conversation_id: string;
  question: string;
  reason: "insufficient_evidence" | "conflicting_sources";
  created_at: string;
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
import { requireSuccess } from "../../../shared/api/http";

