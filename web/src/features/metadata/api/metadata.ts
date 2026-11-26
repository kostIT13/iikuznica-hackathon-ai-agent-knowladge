import { requireSuccess } from "../../../shared/api/http";

export type MetadataField<T> = {
  value: T | null;
  confidence: number;
  evidence_quote: string | null;
  page: number | null;
};

export type MetadataDraft = {
  document_type: MetadataField<string>;
  document_number: MetadataField<string>;
  effective_from: MetadataField<string>;
  effective_to: MetadataField<string>;
  status: MetadataField<"draft" | "active" | "archived" | "cancelled">;
  replaces: MetadataField<string>;
};

export type MetadataCandidate = {
  candidate_id: string;
  version_id: string;
  document_id: string;
  document_title: string;
  document_number: string | null;
  source_sha256: string;
  prompt_version: string;
  schema_version: number;
  model: string;
  draft: MetadataDraft;
  reviewed_draft: MetadataDraft | null;
  decision_note: string | null;
  decided_at: string | null;
  created_at: string;
  state: "pending" | "approved";
};

export type MetadataCandidateReport = {
  candidates: MetadataCandidate[];
  has_more: boolean;
};

export type MetadataApplication = {
  application_id: string;
  candidate_id: string;
  version_id: string;
  source_sha256: string;
  before_values: Record<string, unknown>;
  applied_values: Record<string, unknown>;
  applied_at: string;
};

export async function getMetadataCandidates(
  state: "pending" | "approved",
  offset: number,
  limit: number,
  signal: AbortSignal,
): Promise<MetadataCandidateReport> {
  const query = new URLSearchParams({ state, offset: String(offset), limit: String(limit) });
  const response = await requireSuccess(await fetch(
    "/api/v1/metadata-candidates?" + query,
    { signal, cache: "no-store" },
  ));
  return response.json();
}

export async function decideMetadataCandidate(
  candidateId: string,
  decision: "approve" | "reject",
  note: string,
  reviewedDraft: MetadataDraft | null,
  signal: AbortSignal,
): Promise<void> {
  const response = await requireSuccess(await fetch(
    "/api/v1/metadata-candidates/" + encodeURIComponent(candidateId) + "/decision",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, note: note || null, reviewed_draft: reviewedDraft }),
      signal,
    },
  ));
  await response.json();
}

export async function applyMetadataCandidate(
  candidateId: string,
  signal: AbortSignal,
): Promise<MetadataApplication> {
  const response = await requireSuccess(await fetch(
    "/api/v1/metadata-candidates/" + encodeURIComponent(candidateId) + "/apply",
    { method: "POST", signal },
  ));
  return response.json();
}
