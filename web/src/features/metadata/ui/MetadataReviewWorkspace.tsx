import { useEffect, useState } from "react";
import { ApiError, errorText } from "../../../shared/api/http";
import { getVersions, type DocumentVersion } from "../../sources/api/versions";
import {
  applyMetadataCandidate,
  decideMetadataCandidate,
  getMetadataCandidates,
  type MetadataCandidate,
  type MetadataDraft,
  type MetadataField,
} from "../api/metadata";

const PAGE_SIZE = 20;
const STATUS_OPTIONS = [
  ["draft", "Проект"],
  ["active", "Действует"],
  ["archived", "Архивный"],
  ["cancelled", "Отменён"],
] as const;

type Queue = "pending" | "approved";

function normalizedField<T extends string>(field: MetadataField<T>): MetadataField<T> {
  if (field.value !== null) return field;
  return { value: null, confidence: 0, evidence_quote: null, page: null };
}

export function MetadataReviewWorkspace({ onSessionExpired }: {
  onSessionExpired: () => void;
}) {
  const [queue, setQueue] = useState<Queue>("pending");
  const [offset, setOffset] = useState(0);
  const [report, setReport] = useState<{ candidates: MetadataCandidate[]; has_more: boolean } | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    setReport(null);
    getMetadataCandidates(queue, offset, PAGE_SIZE, request.signal).then(
      (data) => {
        if (!request.signal.aborted) {
          setReport(data);
          setError("");
          setSelectedId((previous) =>
            previous && data.candidates.some((candidate) => candidate.candidate_id === previous)
              ? previous
              : data.candidates[0]?.candidate_id ?? null,
          );
        }
      },
      (failure: unknown) => {
        if (request.signal.aborted) return;
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
        else setError(errorText(failure));
      },
    );
    return () => request.abort();
  }, [queue, offset, attempt, onSessionExpired]);

  function switchQueue(next: Queue) {
    setQueue(next);
    setOffset(0);
    setSelectedId(null);
  }

  const selected = report?.candidates.find((candidate) => candidate.candidate_id === selectedId) ?? null;

  return (
    <section className="metadata-workspace panel" aria-labelledby="metadata-title">
      <header className="metadata-heading">
        <div>
          <p className="eyebrow">Рабочее место эксперта</p>
          <h2 id="metadata-title">Проверка метаданных</h2>
          <p className="muted">Проверьте предложения по оригиналу. Подтверждение и применение — отдельные действия.</p>
        </div>
        <nav className="metadata-queues" aria-label="Очередь кандидатов">
          <button type="button" className={queue === "pending" ? "primary" : "secondary"}
            aria-pressed={queue === "pending"} onClick={() => switchQueue("pending")}>
            На проверке
          </button>
          <button type="button" className={queue === "approved" ? "primary" : "secondary"}
            aria-pressed={queue === "approved"} onClick={() => switchQueue("approved")}>
            Подтверждены
          </button>
        </nav>
      </header>

      {error && (
        <div className="metadata-error" role="alert">
          <p className="problem">{error}</p>
          <button type="button" className="secondary" onClick={() => setAttempt((value) => value + 1)}>
            Повторить
          </button>
        </div>
      )}
      {!report && !error && <p className="muted" role="status">Загружаем кандидатов…</p>}
      {report && report.candidates.length === 0 && (
        <p className="metadata-empty muted">
          {queue === "pending" ? "Новых кандидатов на проверку нет." : "Подтверждённых кандидатов для применения нет."}
        </p>
      )}

      {report && report.candidates.length > 0 && (
        <div className="metadata-layout">
          <ul className="metadata-candidate-list" aria-label="Кандидаты">
            {report.candidates.map((candidate) => (
              <li key={candidate.candidate_id}>
                <button type="button" className="metadata-candidate-card"
                  aria-pressed={selectedId === candidate.candidate_id}
                  onClick={() => setSelectedId(candidate.candidate_id)}>
                  <strong>{candidate.document_title}</strong>
                  <span>{candidate.document_number || candidate.version_id}</span>
                  <small>{candidate.model} · {new Date(candidate.created_at).toLocaleDateString("ru-RU")}</small>
                </button>
              </li>
            ))}
            {(offset > 0 || report.has_more) && (
              <li className="metadata-pagination">
                <button type="button" className="secondary" disabled={offset === 0}
                  onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}>Назад</button>
                <button type="button" className="secondary" disabled={!report.has_more}
                  onClick={() => setOffset((value) => value + PAGE_SIZE)}>Далее</button>
              </li>
            )}
          </ul>
          {selected && (
            <CandidateDetail key={selected.candidate_id} candidate={selected} queue={queue}
              onSessionExpired={onSessionExpired}
              onChanged={(nextQueue) => {
                setAttempt((value) => value + 1);
                if (nextQueue) switchQueue(nextQueue);
              }} />
          )}
        </div>
      )}
    </section>
  );
}

