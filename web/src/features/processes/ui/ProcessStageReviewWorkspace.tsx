import { useEffect, useState } from "react";
import { ApiError, errorText } from "../../../shared/api/http";
import {
  decideProcessStageCandidate,
  getProcessStageCandidates,
  publishProcessStageCandidate,
  type ProcessStageCandidate,
  type ProcessStageDraft,
  type ProcessStageDrafts,
  type StageFact,
} from "../api/stages";

const PAGE_SIZE = 20;
type Queue = "pending" | "approved" | "rejected";
type FactListKey = Exclude<keyof ProcessStageDraft, "process_scope" | "stage_name" | "ambiguities">;

const FACT_LISTS: { key: FactListKey; label: string }[] = [
  { key: "responsible", label: "Ответственные" },
  { key: "participants", label: "Участники" },
  { key: "preconditions", label: "Предусловия" },
  { key: "inputs", label: "Входы и документы" },
  { key: "decision_or_transition", label: "Решение или переход" },
  { key: "outputs", label: "Результаты" },
  { key: "deadlines", label: "Сроки" },
  { key: "return_conditions", label: "Возвраты" },
  { key: "exceptions", label: "Исключения" },
];

export function ProcessStageReviewWorkspace({
  onSessionExpired,
}: {
  onSessionExpired: () => void;
}) {
  const [queue, setQueue] = useState<Queue>("pending");
  const [offset, setOffset] = useState(0);
  const [candidates, setCandidates] = useState<ProcessStageCandidate[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    setLoading(true);
    setError("");
    getProcessStageCandidates(queue, offset, PAGE_SIZE, request.signal).then(
      (report) => {
        setCandidates(report.candidates);
        setHasMore(report.has_more);
        setSelectedId((current) => report.candidates.some((item) => item.candidate_id === current)
          ? current
          : report.candidates[0]?.candidate_id ?? null);
      },
      (reason: unknown) => {
        if (request.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) {
          onSessionExpired();
          return;
        }
        setError(errorText(reason));
      },
    ).finally(() => {
      if (!request.signal.aborted) setLoading(false);
    });
    return () => request.abort();
  }, [queue, offset, refresh, onSessionExpired]);

  const selected = candidates.find((item) => item.candidate_id === selectedId) ?? null;
  const switchQueue = (next: Queue) => {
    setQueue(next);
    setOffset(0);
    setSelectedId(null);
  };

  return (
    <section className="metadata-workspace panel" aria-labelledby="process-stage-title">
      <header className="metadata-heading">
        <div>
          <p className="eyebrow">Процессы · экспертная проверка</p>
          <h2 id="process-stage-title">Черновики этапов процесса</h2>
          <p className="muted">Проверьте факты и цитаты. Подтверждение сохраняет review, но не публикует этап в активный граф.</p>
        </div>
        <div className="metadata-queues" aria-label="Очереди черновиков этапов">
          {(["pending", "approved", "rejected"] as Queue[]).map((item) => (
            <button key={item} type="button" className={queue === item ? "primary" : "secondary"}
              aria-pressed={queue === item} onClick={() => switchQueue(item)}>
              {item === "pending" ? "Ожидают" : item === "approved" ? "Проверены" : "Отклонены"}
            </button>
          ))}
        </div>
      </header>
      {error && <div className="metadata-error problem" role="alert">
        <span>{error}</span><button type="button" className="secondary" onClick={() => setRefresh((value) => value + 1)}>Повторить</button>
      </div>}
      {loading ? <p className="muted">Загружаем очередь…</p> : candidates.length === 0 ? (
        <p className="metadata-empty muted">В этой очереди пока нет черновиков.</p>
      ) : (
        <div className="metadata-layout">
          <ul className="metadata-candidate-list" aria-label="Черновики этапов">
            {candidates.map((candidate) => (
              <li key={candidate.candidate_id}>
                <button type="button" className="metadata-candidate-card" aria-pressed={candidate.candidate_id === selectedId}
                  onClick={() => setSelectedId(candidate.candidate_id)}>
                  <strong>{candidate.document_title || candidate.version_id}</strong>
                  <span>{candidate.drafts.stages.length} этапов · {candidate.parse_issues.length} проблем разбора</span>
                  <small>{new Date(candidate.created_at).toLocaleString()}</small>
                </button>
              </li>
            ))}
            <li className="metadata-pagination">
              <button type="button" className="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Назад</button>
              <button type="button" className="secondary" disabled={!hasMore} onClick={() => setOffset(offset + PAGE_SIZE)}>Далее</button>
            </li>
          </ul>
          {selected && <StageCandidateDetail key={selected.candidate_id} candidate={selected} queue={queue}
            onSessionExpired={onSessionExpired} onDecided={() => setRefresh((value) => value + 1)} />}
        </div>
      )}
    </section>
  );
}

