import { useEffect, useRef, useState } from "react";
import { saveVote } from "../api/feedback";
import type { Vote } from "../../../entities/feedback";
import { ApiError, errorText } from "../../../shared/api/http";

export function RunRating({ runId, onSessionExpired, onActivity }: {
  runId: string;
  onSessionExpired: () => void;
  onActivity: () => void;
}) {
  const [vote, setVote] = useState<Vote | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function rate(value: Vote) {
    if (request.current || value === vote) return;
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setError("");
    try {
      await saveVote(runId, value, controller.signal);
      if (controller.signal.aborted) return;
      setVote(value);
      onActivity();
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <div className="run-rating" role="group" aria-label="Оценка ответа">
      <button type="button" className="secondary" aria-label="Полезный ответ" aria-pressed={vote === "up"}
        disabled={pending} onClick={() => void rate("up")}>👍</button>
      <button type="button" className="secondary" aria-label="Неполезный ответ" aria-pressed={vote === "down"}
        disabled={pending} onClick={() => void rate("down")}>👎</button>
      {error && <p className="problem" role="alert">{error}</p>}
    </div>
  );
}
