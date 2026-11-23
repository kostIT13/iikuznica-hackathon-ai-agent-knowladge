import { useEffect, useState } from "react";
import { checkReadiness, type Readiness } from "../shared/api/health";

type HealthState = { kind: "loading" } | { kind: "error" } | { kind: "loaded"; result: Readiness };

export function App() {
  const [health, setHealth] = useState<HealthState>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    checkReadiness(controller.signal).then(
      (result) => setHealth({ kind: "loaded", result }),
      () => {
        if (!controller.signal.aborted) setHealth({ kind: "error" });
      },
    );
    return () => controller.abort();
  }, [attempt]);

  const summary =
    health.kind === "loading"
      ? "Проверяем подключение…"
      : health.kind === "error"
        ? "API недоступен"
        : health.result.status === "ready"
          ? "Сервисы готовы"
          : "Часть сервисов недоступна";

  return (
    <main className="dashboard">
      <header>
        <h1>ИИ Кузница</h1>
        <p className="subtitle">Корпоративные документы</p>
      </header>
      <section aria-labelledby="services-heading" className="services">
        <div className="services-header">
          <h2 id="services-heading">Состояние стенда</h2>
          <button
            type="button"
            disabled={health.kind === "loading"}
            onClick={() => {
              setHealth({ kind: "loading" });
              setAttempt((previous) => previous + 1);
            }}
          >
            Проверить снова
          </button>
        </div>
        <p className="summary" role="status">{summary}</p>
        {health.kind === "loaded" && (
          <dl>
            <ServiceStatus name="PostgreSQL" status={health.result.postgres} />
            <ServiceStatus name="Qdrant" status={health.result.qdrant} />
          </dl>
        )}
      </section>
    </main>
  );
}

function ServiceStatus({ name, status }: { name: string; status: Readiness["postgres"] }) {
  return (
    <div className="service-row">
      <dt>{name}</dt>
      <dd data-status={status}>{status === "ok" ? "Доступен" : "Недоступен"}</dd>
    </div>
  );
}
