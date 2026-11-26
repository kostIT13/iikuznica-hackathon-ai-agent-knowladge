import type { Citation } from "../../../entities/citation";
import { requireSuccess } from "../../../shared/api/http";

export type DocumentVersion = Pick<
  Citation,
  "version_id" | "version_status" | "effective_from" | "effective_to" | "source_url"
> & {
  document_type: string | null;
  document_number: string | null;
  document_status: "draft" | "active" | "archived" | "cancelled" | null;
  preview_chunk_id: string | null;
  media_type: string | null;
};

export async function getVersions(
  documentId: string,
  section: string | null,
  signal: AbortSignal,
): Promise<DocumentVersion[]> {
  const search = section ? "?" + new URLSearchParams({ section }) : "";
  const response = await requireSuccess(await fetch(
    "/api/v1/documents/" + encodeURIComponent(documentId) + "/versions" + search,
    { signal, cache: "no-store" },
  ));
  return response.json();
}
