import { useEffect, useState } from "react";
import { getCitation } from "../api/citations";
import type { Citation } from "../../../entities/citation";
import { ApiError, errorText } from "../../../shared/api/http";
import { getVersions } from "../api/versions";
import type { DocumentVersion } from "../api/versions";
import { FILE_PATH, formatPeriod, locatorLabel, VERSION_LABEL } from "../model/format";
import { VersionTimeline, versionsOn } from "./VersionTimeline";

type Load<T> = { data: T } | { error: string };

export function VersionHistory({ documentId, citation, asOf, onSessionExpired, onRepeat }: {
  documentId: string;
  citation: Citation;
  asOf: string;
  onSessionExpired: () => void;
  onRepeat?: (asOf: string) => void;
}) {
  const [history, setHistory] = useState<Load<DocumentVersion[]> | null>(null);
  const [selected, setSelected] = useState<DocumentVersion | null>(null);
  const [date, setDate] = useState(asOf);
  const section = citation.locator.kind === "section" ? citation.locator.section : null;

  useEffect(() => {
    const controller = new AbortController();
    getVersions(documentId, section, controller.signal).then(
      (data) => { if (!controller.signal.aborted) setHistory({ data }); },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) onSessionExpired();
        else setHistory({ error: errorText(error) });
      },
    );
    return () => controller.abort();
  }, [documentId, section, onSessionExpired]);

  if (!history) return <p className="muted" role="status">Загружаем редакции…</p>;
  if ("error" in history) return <p className="problem" role="alert">{history.error}</p>;
  const matches = versionsOn(history.data, date);

  function selectDate(nextDate: string, versions: DocumentVersion[]) {
    setDate(nextDate);
    const active = versionsOn(versions, nextDate);
    setSelected(active.length === 1 ? active[0] : null);
  }

  return (
    <>
      <VersionTimeline versions={history.data} answerDate={asOf} date={date}
        matches={matches} onDateChange={(nextDate) => selectDate(nextDate, history.data)} onRepeat={onRepeat} />
      <ul className="version-list">
        {history.data.map((version) => {
          const inAnswer = version.version_id === citation.version_id;
          return (
            <li className="version-card" key={version.version_id}
              data-in-effect={matches.includes(version)}>
              <div className="source-location">
                <span>{inAnswer ? "В ответе" : version.version_id}</span>
                <span className="tag" data-version={version.version_status}>{VERSION_LABEL[version.version_status]}</span>
              </div>
              <p className="muted">{formatPeriod(version.effective_from, version.effective_to)}</p>
              {(version.document_number || version.document_type || version.document_status) && (
                <p className="muted">
                  {[
                    version.document_number && "Номер: " + version.document_number,
                    version.document_type && "Тип: " + version.document_type,
                    version.document_status && "Статус документа: " + DOCUMENT_STATUS_LABEL[version.document_status],
                  ].filter(Boolean).join(" · ")}
                </p>
              )}
              <button
                type="button" className="secondary"
                aria-pressed={selected?.version_id === version.version_id}
                onClick={() => setSelected(version)}
                aria-label={"Посмотреть редакцию " + version.version_id}
              >
                Посмотреть редакцию
              </button>
            </li>
          );
        })}
      </ul>
      {selected && (
        <VersionPreview
          key={selected.version_id}
          version={selected}
          documentId={documentId}
          original={selected.version_id === citation.version_id ? citation : null}
          onSessionExpired={onSessionExpired}
        />
      )}
    </>
  );
}

const DOCUMENT_STATUS_LABEL: Record<NonNullable<DocumentVersion["document_status"]>, string> = {
  draft: "проект",
  active: "действует",
  archived: "архивный",
  cancelled: "отменён",
};

function VersionPreview({ version, documentId, original, onSessionExpired }: {
  version: DocumentVersion;
  documentId: string;
  original: Citation | null;
  onSessionExpired: () => void;
}) {
  const [preview, setPreview] = useState<Load<Citation> | null>(null);
  const [showPdf, setShowPdf] = useState(false);
  const chunkId = original?.chunk_id ?? version.preview_chunk_id;

  useEffect(() => {
    if (!chunkId) return;
    const controller = new AbortController();
    getCitation(chunkId, controller.signal).then(
      (data) => { if (!controller.signal.aborted) setPreview({ data }); },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) onSessionExpired();
        else setPreview({ error: errorText(error) });
      },
    );
    return () => controller.abort();
  }, [chunkId, onSessionExpired]);

  const excerpt = preview && "data" in preview ? preview.data : null;
  const file = FILE_PATH.exec(version.source_url);
  const mayOpen = file?.[1] === documentId && file[2] === version.version_id
    && (chunkId ? excerpt?.version_id === version.version_id : true);
  const page = excerpt?.locator.kind === "page" ? excerpt.locator.page : undefined;
  const sourceUrl = version.source_url + (page ? "#page=" + page : "");

  return (
    <section className="version-preview" aria-label="Выбранная редакция">
      <h4>{version.version_id}</h4>
      {chunkId && !preview && <p className="muted" role="status">Загружаем фрагмент…</p>}
      {preview && "error" in preview && <p className="problem" role="alert">{preview.error}</p>}
      {excerpt && mayOpen && (
        <>
          <p className="muted">{locatorLabel(excerpt.locator)}</p>
          <blockquote>{excerpt.excerpt}</blockquote>
        </>
      )}
      {mayOpen && (
        <div className="version-actions">
          <a className="button secondary" href={sourceUrl} target="_blank" rel="noopener">
            Открыть оригинал редакции
          </a>
          {version.media_type === "application/pdf" && (
            <button type="button" className="secondary" aria-expanded={showPdf}
              onClick={() => setShowPdf((open) => !open)}>
              {showPdf ? "Свернуть PDF" : "Показать PDF"}
            </button>
          )}
        </div>
      )}
      {mayOpen && showPdf && <iframe title={"PDF редакции " + version.version_id} src={sourceUrl} />}
    </section>
  );
}
