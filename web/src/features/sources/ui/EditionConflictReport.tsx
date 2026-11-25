import { useEffect, useState } from "react";
import { getEditionConflicts } from "../api/conflicts";
import type { ConflictReport } from "../api/conflicts";
import { ApiError, errorText } from "../../../shared/api/http";
import { FILE_PATH, formatPeriod, locatorLabel } from "../model/format";

const PAGE_SIZE = 20;

export function EditionConflictReport({ onSessionExpired }: { onSessionExpired: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="panel edition-conflicts" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Пересечения редакций</summary>
      {open && <Report onSessionExpired={onSessionExpired} />}
    </details>
  );
}

function Report({ onSessionExpired }: { onSessionExpired: () => void }) {
  const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [report, setReport] = useState<ConflictReport | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const request = new AbortController();
    getEditionConflicts(offset, PAGE_SIZE, request.signal).then(
      (data) => { if (!request.signal.aborted) setReport(data); },
      (failure: unknown) => {
        if (request.signal.aborted) return;
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
        else setError(errorText(failure));
      },
    );
    return () => request.abort();
  }, [offset, attempt, onSessionExpired]);

  function goTo(nextOffset: number) {
    setReport(null);
    setError("");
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
  if (!report) return <p className="muted" role="status">Загружаем отчёт…</p>;

  return (
    <>
      {report.conflicts.length === 0 && <p className="muted">Пересечения на этой странице отсутствуют.</p>}
      <ul className="version-list">
        {report.conflicts.map((item) => (
          <li className="version-card" key={JSON.stringify([item.document_id, ...item.versions.map((version) => version.version_id)])}>
            <h2>{item.title}</h2>
            <p>Пересечение · {formatPeriod(item.overlap_from, item.overlap_to)}</p>
            <div className="conflict-editions">
              {item.versions.map((version) => {
                const path = FILE_PATH.exec(version.source_url);
                return (
                  <section className="version-preview" key={version.version_id}>
                    <h3>{version.version_id}</h3>
                    <p className="muted">{formatPeriod(version.effective_from, version.effective_to)}</p>
                    {version.preview && (
                      <>
                        <p className="muted">{locatorLabel(version.preview.locator)}</p>
                        <blockquote>{version.preview.excerpt}</blockquote>
                      </>
                    )}
                    {path?.[1] === item.document_id && path[2] === version.version_id && (
                      <a className="button secondary" href={version.source_url} target="_blank" rel="noopener">
                        Открыть оригинал
                      </a>
                    )}
                  </section>
                );
              })}
            </div>
          </li>
        ))}
      </ul>
      {(offset > 0 || report.has_more) && (
        <nav className="version-actions" aria-label="Страницы отчёта">
          <button type="button" className="secondary" disabled={offset === 0}
            onClick={() => goTo(offset - PAGE_SIZE)}>Назад</button>
          <button type="button" className="secondary" disabled={!report.has_more}
            onClick={() => goTo(offset + PAGE_SIZE)}>Далее</button>
        </nav>
      )}
    </>
  );
}
