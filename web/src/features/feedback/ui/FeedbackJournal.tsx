import { useEffect, useState } from "react";
import { getFeedbackReport } from "../api/feedback";
import type { FeedbackReport } from "../../../entities/feedback";
import { ApiError, errorText } from "../../../shared/api/http";

const PAGE_SIZE = 20;
const labels = {
  answered: "Дан ответ",
  needs_clarification: "Запрошено уточнение",
  insufficient_evidence: "Недостаточно оснований",
  conflicting_sources: "Конфликт источников",
  search_only: "Только выдержки",
  technical_error: "Техническая ошибка",
} satisfies Record<keyof FeedbackReport["status_counts"], string>;
const dateTime = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "short" });

export function FeedbackJournal({ revision, onSessionExpired }: {
  revision: number;
  onSessionExpired: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details className="panel feedback-journal" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Журнал вопросов</summary>
      {open && <Report revision={revision} onSessionExpired={onSessionExpired} />}
    </details>
  );
}

function Report({ revision, onSessionExpired }: { revision: number; onSessionExpired: () => void }) {
  const [offset, setOffset] = useState(0);
  const [report, setReport] = useState<FeedbackReport | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    getFeedbackReport(offset, PAGE_SIZE, request.signal).then(
      (data) => {
        if (request.signal.aborted) return;
        setReport(data);
        setError("");
      },
      (failure: unknown) => {
        if (request.signal.aborted) return;
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
        else setError(errorText(failure));
      },
    );
    return () => request.abort();
  }, [offset, revision, attempt, onSessionExpired]);

  function goTo(nextOffset: number) {
    setReport(null);
    setOffset(nextOffset);
  }

  if (error) return (
    <div role="alert">
      <p className="problem">{error}</p>
      <button type="button" className="secondary" onClick={() => {
        setError("");
        setAttempt((previous) => previous + 1);
      }}>Повторить загрузку</button>
    </div>
  );
  if (!report) return <p role="status" className="muted">Загружаем журнал…</p>;
  return (
    <>
      <dl className="feedback-totals" aria-label="Сводка по вопросам и оценкам">
        {(Object.keys(labels) as (keyof typeof labels)[]).map((status) => (
          <div key={status}><dt>{labels[status]}</dt><dd>{report.status_counts[status] ?? 0}</dd></div>
        ))}
        <div><dt>Полезные</dt><dd>{report.votes.up}</dd></div>
        <div><dt>Неполезные</dt><dd>{report.votes.down}</dd></div>
      </dl>
      {report.entries.length > 0 ? (
        <ul className="version-list">
          {report.entries.map((entry) => (
            <li className="version-card" key={entry.message_id}>
              <strong>{labels[entry.status]}</strong>
              <p>{entry.question ?? "Текст вопроса не сохранён"}</p>
              <time className="muted" dateTime={entry.created_at}>{dateTime.format(new Date(entry.created_at))}</time>
            </li>
          ))}
        </ul>
      ) : <p className="muted">На этой странице нет вопросов без полного ответа.</p>}
      {(offset > 0 || report.has_more) && (
        <nav className="version-actions" aria-label="Страницы журнала">
          <button type="button" className="secondary" disabled={offset === 0}
            onClick={() => goTo(offset - PAGE_SIZE)}>Назад</button>
          <button type="button" className="secondary" disabled={!report.has_more}
            onClick={() => goTo(offset + PAGE_SIZE)}>Далее</button>
        </nav>
      )}
    </>
  );
}
