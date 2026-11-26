import { useEffect, useState } from "react";
import { getQualityIssues, type QualityIssueReport } from "../api/issues";
import { ApiError, errorText } from "../../../shared/api/http";

const PAGE_SIZE = 20;
const dateTime = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "short" });
const reasonLabels = {
  insufficient_evidence: "Недостаточно оснований",
  conflicting_sources: "Конфликт источников",
} as const;

export function QualityQueue({ onSessionExpired }: { onSessionExpired: () => void }) {
  const [offset, setOffset] = useState(0);
  const [report, setReport] = useState<QualityIssueReport | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    setReport(null);
    getQualityIssues(offset, PAGE_SIZE, request.signal).then(
      (result) => {
        if (!request.signal.aborted) {
          setReport(result);
          setError("");
        }
      },
      (failure: unknown) => {
        if (request.signal.aborted) return;
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
        else setError(errorText(failure));
      },
    );
    return () => request.abort();
  }, [offset, attempt, onSessionExpired]);

  if (error) return (
    <section className="panel" aria-labelledby="quality-title">
      <h2 id="quality-title">Очередь вопросов без ответа</h2>
      <p className="problem" role="alert">{error}</p>
      <button type="button" className="secondary" onClick={() => setAttempt((value) => value + 1)}>Повторить</button>
    </section>
  );
  if (!report) return <p className="muted" role="status">Загружаем очередь вопросов…</p>;

  return (
    <section className="panel" aria-labelledby="quality-title">
      <h2 id="quality-title">Очередь вопросов без ответа</h2>
      <p className="muted">Здесь собраны вопросы, на которые система не нашла достаточных оснований или обнаружила конфликт источников.</p>
      {report.issues.length ? (
        <ul className="version-list">
          {report.issues.map((issue) => (
            <li className="version-card" key={issue.id}>
              <strong>{reasonLabels[issue.reason]}</strong>
              <p>{issue.question}</p>
              <time className="muted" dateTime={issue.created_at}>{dateTime.format(new Date(issue.created_at))}</time>
            </li>
          ))}
        </ul>
      ) : <p className="muted">Очередь пока пуста.</p>}
      {(offset > 0 || report.has_more) && (
        <nav className="version-actions" aria-label="Страницы очереди">
          <button type="button" className="secondary" disabled={offset === 0} onClick={() => setOffset((value) => value - PAGE_SIZE)}>Назад</button>
          <button type="button" className="secondary" disabled={!report.has_more} onClick={() => setOffset((value) => value + PAGE_SIZE)}>Далее</button>
        </nav>
      )}
    </section>
  );
}
