import type { Citation } from "../../../entities/citation";
import { requireSuccess } from "../../../shared/api/http";

export type PublishedProcess = {
  process_id: string;
  scope: string;
  name: string;
  source_title: string;
  version_id: string;
  effective_from: string;
  effective_to: string | null;
  stages: number;
};

export type ProcessStep = {
  position: number;
  name: string;
  facts: Record<string, string[]>;
  citations: Citation[];
};

export type ProcessJourney = Omit<PublishedProcess, "stages"> & {
  steps: ProcessStep[];
};

export async function getPublishedProcesses(
  asOf: string,
  signal: AbortSignal,
): Promise<PublishedProcess[]> {
  const response = await requireSuccess(await fetch(
    "/api/v1/process-wizard/processes?as_of=" + encodeURIComponent(asOf),
    { signal, cache: "no-store" },
  ));
  return response.json();
}

export async function getProcessJourney(
  processId: string,
  asOf: string,
  scope: string,
  signal: AbortSignal,
): Promise<ProcessJourney> {
  const response = await requireSuccess(await fetch(
    "/api/v1/process-wizard/" + encodeURIComponent(processId) + "?as_of=" + encodeURIComponent(asOf)
      + "&scope=" + encodeURIComponent(scope),
    { signal, cache: "no-store" },
  ));
  return response.json();
}
