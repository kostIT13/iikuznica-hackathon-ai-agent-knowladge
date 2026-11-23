import { useEffect, useState } from "react";
import { checkReadiness, type Readiness } from "../shared/api/health";

export function ServiceHealth() {
  const [open, setOpen] = useState(false);
  return (
    <details className="health" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Состояние стенда</summary>
      {open && <HealthStatus />}
    </details>
  );
}

function HealthStatus() {
  const [health, setHealth] = useState<Readiness | "error" | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const request = new AbortController();
    checkReadiness(request.signal).then(
      (result) => { if (!request.signal.aborted) setHealth(result); },
      () => { if (!request.signal.aborted) setHealth("error"); },
    );
    return () => request.abort();
  }, [attempt]);
  const summary = !health ? "Проверяем подключение…" : health === "error"
    ? "API недоступен" : health.status === "ready" ? "Сервисы готовы" : "Часть сервисов недоступна";
  return (
    <div className="health-body">
      <p role="status">{summary}</p>
      {health && health !== "error" && <dl>
        <div><dt>PostgreSQL</dt><dd>{health.postgres === "ok" ? "Доступен" : "Недоступен"}</dd></div>
        <div><dt>Qdrant</dt><dd>{health.qdrant === "ok" ? "Доступен" : "Недоступен"}</dd></div>
      </dl>}
      <button type="button" className="secondary" disabled={!health} onClick={() => {
        setHealth(null);
        setAttempt((previous) => previous + 1);
      }}>Проверить снова</button>
    </div>
  );
}