function CandidateDetail({ candidate, queue, onSessionExpired, onChanged }: {
  candidate: MetadataCandidate;
  queue: Queue;
  onSessionExpired: () => void;
  onChanged: (nextQueue?: Queue) => void;
}) {
  const [draft, setDraft] = useState<MetadataDraft>(() => candidate.reviewed_draft ?? candidate.draft);
  const [versions, setVersions] = useState<DocumentVersion[]>([]);
  const [versionError, setVersionError] = useState("");
  const [replacesVersionId, setReplacesVersionId] = useState("");
  const [note, setNote] = useState(candidate.decision_note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    if (!candidate.document_id) return;
    const request = new AbortController();
    getVersions(candidate.document_id, null, request.signal).then(
      (data) => {
        if (request.signal.aborted) return;
        setVersions(data);
        const suggested = draft.replaces.value;
        if (suggested && data.some((version) => version.version_id === suggested)) {
          setReplacesVersionId(suggested);
        }
      },
      (failure: unknown) => {
        if (request.signal.aborted) return;
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
        else setVersionError(errorText(failure));
      },
    );
    return () => request.abort();
  }, [candidate.document_id, candidate.version_id, onSessionExpired]);

  function updateField<K extends keyof MetadataDraft>(
    key: K,
    patch: Partial<MetadataField<NonNullable<MetadataDraft[K]["value"]>>>,
  ) {
    setDraft((previous) => ({
      ...previous,
      [key]: { ...previous[key], ...patch },
    }));
  }

  function withResolvedReplacement(): MetadataDraft {
    const original = draft.replaces;
    const value = replacesVersionId || null;
    const result: MetadataDraft = {
      ...draft,
      replaces: {
        ...original,
        value,
        confidence: value ? (original.confidence || 1) : 0,
        evidence_quote: value ? original.evidence_quote : null,
        page: value ? original.page : null,
      },
    };
    return Object.fromEntries(
      Object.entries(result).map(([key, field]) => [key, normalizedField(field)]),
    ) as MetadataDraft;
  }

  function isDraftValid(): boolean {
    const reviewed = withResolvedReplacement();
    return Object.values(reviewed).every((field) => field.value === null || (
      Boolean(field.evidence_quote?.trim()) && Number.isInteger(field.page) && (field.page ?? 0) >= 1
    ));
  }

  async function submitDecision(decision: "approve" | "reject") {
    if (busy) return;
    if (decision === "approve" && !isDraftValid()) {
      setError("Для каждого заполненного поля укажите дословную цитату и страницу.");
      return;
    }
    setBusy(true);
    setError("");
    setSuccess("");
    const request = new AbortController();
    try {
      await decideMetadataCandidate(
        candidate.candidate_id,
        decision,
        note,
        decision === "approve" ? withResolvedReplacement() : null,
        request.signal,
      );
      onChanged(decision === "approve" ? "approved" : "pending");
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  async function apply() {
    if (busy) return;
    setBusy(true);
    setError("");
    setSuccess("");
    const request = new AbortController();
    try {
      const result = await applyMetadataCandidate(candidate.candidate_id, request.signal);
      setSuccess("Метаданные применены " + new Date(result.applied_at).toLocaleString("ru-RU") + ".");
      onChanged("approved");
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  const sourceVersion = versions.find((version) => version.version_id === candidate.version_id);
  const sourcePage = draft.document_number.page ?? draft.effective_from.page ?? draft.replaces.page;
  const sourceUrl = sourceVersion
    ? sourceVersion.source_url + (sourcePage && sourceVersion.media_type === "application/pdf"
      ? "#page=" + sourcePage
      : "")
    : null;

  return (
    <article className="metadata-detail" aria-label="Проверка выбранного кандидата">
      <header className="metadata-document-heading">
        <div>
          <h3>{candidate.document_title}</h3>
          <p className="muted">Редакция {candidate.version_id} · {candidate.model}</p>
        </div>
        {sourceUrl && <a className="button secondary" href={sourceUrl} target="_blank" rel="noopener">Открыть оригинал</a>}
      </header>

      {versionError && <p className="problem" role="alert">{versionError}</p>}
      {error && <p className="problem" role="alert">{error}</p>}
      {success && <p className="metadata-success" role="status">{success}</p>}
      {queue === "approved" && <p className="muted metadata-review-note">
        Подтверждено{candidate.decided_at
          ? " " + new Date(candidate.decided_at).toLocaleString("ru-RU")
          : ""}{candidate.decision_note ? ". Пояснение: " + candidate.decision_note : "."}
      </p>}

      <form className="metadata-editor" onSubmit={(event) => {
        event.preventDefault();
        void submitDecision("approve");
      }}>
        <FieldEditor label="Тип документа" field={draft.document_type} disabled={queue === "approved"}
          onChange={(patch) => updateField("document_type", patch)} />
        <FieldEditor label="Номер документа" field={draft.document_number} disabled={queue === "approved"}
          onChange={(patch) => updateField("document_number", patch)} />
        <FieldEditor label="Действует с" field={draft.effective_from} type="date" disabled={queue === "approved"}
          onChange={(patch) => updateField("effective_from", patch)} />
        <FieldEditor label="Действует до" field={draft.effective_to} type="date" disabled={queue === "approved"}
          onChange={(patch) => updateField("effective_to", patch)} />
        <FieldEditor label="Статус документа" field={draft.status} type="status" disabled={queue === "approved"}
          onChange={(patch) => updateField("status", patch)} />

        <section className="metadata-field">
          <div className="metadata-field-heading">
            <h4>Заменяет редакцию</h4>
            <span className="metadata-confidence">Уверенность модели: {Math.round(draft.replaces.confidence * 100)}%</span>
          </div>
          <p className="muted">Предложение модели: {candidate.draft.replaces.value ?? "не найдено"}</p>
          <label>
            Связать с опубликованной редакцией
            <select value={replacesVersionId} disabled={queue === "approved"}
              onChange={(event) => setReplacesVersionId(event.target.value)}>
              <option value="">Не указывать связь</option>
              {versions.filter((version) => version.version_id !== candidate.version_id).map((version) => (
                <option key={version.version_id} value={version.version_id}>
                  {version.version_id} · {version.document_number || "без номера"}
                </option>
              ))}
            </select>
          </label>
          <EvidenceEditor field={draft.replaces} disabled={queue === "approved"}
            onChange={(patch) => updateField("replaces", patch)} />
        </section>

        {queue === "pending" && <label className="metadata-note">
          Пояснение к решению
          <textarea value={note} maxLength={2000} onChange={(event) => setNote(event.target.value)} />
        </label>}

        {queue === "pending" ? (
          <div className="metadata-actions">
            <button type="submit" className="primary" disabled={busy}>Подтвердить draft</button>
            <button type="button" className="secondary" disabled={busy}
              onClick={() => void submitDecision("reject")}>
              Отклонить
            </button>
          </div>
        ) : (
          <div className="metadata-actions">
            <button type="button" className="primary" disabled={busy || !candidate.reviewed_draft}
              onClick={() => void apply()}>
              Применить подтверждённые поля
            </button>
          </div>
        )}
      </form>
    </article>
  );
}

function FieldEditor<T extends string>({
  label,
  field,
  type = "text",
  disabled = false,
  onChange,
}: {
  label: string;
  field: MetadataField<T>;
  type?: "text" | "date" | "status";
  disabled?: boolean;
  onChange: (patch: Partial<MetadataField<T>>) => void;
}) {
  const input = type === "status" ? (
    <select value={field.value ?? ""} disabled={disabled}
      onChange={(event) => setValue(event.target.value || null)}>
      <option value="">Не найдено</option>
      {STATUS_OPTIONS.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
    </select>
  ) : (
    <input type={type} value={field.value ?? ""} disabled={disabled}
      onChange={(event) => setValue(event.target.value || null)} />
  );

  function setValue(value: string | null) {
    onChange({
      value: value as T | null,
      confidence: value ? (field.confidence || 1) : 0,
      evidence_quote: value ? field.evidence_quote : null,
      page: value ? field.page : null,
    });
  }

  return (
    <section className="metadata-field">
      <div className="metadata-field-heading">
        <h4>{label}</h4>
        <span className="metadata-confidence">Уверенность модели: {Math.round(field.confidence * 100)}%</span>
      </div>
      <label>{label}{input}</label>
      <EvidenceEditor field={field} disabled={disabled} onChange={onChange} />
    </section>
  );
}

function EvidenceEditor<T extends string>({ field, disabled = false, onChange }: {
  field: MetadataField<T>;
  disabled?: boolean;
  onChange: (patch: Partial<MetadataField<T>>) => void;
}) {
  return (
    <div className="metadata-evidence">
      <label>
        Дословная цитата
        <textarea value={field.evidence_quote ?? ""} maxLength={1200} disabled={disabled}
          onChange={(event) => onChange({ evidence_quote: event.target.value || null })} />
      </label>
      <label>
        Страница
        <input type="number" min={1} step={1} value={field.page ?? ""} disabled={disabled}
          onChange={(event) => onChange({ page: event.target.value ? Number(event.target.value) : null })} />
      </label>
    </div>
  );
}
