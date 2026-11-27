import { useEffect, useMemo, useRef, useState } from "react";
import { locatorLabel } from "../../sources/model/format";
import type { Profile } from "../../../entities/session";
import { ApiError, errorText } from "../../../shared/api/http";
import { getProcessJourney, getPublishedProcesses, type ProcessJourney, type PublishedProcess } from "../api/wizard";

const FACT_LABELS: Record<string, string> = {
  responsible: "Ответственные",
  participants: "Участники",
  preconditions: "Условия",
  inputs: "Что подготовить",
  decision_or_transition: "Решение или переход",
  outputs: "Результат этапа",
  deadlines: "Сроки",
  return_conditions: "Условия возврата",
  exceptions: "Исключения",
};

function localDate(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

export function ProcessWizardWorkspace({
  profile,
  onSessionExpired,
}: {
  profile: Profile;
  onSessionExpired: () => void;
}) {
  const [asOf, setAsOf] = useState(localDate);
  const [processes, setProcesses] = useState<PublishedProcess[]>([]);
  const [selected, setSelected] = useState<string>("");
  const [journey, setJourney] = useState<ProcessJourney | null>(null);
  const [stepIndex, setStepIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const journeyController = useRef<AbortController | null>(null);
  const current = journey?.steps[stepIndex];
  const factKeys = useMemo(() => Object.keys(current?.facts ?? {}), [current]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setSelected("");
    setJourney(null);
    setProcesses([]);
    journeyController.current?.abort();
    void getPublishedProcesses(asOf, controller.signal).then((result) => {
      if (!controller.signal.aborted) setProcesses(result);
    }).catch((reason: unknown) => {
      if (controller.signal.aborted) return;
      if (reason instanceof DOMException && reason.name === "AbortError") return;
      setError(errorText(reason));
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired();
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => { controller.abort(); journeyController.current?.abort(); };
  }, [asOf, attempt, onSessionExpired]);

  const open = (process: PublishedProcess) => {
    setSelected(`${process.process_id}:${process.scope}`);
    setJourney(null);
    setStepIndex(0);
    setLoading(true);
    setError("");
    journeyController.current?.abort();
    const controller = new AbortController();
    journeyController.current = controller;
    void getProcessJourney(process.process_id, asOf, process.scope, controller.signal).then((result) => {
      if (!controller.signal.aborted) setJourney(result);
    }).catch((reason: unknown) => {
      if (controller.signal.aborted) return;
      setError(errorText(reason));
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired();
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
  };

  return (
    <section className="panel process-wizard" aria-labelledby="process-wizard-title">
      <header className="panel-heading">
        <div>
          <p className="eyebrow">Мастер процесса</p>
          <h2 id="process-wizard-title">Пройдите процесс по этапам</h2>
          <p className="muted">Показываем только опубликованные и доступные вам регламенты на выбранную дату.</p>
        </div>
        <label className="field-label">На дату
          <input type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} />
        </label>
      </header>
      {error && <div className="process-error problem" role="alert"><span>{error}</span>
        <button type="button" className="secondary" onClick={() => setAttempt((value) => value + 1)}>Повторить</button>
      </div>}
      {loading && <p className="muted" role="status">Загружаем доступные процессы…</p>}
      {!loading && !error && processes.length === 0 && <p className="muted">На эту дату нет опубликованных процессов, доступных профилю «{profile === "employee" ? "Сотрудник" : "Специалист"}».</p>}
      {!journey && processes.length > 0 && <div className="process-options" aria-label="Доступные процессы">
        {processes.map((process) => <button key={`${process.process_id}:${process.scope}`} type="button"
          className={selected === `${process.process_id}:${process.scope}` ? "primary" : "secondary"}
          aria-pressed={selected === `${process.process_id}:${process.scope}`} onClick={() => open(process)}>
          <strong>{process.name}</strong><span>{process.source_title} · {process.stages} этапов · редакция {process.version_id}</span>
        </button>)}
      </div>}
      {journey && current && <>
        <div className="process-progress" aria-live="polite">Этап {stepIndex + 1} из {journey.steps.length} · {journey.name}</div>
        <article className="process-step panel">
          <h3>{current.name}</h3>
          {factKeys.map((key) => <section className="process-fact" key={key}>
            <h4>{FACT_LABELS[key] ?? key}</h4>
            <ul>{current.facts[key].map((fact, index) => <li key={`${key}-${index}`}>{fact}</li>)}</ul>
          </section>)}
          <div className="process-citations">
            <h4>Основание в регламенте</h4>
            {current.citations.map((citation) => <a className="process-citation" key={citation.chunk_id}
              href={citation.source_url} target="_blank" rel="noreferrer">
              <strong>{citation.document_number ?? citation.document_title}</strong>
              <span>{locatorLabel(citation.locator)}</span>
              <q>{citation.excerpt}</q>
            </a>)}
          </div>
        </article>
        <footer className="process-navigation">
          <button type="button" className="secondary" disabled={stepIndex === 0}
            onClick={() => setStepIndex((value) => Math.max(0, value - 1))}>Назад</button>
          <button type="button" className="primary" disabled={stepIndex === journey.steps.length - 1}
            onClick={() => setStepIndex((value) => Math.min(journey.steps.length - 1, value + 1))}>
            {stepIndex === journey.steps.length - 1 ? "Процесс завершён" : "Следующий этап"}
          </button>
        </footer>
      </>}
    </section>
  );
}
