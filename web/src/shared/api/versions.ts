import type { Citation } from "./chat";
import { requireSuccess } from "./http";

export type DocumentVersion = Pick<
  Citation,
  "version_id" | "version_status" | "effective_from" | "effective_to" | "source_url"
> & {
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
