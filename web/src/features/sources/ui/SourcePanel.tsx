import { useEffect, useState } from "react";
import { getCitation } from "../api/citations";
import type { Citation } from "../../../entities/citation";
import { ApiError, errorText } from "../../../shared/api/http";
import { FILE_PATH, formatPeriod, locatorLabel, VERSION_LABEL } from "../model/format";
import { VersionHistory } from "./VersionHistory";

type Selection = { id: string; asOf: string };
type SourceState =
  | { selection: Selection; data: Citation }
  | { selection: Selection; error: string };

export function SourcePanel({
  selection,
  onSessionExpired,
  onRepeat,
}: {
  selection: Selection | null;
  onSessionExpired: () => void;
  onRepeat?: (asOf: string) => void;
}) {
  const [source, setSource] = useState<SourceState | null>(null);

  useEffect(() => {
    if (!selection) return;
    const controller = new AbortController();
    getCitation(selection.id, controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setSource({ selection, data });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          onSessionExpired();
          return;
        }
        setSource({ selection, error: errorText(error) });
      },
    );
    return () => controller.abort();
  }, [selection, onSessionExpired]);

  const active = source?.selection === selection ? source : null;
  return (
    <aside className="source-panel panel" id="source-panel" aria-labelledby="source-title">
      <h2 id="source-title">Источник</h2>
      {!selection && <p className="muted">Откройте цитату в ответе, чтобы увидеть пункт и редакцию документа.</p>}
      {selection && !active && <p className="muted" role="status">Загружаем цитату…</p>}
      {active && "error" in active && <p className="problem" role="alert">{active.error}</p>}
      {active && "data" in active && (
        <SourceDetails citation={active.data} asOf={active.selection.asOf}
          onSessionExpired={onSessionExpired} onRepeat={onRepeat} />
      )}
    </aside>
  );
}

function SourceDetails({ citation, asOf, onSessionExpired, onRepeat }: {
  citation: Citation;
  asOf: string;
  onSessionExpired: () => void;
  onRepeat?: (asOf: string) => void;
}) {
  const [historyOpen, setHistoryOpen] = useState(false);
  const file = FILE_PATH.exec(citation.source_url);
  return (
    <article className="source-detail">
      <div className="source-location">
        <span>{locatorLabel(citation.locator)}</span>
        <span className="tag" data-version={citation.version_status}>{VERSION_LABEL[citation.version_status]}</span>
      </div>
      <h3>{citation.document_title}</h3>
      <dl className="source-facts">
        <div><dt>Редакция</dt><dd>{citation.version_id}</dd></div>
        <div>
          <dt>Период действия</dt>
          <dd>{formatPeriod(citation.effective_from, citation.effective_to)}</dd>
        </div>
      </dl>
      <blockquote>{citation.excerpt}</blockquote>
      {citation.parent_excerpt && citation.parent_excerpt !== citation.excerpt && (
        <details className="version-history">
          <summary>Открыть пункт целиком</summary>
          <blockquote>{citation.parent_excerpt}</blockquote>
        </details>
      )}
      {file && (
        <>
          <a className="button secondary" href={citation.source_url} target="_blank" rel="noopener">
            Открыть оригинал
          </a>
          <details className="version-history" onToggle={(event) => setHistoryOpen(event.currentTarget.open)}>
            <summary>История редакций</summary>
            {historyOpen && (
              <VersionHistory
                documentId={file[1]} citation={citation} onSessionExpired={onSessionExpired}
                asOf={asOf} onRepeat={onRepeat}
              />
            )}
          </details>
        </>
      )}
    </article>
  );
}
