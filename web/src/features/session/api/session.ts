import { requireSuccess } from "../../../shared/api/http";
import type { Profile } from "../../../entities/session";

export async function startSession(code: string, signal: AbortSignal): Promise<Profile> {
  const response = await requireSuccess(await fetch("/api/v1/demo/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
    signal,
  }));
  const { profile } = await response.json();
  return profile;
}

export async function endSession(signal?: AbortSignal): Promise<void> {
  await requireSuccess(await fetch("/api/v1/demo/logout", {
    method: "POST",
    credentials: "same-origin",
    signal,
  }));
}
