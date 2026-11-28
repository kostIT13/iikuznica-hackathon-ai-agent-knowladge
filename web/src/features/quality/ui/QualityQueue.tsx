import { useEffect, useState } from "react";
import type { Citation } from "../../../entities/citation";
import type { Profile } from "../../../entities/session";
import { ApiError, errorText } from "../../../shared/api/http";
import { getCitation } from "../../sources/api/citations";
import {
  dismissQualityIssue,
  findQualityEvidence,
  getQualityIssues,
  getVerifiedAnswers,
  publishQualityAnswer,
  reviewVerifiedAnswer,
  reviseVerifiedAnswer,
  retireVerifiedAnswer,
  type QualityIssue,
  type QualityIssueReport,
  type VerifiedAnswer,
} from "../api/issues";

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
  const [success, setSuccess] = useState("");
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
  const groupedIssues = groupQualityIssues(report.issues);

  return (
    <section className="panel" aria-labelledby="quality-title">
      <h2 id="quality-title">Очередь вопросов без ответа</h2>
      <p className="muted">Ответ публикуется только с действующими цитатами, доступными выбранным профилям. Повторный точный вопрос получит эту проверенную формулировку.</p>
      <p className="muted quality-grouping-note">Одинаковые вопросы с одной причиной сгруппированы; счётчик показывает число открытых обращений.</p>
      {success && <p className="metadata-success" role="status">{success}</p>}
      {groupedIssues.length ? (
        <ul className="version-list">
          {groupedIssues.map(({ issue, count }) => (
            <IssueCard
              key={issue.id}
              issue={issue}
              repeatCount={count}
              onPublished={() => {
                setSuccess("Проверенный ответ опубликован.");
                setAttempt((value) => value + 1);
              }}
              onSessionExpired={onSessionExpired}
              onDismissed={() => {
                setSuccess("Вопрос закрыт с комментарием в журнале.");
                setAttempt((value) => value + 1);
              }}
            />
          ))}
        </ul>
      ) : <p className="muted">Очередь пока пуста.</p>}
      {(offset > 0 || report.has_more) && (
        <nav className="version-actions" aria-label="Страницы очереди">
          <button type="button" className="secondary" disabled={offset === 0} onClick={() => setOffset((value) => value - PAGE_SIZE)}>Назад</button>
          <button type="button" className="secondary" disabled={!report.has_more} onClick={() => setOffset((value) => value + PAGE_SIZE)}>Далее</button>
        </nav>
      )}
      <VerifiedAnswerList onSessionExpired={onSessionExpired} />
    </section>
  );
}

