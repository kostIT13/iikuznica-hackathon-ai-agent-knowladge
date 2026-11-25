import { requireSuccess } from "../../../shared/api/http";
import type { Citation } from "../../../entities/citation";

export async function getCitation(id: string, signal: AbortSignal): Promise<Citation> {
  const response = await requireSuccess(await fetch("/api/v1/citations/" + encodeURIComponent(id), {
    signal,
    cache: "no-store",
  }));
  return response.json();
}
