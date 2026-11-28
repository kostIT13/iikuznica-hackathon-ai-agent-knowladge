export type Readiness = {
  status: "ready" | "unavailable";
  postgres: "ok" | "unavailable";
  qdrant: "ok" | "disabled" | "unavailable";
  embeddings: "disabled" | "warming_up" | "ready" | "unavailable";
};

export async function checkReadiness(signal: AbortSignal): Promise<Readiness> {
  const response = await fetch("/health/ready", { signal, cache: "no-store" });
  if (response.status !== 200 && response.status !== 503) {
    throw new Error("Unexpected readiness response");
  }

  const payload: Readiness = await response.json();
  if (
    !["ready", "unavailable"].includes(payload?.status) ||
    !["ok", "unavailable"].includes(payload?.postgres) ||
    !["ok", "disabled", "unavailable"].includes(payload?.qdrant) ||
    !["disabled", "warming_up", "ready", "unavailable"].includes(payload?.embeddings)
  ) {
    throw new Error("Invalid readiness response");
  }

  return payload;
}