function IssueCard({ issue, repeatCount, onPublished, onSessionExpired, onDismissed }: {
  issue: QualityIssue;
  repeatCount: number;
  onPublished: () => void;
  onSessionExpired: () => void;
  onDismissed: () => void;
}) {
  const [query, setQuery] = useState(issue.question);
  const [answer, setAnswer] = useState("");
  const [citations, setCitations] = useState<Citation[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>(["employee"]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [closureReason, setClosureReason] = useState("");

  useEffect(() => {
    if (!issue.source_chunk_ids.length) return;
    const request = new AbortController();
    Promise.all(issue.source_chunk_ids.map((id) => getCitation(id, request.signal))).then(
      (items) => {
        if (!request.signal.aborted) {
          setCitations(items);
          setSelectedIds(items.map((item) => item.chunk_id));
        }
      },
      (failure: unknown) => {
        if (request.signal.aborted) return;
        if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      },
    );
    return () => request.abort();
  }, [issue.source_chunk_ids, onSessionExpired]);

  async function searchEvidence(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const results = await findQualityEvidence(query, new AbortController().signal);
      setCitations((previous) => mergeCitations(previous, results));
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  async function publish(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await publishQualityAnswer(issue.id, { answer, citation_ids: selectedIds, profiles });
      onPublished();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  async function dismiss() {
    setBusy(true);
    setError("");
    try {
      await dismissQualityIssue(issue.id, closureReason);
      onDismissed();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  function toggleProfile(profile: Profile) {
    setProfiles((current) => current.includes(profile)
      ? current.filter((item) => item !== profile)
      : [...current, profile]);
  }

  function toggleCitation(id: string) {
    setSelectedIds((current) => current.includes(id)
      ? current.filter((item) => item !== id)
      : [...current, id]);
  }

  return (
    <li className="version-card quality-issue">
      <div className="quality-issue-heading">
        <strong>{reasonLabels[issue.reason]}</strong>
        {repeatCount > 1 && <span className="quality-repeat-count">{repeatCount} одинаковых обращений</span>}
      </div>
      <p className="quality-question">{issue.question}</p>
      <time className="muted" dateTime={issue.created_at}>{dateTime.format(new Date(issue.created_at))}</time>
      <form onSubmit={searchEvidence} className="quality-evidence-search">
        <label>Найти основания в документах
          <input minLength={3} maxLength={500} value={query} onChange={(event) => setQuery(event.target.value)} required />
        </label>
        <button type="submit" className="secondary" disabled={busy}>Найти цитаты</button>
      </form>
      <details>
        <summary>Закрыть вопрос без публикации ответа</summary>
        <label>Причина закрытия
          <textarea minLength={5} maxLength={1000} rows={2} value={closureReason} onChange={(event) => setClosureReason(event.target.value)} />
        </label>
        <button type="button" className="secondary" disabled={busy || closureReason.trim().length < 5} onClick={() => void dismiss()}>Закрыть с причиной</button>
      </details>
      {citations.length > 0 && (
        <fieldset className="quality-evidence-list">
          <legend>Выберите цитаты, подтверждающие ответ</legend>
          {citations.map((citation) => (
            <label className="quality-evidence" key={citation.chunk_id}>
              <input type="checkbox" checked={selectedIds.includes(citation.chunk_id)} onChange={() => toggleCitation(citation.chunk_id)} />
              <span>
                <strong>{citation.document_number ?? citation.document_title}</strong>
                <small className="muted">{citation.locator.kind === "page" ? `Страница ${citation.locator.page}` : `Пункт ${citation.locator.section}`}</small>
                <span>{citation.excerpt}</span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      <form onSubmit={publish} className="quality-answer-form">
        <label>Ответ эксперта
          <textarea minLength={5} maxLength={5000} rows={4} value={answer} onChange={(event) => setAnswer(event.target.value)} required />
        </label>
        <fieldset>
          <legend>Кому будет доступен ответ</legend>
          {(["employee", "specialist"] as const).map((profile) => (
            <label key={profile}>
              <input type="checkbox" checked={profiles.includes(profile)} onChange={() => toggleProfile(profile)} />
              {profile === "employee" ? "Сотруднику" : "Специалисту"}
            </label>
          ))}
        </fieldset>
        {error && <p className="problem" role="alert">{error}</p>}
        <button type="submit" className="primary" disabled={busy || !selectedIds.length || !profiles.length}>
          {busy ? "Сохраняем…" : "Подтвердить и опубликовать"}
        </button>
      </form>
    </li>
  );
}

function VerifiedAnswerList({ onSessionExpired }: { onSessionExpired: () => void }) {
  const [items, setItems] = useState<VerifiedAnswer[] | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [reason, setReason] = useState<Record<string, string>>({});
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");

  useEffect(() => {
    const request = new AbortController();
    setItems(null);
    getVerifiedAnswers(request.signal).then((result) => {
      if (!request.signal.aborted) { setItems(result); setError(""); }
    }, (failure: unknown) => {
      if (request.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    });
    return () => request.abort();
  }, [attempt, onSessionExpired]);

  async function retire(item: VerifiedAnswer) {
    setBusy(item.id);
    setError("");
    try {
      await retireVerifiedAnswer(item.id, reason[item.id] ?? "");
      setAttempt((value) => value + 1);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally { setBusy(""); }
  }

  async function review(item: VerifiedAnswer) {
    setBusy(item.id);
    setError("");
    try {
      await reviewVerifiedAnswer(item.id);
      setAttempt((value) => value + 1);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally { setBusy(""); }
  }

  async function revise(item: VerifiedAnswer) {
    setBusy(item.id);
    setError("");
    try {
      await reviseVerifiedAnswer(item.id, drafts[item.id] ?? item.answer);
      setAttempt((value) => value + 1);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) onSessionExpired();
      else setError(errorText(failure));
    } finally { setBusy(""); }
  }

  return (
    <section className="quality-verified" aria-labelledby="verified-answers-title">
      <h3 id="verified-answers-title">Опубликованные ответы</h3>
      <p className="muted">Ответ перестаёт использоваться после даты пересмотра (90 дней) или снятия с публикации. Эксперт может продлить срок после проверки действующих цитат; если цитата станет недействующей раньше, поиск исключит ответ автоматически.</p>
      {error && <p className="problem" role="alert">{error}</p>}
      {!items ? <p className="muted" role="status">Загружаем ответы…</p> : items.length === 0 ? <p className="muted">Нет ответов, ожидающих пересмотра.</p> : (
        <ul className="version-list">
          {items.map((item) => (
            <li className="version-card" key={item.id}>
              <strong>{item.question} · редакция {item.revision_number}</strong>
              <label>Текст следующей редакции
                <textarea minLength={5} maxLength={5000} rows={4} value={drafts[item.id] ?? item.answer} onChange={(event) => setDrafts((current) => ({ ...current, [item.id]: event.target.value }))} />
              </label>
              <button type="button" className="secondary" disabled={busy === item.id || (drafts[item.id] ?? item.answer).trim().length < 5} onClick={() => void revise(item)}>{busy === item.id ? "Публикуем…" : "Опубликовать новую редакцию"}</button>
              <p className="muted">Пересмотреть до: {item.review_due} · Доступ: {item.profiles.join(", ")}</p>
              <button type="button" className="secondary" disabled={busy === item.id} onClick={() => void review(item)}>{busy === item.id ? "Проверяем…" : "Проверить и продлить на 90 дней"}</button>
              <label>Причина снятия с публикации
                <textarea minLength={5} maxLength={1000} rows={2} value={reason[item.id] ?? ""} onChange={(event) => setReason((current) => ({ ...current, [item.id]: event.target.value }))} />
              </label>
              <button type="button" className="secondary" disabled={busy === item.id || (reason[item.id] ?? "").trim().length < 5} onClick={() => void retire(item)}>{busy === item.id ? "Снимаем…" : "Снять с публикации"}</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function mergeCitations(current: Citation[], incoming: Citation[]): Citation[] {
  const byId = new Map(current.map((citation) => [citation.chunk_id, citation]));
  for (const citation of incoming) byId.set(citation.chunk_id, citation);
  return [...byId.values()];
}

function groupQualityIssues(issues: QualityIssue[]): { issue: QualityIssue; count: number }[] {
  const groups = new Map<string, QualityIssue[]>();
  for (const issue of issues) {
    const normalizedQuestion = issue.question.normalize("NFKC").replace(/\s+/g, " ").trim().toLocaleLowerCase("ru-RU");
    const key = `${issue.reason}:${normalizedQuestion}`;
    groups.set(key, [...(groups.get(key) ?? []), issue]);
  }

  return [...groups.values()].map((group) => {
    const latest = group.reduce((current, candidate) =>
      Date.parse(candidate.created_at) > Date.parse(current.created_at) ? candidate : current,
    );
    return {
      issue: {
        ...latest,
        source_chunk_ids: [...new Set(group.flatMap((item) => item.source_chunk_ids))],
      },
      count: group.length,
    };
  });
}
