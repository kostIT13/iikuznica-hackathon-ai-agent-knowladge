import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Citation } from "../../../entities/citation";
import type { Profile } from "../../../entities/session";
import { ApiError, errorText } from "../../../shared/api/http";
import { getCitation } from "../../sources/api/citations";
import { formatDate, formatPeriod, locatorLabel } from "../../sources/model/format";
import { analyzeContract, type ContractReviewReport, type ReviewStatus } from "../api/review";

const STATUS: Record<ReviewStatus, { label: string; description: string }> = {
  compliant: { label: "Точное совпадение", description: "Текст пункта полностью совпал с выдержкой из правила." },
  deviation: { label: "Числовое расхождение", description: "Текст совпадает, но числовые значения различаются." },
  not_verifiable: { label: "Нужно проверить", description: "Автоматически подтвердить соответствие или нарушение нельзя." },
};

function localDate(): string {
  const today = new Date();
  return `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
}

export function ContractReviewWorkspace({
  profile,
  onSessionExpired,
}: {
  profile: Profile;
  onSessionExpired: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [asOf, setAsOf] = useState(localDate);
  const [report, setReport] = useState<ContractReviewReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState("");
  const [citations, setCitations] = useState<Record<string, Citation>>({});
  const [loadingCitation, setLoadingCitation] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  const chooseFile = (selected: File | null) => {
    controller.current?.abort();
    controller.current = null;
    setFile(selected);
    setLoading(false);
    setLoadingCitation(null);
    setReport(null);
    setCitations({});
    setProblem("");
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!file || loading) return;
    const extension = file.name.toLowerCase().split(".").at(-1);
    if (!extension || !["docx", "pdf"].includes(extension)) {
      setProblem("Поддерживаются только файлы DOCX и PDF.");
      return;
    }
    if (file.size < 1 || file.size > 25 * 1024 * 1024) {
      setProblem("Размер файла должен быть не больше 25 МБ.");
      return;
    }
    controller.current?.abort();
    const active = new AbortController();
    controller.current = active;
    setLoading(true);
    setProblem("");
    setReport(null);
    setCitations({});
    try {
      const result = await analyzeContract(file, asOf, active.signal);
      if (!active.signal.aborted) setReport(result);
    } catch (error) {
      if (active.signal.aborted) return;
      setProblem(errorText(error));
      if (error instanceof ApiError && error.status === 401) onSessionExpired();
    } finally {
      if (controller.current === active) {
        controller.current = null;
        setLoading(false);
      }
    }
  };

  const loadCitation = async (id: string) => {
    if (citations[id] || loadingCitation) return;
    const active = new AbortController();
    controller.current = active;
    setLoadingCitation(id);
    try {
      const result = await getCitation(id, active.signal);
      if (!active.signal.aborted) setCitations((current) => ({ ...current, [id]: result }));
    } catch (error) {
      if (active.signal.aborted) return;
      setProblem(errorText(error));
      if (error instanceof ApiError && error.status === 401) onSessionExpired();
    } finally {
      if (controller.current === active) {
        controller.current = null;
        setLoadingCitation(null);
      }
    }
  };

  const cancelActive = () => {
    controller.current?.abort();
    controller.current = null;
    setLoading(false);
    setLoadingCitation(null);
  };

  const downloadReport = () => {
    if (!report) return;
    const fileUrl = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    const link = document.createElement("a");
    link.href = fileUrl;
    link.download = `contract-review-${report.as_of}.json`;
    link.click();
    URL.revokeObjectURL(fileUrl);
  };

  return (
    <section className="contract-review panel" aria-labelledby="contract-review-title">
      <header className="panel-heading">
        <div>
          <p className="eyebrow">Сверка с регламентом</p>
          <h2 id="contract-review-title">Проверка проекта договора</h2>
          <p className="muted">Файл обрабатывается временно. Результат не сохраняется и будет потерян при обновлении страницы.</p>
        </div>
        <span className="profile">{profile === "employee" ? "Сотрудник" : "Специалист"}</span>
      </header>

      <form className="contract-review-form" onSubmit={(event) => void submit(event)}>
        <label className="field-label" htmlFor="contract-review-file">Проект договора (DOCX или PDF, до 25 МБ)</label>
        <input id="contract-review-file" type="file" accept=".docx,.pdf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={(event) => chooseFile(event.target.files?.[0] ?? null)} />
        {file && <p className="muted">{file.name} · {(file.size / (1024 * 1024)).toFixed(2)} МБ</p>}
        <label className="field-label" htmlFor="contract-review-date">Проверить на дату</label>
        <input id="contract-review-date" type="date" value={asOf} onChange={(event) => {
          cancelActive();
          setAsOf(event.target.value);
          setReport(null);
          setCitations({});
        }} />
        <div className="contract-review-actions">
          <button className="primary" type="submit" disabled={!file || loading}>
            {loading ? "Извлекаем текст и ищем правила…" : "Проверить договор"}
          </button>
          {loading && <button className="secondary" type="button" onClick={cancelActive}>Отменить</button>}
        </div>
      </form>
      {problem && <p className="problem" role="alert">{problem}</p>}

      {report && <section className="review-report" aria-live="polite">
        <header className="review-report-heading">
          <div>
            <h3>Результат проверки</h3>
            <p className="muted">На {formatDate(report.as_of)} · {report.findings.length} фрагментов · профиль «{profile === "employee" ? "Сотрудник" : "Специалист"}»</p>
            <p className="muted">{report.contract_name}</p>
          </div>
          <div className="contract-report-actions">
            <button className="secondary" type="button" onClick={downloadReport}>Скачать JSON</button>
            <button className="secondary" type="button" onClick={() => { setReport(null); setCitations({}); }}>Закрыть отчёт</button>
          </div>
        </header>
        <p className="review-scope-note">Проверка консервативная: точное текстовое совпадение и расхождение чисел — автоматические результаты. Остальные формулировки требуют экспертной проверки. Числовое расхождение само по себе не является юридическим заключением.</p>
        <div className="review-findings">
          {report.findings.map((finding, index) => <article className={`review-finding review-finding--${finding.status}`} key={finding.finding_id}>
            <header className="review-finding-heading">
              <span className="review-number">{index + 1}</span>
              <div><h4>{finding.requirement}</h4><span className={`review-status review-status--${finding.status}`}>{STATUS[finding.status].label}</span></div>
            </header>
            <p>{finding.explanation}</p>
            <p className="review-status-explainer">{STATUS[finding.status].description}</p>
            <div className="review-evidence-grid">
              <Evidence title="В проекте договора" items={finding.contract_evidence.map((item) => ({ locator: item.locator, quote: item.quote }))} />
              <section className="review-evidence">
                <h5>В опубликованном регламенте</h5>
                {finding.policy_evidence.length ? finding.policy_evidence.map((item) => {
                  const citation = citations[item.chunk_id];
                  return <div className="review-policy-evidence" key={item.chunk_id}>
                    <p className="review-evidence-locator">{item.locator} · редакция {item.version_id}</p>
                    <blockquote>{item.quote}</blockquote>
                    {citation ? <div className="review-policy-source">
                      <p><strong>{citation.document_number ?? citation.document_title}</strong> · {locatorLabel(citation.locator)}</p>
                      <p className="muted">{formatPeriod(citation.effective_from, citation.effective_to)}</p>
                      <a href={citation.source_url} target="_blank" rel="noreferrer">Открыть источник</a>
                    </div> : <button type="button" className="text-button" disabled={loadingCitation === item.chunk_id}
                      onClick={() => void loadCitation(item.chunk_id)}>{loadingCitation === item.chunk_id ? "Проверяем доступ…" : "Показать источник"}</button>}
                  </div>;
                }) : <p className="muted">Не найдено доступного положения для сравнения.</p>}
              </section>
            </div>
            {finding.limitation && <p className="review-limitation"><strong>Ограничение:</strong> {finding.limitation}</p>}
          </article>)}
        </div>
        <p className="muted">ID отчёта {report.review_id} · отчёт доступен только в текущей сессии браузера.</p>
      </section>}
    </section>
  );
}

function Evidence({ title, items }: { title: string; items: { locator: string; quote: string }[] }) {
  return <section className="review-evidence">
    <h5>{title}</h5>
    {items.length ? items.map((item, index) => <div className="review-source-quote" key={`${item.locator}-${index}`}>
      <p className="review-evidence-locator">{item.locator}</p>
      <blockquote>{item.quote}</blockquote>
    </div>) : <p className="muted">Нет цитаты.</p>}
  </section>;
}
