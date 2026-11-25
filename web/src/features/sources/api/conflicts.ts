import type { Citation } from "../../../entities/citation";
import { requireSuccess } from "../../../shared/api/http";

export type ConflictEdition = {
  version_id: string;
  effective_from: string;
  effective_to: string | null;
  source_url: string;
  preview: Pick<Citation, "locator" | "excerpt"> | null;
};

export type EditionConflict = {
  document_id: string;
  title: string;
  number: string | null;
  overlap_from: string;
  overlap_to: string | null;
  versions: [ConflictEdition, ConflictEdition];
};

export type ConflictReport = { conflicts: EditionConflict[]; has_more: boolean };

export async function getEditionConflicts(offset: number, limit: number, signal: AbortSignal): Promise<ConflictReport> {
  const response = await requireSuccess(await fetch(
    `/api/v1/documents/edition-conflicts?offset=${offset}&limit=${limit}`,
    { signal, cache: "no-store" },
  ));
  return response.json();
}