function StageCandidateDetail({
  candidate,
  queue,
  onSessionExpired,
  onDecided,
}: {
  candidate: ProcessStageCandidate;
  queue: Queue;
  onSessionExpired: () => void;
  onDecided: () => void;
}) {
  const [draft, setDraft] = useState<ProcessStageDrafts>(structuredClone(
    candidate.reviewed_drafts ?? candidate.drafts,
  ));
  const [note, setNote] = useState(candidate.decision_note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const readonly = queue !== "pending";

  const updateStage = (index: number, update: (stage: ProcessStageDraft) => ProcessStageDraft) => {
    setDraft((previous) => {
      const next = structuredClone(previous);
      next.stages[index] = update(next.stages[index]);
      return next;
    });
  };

  const updateListFact = (stageIndex: number, key: FactListKey, factIndex: number, patch: Partial<StageFact>) => {
    updateStage(stageIndex, (stage) => ({
      ...stage,
      [key]: stage[key].map((fact, index) => index === factIndex ? { ...fact, ...patch } : fact),
    }));
  };

  const addListFact = (stageIndex: number, key: FactListKey, fact: StageFact) => {
    updateStage(stageIndex, (stage) => ({ ...stage, [key]: [...stage[key], fact] }));
  };

  const decide = async (decision: "approve" | "reject") => {
    const controller = new AbortController();
    setBusy(true);
    setError("");
    try {
      await decideProcessStageCandidate(
        candidate.candidate_id,
        decision,
        note,
        decision === "approve" ? draft : null,
        controller.signal,
      );
      onDecided();
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired();
      else setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  };

  const publish = async () => {
    const controller = new AbortController();
    setBusy(true);
    setError("");
    setSuccess("");
    try {
      const result = await publishProcessStageCandidate(candidate.candidate_id, controller.signal);
      setSuccess(`Опубликован процесс: ${result.stages} этапов.`);
      onDecided();
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired();
      else setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <article className="metadata-detail" aria-label="Проверка выбранного черновика этапов">
      <header className="metadata-document-heading">
        <div><p className="eyebrow">{candidate.version_id} · {candidate.model}</p>
          <h3>{candidate.document_title || candidate.document_id || candidate.version_id}</h3>
        </div>
        <small>SHA-256: {candidate.source_sha256.slice(0, 12)}…</small>
      </header>
      {error && <p className="problem" role="alert">{error}</p>}
      {success && <p className="metadata-success" role="status">{success}</p>}
      {candidate.parse_issues.length > 0 && <section className="metadata-field" aria-label="Проблемы разбора">
        <h4>Пункты, требующие внимания</h4>
        {candidate.parse_issues.map((issue, index) => <p key={`${issue.code}-${index}`}>
          <strong>{issue.code}</strong>: {issue.detail}{issue.page ? ` · стр. ${issue.page}` : ""}
        </p>)}
      </section>}
      {draft.stages.length === 0 && <p className="problem">Этапы не извлечены. Такой черновик нельзя подтвердить.</p>}
      <div className="metadata-editor">
        {draft.stages.map((stage, stageIndex) => (
          <section className="metadata-field" key={`${stage.stage_name.evidence.section}-${stage.stage_name.evidence.part}`}>
            <div className="metadata-field-heading"><h4>Этап {stageIndex + 1}</h4>
              <span className="metadata-confidence">Пункт {stage.stage_name.evidence.section}{stage.stage_name.evidence.part > 1 ? `, фрагмент ${stage.stage_name.evidence.part}` : ""}</span>
            </div>
            <FactEditor label="Название этапа" fact={stage.stage_name} readonly={readonly}
              onChange={(value) => updateStage(stageIndex, (current) => ({ ...current, stage_name: value }))} />
            {stage.process_scope && <FactEditor label="Область процесса" fact={stage.process_scope} readonly={readonly}
              onChange={(value) => updateStage(stageIndex, (current) => ({ ...current, process_scope: value }))} />}
            {FACT_LISTS.map(({ key, label }) => (
              <FactList key={key} label={label} facts={stage[key]} readonly={readonly}
                versionId={candidate.version_id}
                onChange={(factIndex, patch) => updateListFact(stageIndex, key, factIndex, patch)}
                onAdd={(fact) => addListFact(stageIndex, key, fact)} />
            ))}
            {stage.ambiguities.length > 0 && <div className="metadata-evidence"><strong>Неоднозначности</strong>
              <ul>{stage.ambiguities.map((item, index) => <li key={index}>{item}</li>)}</ul>
            </div>}
          </section>
        ))}
        {draft.unmapped_paragraphs.map((item, index) => <section className="metadata-field" key={`unmapped-${index}`}>
          <h4>Не классифицированный пункт {item.evidence.section}</h4>
          <p>{item.reason}</p><blockquote>{item.evidence.source_quote}</blockquote>
        </section>)}
      </div>
      {readonly ? <>
        <p className="metadata-review-note muted">
          {candidate.state === "approved" ? "Проверено экспертом" : "Отклонено экспертом"}
          {candidate.decided_by ? ` · ${candidate.decided_by}` : ""}
          {candidate.decision_note ? ` · ${candidate.decision_note}` : ""}
        </p>
        {queue === "approved" && (candidate.graph_published
          ? <p className="metadata-success">Этапы опубликованы в графе процесса.</p>
          : <div className="metadata-actions"><button type="button" className="primary" disabled={busy}
            onClick={() => void publish()}>Опубликовать в граф</button></div>)}
      </> : <>
        <label className="metadata-note">Комментарий эксперта
          <textarea value={note} maxLength={2000} onChange={(event) => setNote(event.target.value)} rows={3} />
        </label>
        <div className="metadata-actions">
          <button type="button" className="secondary" disabled={busy} onClick={() => void decide("reject")}>Отклонить</button>
          <button type="button" className="primary" disabled={busy || draft.stages.length === 0} onClick={() => void decide("approve")}>Подтвердить черновик</button>
        </div>
      </>}
    </article>
  );
}

function FactList({
  label,
  facts,
  readonly,
  versionId,
  onChange,
  onAdd,
}: {
  label: string;
  facts: StageFact[];
  readonly: boolean;
  versionId: string;
  onChange: (index: number, patch: Partial<StageFact>) => void;
  onAdd: (fact: StageFact) => void;
}) {
  const [value, setValue] = useState("");
  const [section, setSection] = useState("");
  const [part, setPart] = useState("1");
  const [page, setPage] = useState("");
  const [quote, setQuote] = useState("");
  const add = () => {
    const sectionValue = section.trim();
    const quoteValue = quote.trim();
    if (!value.trim() || !sectionValue || !quoteValue || !Number.isInteger(Number(part)) || Number(part) < 1) return;
    onAdd({
      value: value.trim(),
      confidence: 1,
      evidence: {
        version_id: versionId,
        section: sectionValue,
        part: Number(part),
        page: page.trim() ? Number(page) : null,
        source_quote: quoteValue,
      },
    });
    setValue(""); setSection(""); setPart("1"); setPage(""); setQuote("");
  };
  return <div className="metadata-evidence"><strong>{label}</strong>
    {facts.length === 0 ? <p className="muted">Не извлечено</p> : facts.map((fact, index) => (
      <FactEditor key={`${fact.evidence.section}-${fact.evidence.part}-${index}`} label={`${label} ${index + 1}`}
        fact={fact} readonly={readonly} onChange={(updated) => onChange(index, updated)} />
    ))}
    {!readonly && <details className="metadata-add-fact">
      <summary>Добавить проверенный факт</summary>
      <label>Значение<input value={value} onChange={(event) => setValue(event.target.value)} /></label>
      <label>Номер пункта<input value={section} onChange={(event) => setSection(event.target.value)} /></label>
      <label>Фрагмент<input type="number" min="1" value={part} onChange={(event) => setPart(event.target.value)} /></label>
      <label>Страница, если известна<input type="number" min="1" value={page} onChange={(event) => setPage(event.target.value)} /></label>
      <label>Точная цитата из источника<textarea value={quote} onChange={(event) => setQuote(event.target.value)} rows={3} /></label>
      <button type="button" className="secondary" onClick={add}>Добавить</button>
    </details>}
  </div>;
}

function FactEditor({
  label,
  fact,
  readonly,
  onChange,
}: {
  label: string;
  fact: StageFact;
  readonly: boolean;
  onChange: (value: StageFact) => void;
}) {
  return <div className="metadata-evidence">
    <label>{label}
      <textarea value={fact.value} readOnly={readonly} onChange={(event) => onChange({ ...fact, value: event.target.value })} rows={2} />
    </label>
    <small className="muted">Уверенность {Math.round(fact.confidence * 100)}% · пункт {fact.evidence.section}
      {fact.evidence.page ? ` · стр. ${fact.evidence.page}` : ""}</small>
    {readonly ? <blockquote>{fact.evidence.source_quote}</blockquote> : <>
      <label>Номер пункта<input value={fact.evidence.section} onChange={(event) => onChange({
        ...fact,
        evidence: { ...fact.evidence, section: event.target.value },
      })} /></label>
      <label>Фрагмент<input type="number" min="1" value={fact.evidence.part} onChange={(event) => onChange({
        ...fact,
        evidence: { ...fact.evidence, part: Number(event.target.value) },
      })} /></label>
      <label>Страница, если известна<input type="number" min="1" value={fact.evidence.page ?? ""} onChange={(event) => onChange({
        ...fact,
        evidence: { ...fact.evidence, page: event.target.value ? Number(event.target.value) : null },
      })} /></label>
      <label>Точная цитата
        <textarea value={fact.evidence.source_quote} onChange={(event) => onChange({
          ...fact,
          evidence: { ...fact.evidence, source_quote: event.target.value },
        })} rows={3} />
      </label>
    </>}
  </div>;
}
