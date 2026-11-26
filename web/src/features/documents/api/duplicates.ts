import { requireSuccess } from "../../../shared/api/http";

export type DuplicateDecision = "same_content" | "keep_separate";
export type DuplicateDocument = {
  document_id: string;
  title: string;
  version_id: string;
  effective_from: string;
  effective_to: string | null;
  owner_id: string | null;
  source_system: string | null;
  external_id: string | null;
  access_profiles: string[];
};
export type DuplicateCandidate = {
  candidate_id: string;
  source_sha256: string;
  detected_at: string;
  state: "pending" | DuplicateDecision;
  left: DuplicateDocument;
  right: DuplicateDocument;
  decided_at: string | null;
  decided_by: string | null;
  decision_note: string | null;
};

export async function getDuplicateCandidates(
  offset: number,
  limit: number,
  signal?: AbortSignal,
): Promise<{ candidates: DuplicateCandidate[]; has_more: boolean }> {
  const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  const response = await requireSuccess(
    await fetch(`/api/v1/document-duplicate-candidates?${params}`, {
      credentials: "same-origin",
      signal,
    }),
  );
  return response.json();
}

export async function decideDuplicateCandidate(
  candidateId: string,
  decision: DuplicateDecision,
  note: string,
  signal?: AbortSignal,
): Promise<void> {
  await requireSuccess(
    await fetch(
      `/api/v1/document-duplicate-candidates/${encodeURIComponent(candidateId)}/decision`,
      {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, note: note || null }),
        signal,
      },
    ),
  );
}
