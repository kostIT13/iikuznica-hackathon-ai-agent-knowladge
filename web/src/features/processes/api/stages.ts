import { requireSuccess } from "../../../shared/api/http";

export type StageEvidence = {
  version_id: string;
  section: string;
  part: number;
  page: number | null;
  source_quote: string;
};

export type StageFact = {
  value: string;
  confidence: number;
  evidence: StageEvidence;
};

export type ProcessStageDraft = {
  process_scope: StageFact | null;
  stage_name: StageFact;
  responsible: StageFact[];
  participants: StageFact[];
  preconditions: StageFact[];
  inputs: StageFact[];
  decision_or_transition: StageFact[];
  outputs: StageFact[];
  deadlines: StageFact[];
  return_conditions: StageFact[];
  exceptions: StageFact[];
  ambiguities: string[];
};

export type ProcessStageDrafts = {
  stages: ProcessStageDraft[];
  unmapped_paragraphs: { evidence: StageEvidence; reason: string }[];
};

export type ProcessStageCandidate = {
  candidate_id: string;
  version_id: string;
  document_id: string | null;
  document_title: string | null;
  source_sha256: string;
  prompt_version: string;
  schema_version: number;
  model: string;
  drafts: ProcessStageDrafts;
  reviewed_drafts: ProcessStageDrafts | null;
  parse_issues: { page: number | null; code: string; detail: string }[];
  decision_note: string | null;
  decided_at: string | null;
  decided_by: string | null;
  created_at: string;
  state: "pending" | "approved" | "rejected";
  graph_published: boolean;
};

export type ProcessStageCandidateReport = {
  candidates: ProcessStageCandidate[];
  has_more: boolean;
};

export async function getProcessStageCandidates(
  state: "pending" | "approved" | "rejected",
  offset: number,
  limit: number,
  signal: AbortSignal,
): Promise<ProcessStageCandidateReport> {
  const query = new URLSearchParams({ state, offset: String(offset), limit: String(limit) });
  const response = await requireSuccess(await fetch(
    "/api/v1/process-stage-candidates?" + query,
    { signal, cache: "no-store" },
  ));
  return response.json();
}

export async function decideProcessStageCandidate(
  candidateId: string,
  decision: "approve" | "reject",
  note: string,
  reviewedDrafts: ProcessStageDrafts | null,
  signal: AbortSignal,
): Promise<void> {
  const response = await requireSuccess(await fetch(
    "/api/v1/process-stage-candidates/" + encodeURIComponent(candidateId) + "/decision",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        decision,
        note: note || null,
        reviewed_drafts: reviewedDrafts,
      }),
      signal,
    },
  ));
  await response.json();
}

export async function publishProcessStageCandidate(
  candidateId: string,
  signal: AbortSignal,
): Promise<{ graph_id: string; version_id: string; stages: number; published_at: string }> {
  const response = await requireSuccess(await fetch(
    "/api/v1/process-stage-candidates/" + encodeURIComponent(candidateId) + "/publish",
    { method: "POST", signal },
  ));
  return response.json();
}
