import { useEffect, useState } from "react";
import { checkReadiness, type Readiness } from "./api/health";

const embeddingStatus: Record<Readiness["embeddings"], string> = {
  disabled: "Точный поиск",
  warming_up: "Прогревается",
  ready: "Готова",
  unavailable: "Недоступна",
};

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
    let refresh: ReturnType<typeof setTimeout> | undefined;
    checkReadiness(request.signal).then(
      (result) => {
        if (request.signal.aborted) return;
        setHealth(result);
        if (result.embeddings === "warming_up") {
          refresh = setTimeout(() => setAttempt((previous) => previous + 1), 2000);
        }
      },
      () => { if (!request.signal.aborted) setHealth("error"); },
    );
    return () => {
      request.abort();
      clearTimeout(refresh);
    };
  }, [attempt]);
  const summary = !health ? "Проверяем подключение…" : health === "error"
    ? "API недоступен" : health.status === "ready" ? "Сервисы готовы"
      : health.embeddings === "warming_up" ? "Гибридный поиск прогревается"
        : "Часть сервисов недоступна";
  return (
    <div className="health-body">
      <p role="status">{summary}</p>
      {health && health !== "error" && <dl>
        <div><dt>PostgreSQL</dt><dd>{health.postgres === "ok" ? "Доступен" : "Недоступен"}</dd></div>
        <div><dt>Qdrant</dt><dd>{health.qdrant === "ok" ? "Доступен" : health.qdrant === "disabled" ? "Отключён для демо" : "Недоступен"}</dd></div>
        <div><dt>BGE‑M3</dt><dd>{embeddingStatus[health.embeddings]}</dd></div>
      </dl>}
      <button type="button" className="secondary" disabled={!health} onClick={() => {
        setHealth(null);
        setAttempt((previous) => previous + 1);
      }}>Проверить снова</button>
    </div>
  );
}
