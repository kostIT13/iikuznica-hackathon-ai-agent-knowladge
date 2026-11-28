import { useEffect, useRef, useState, type FormEvent } from "react";
import { formatDate, locatorLabel } from "../../sources/model/format";
import { SourcePanel } from "../../sources/ui/SourcePanel";
import { cancelChatRun, sendChat } from "../api/chat";
import type { ChatRequest, Result, Stage } from "../../../entities/chat";
import { ApiError, errorText } from "../../../shared/api/http";
import { formatRubles } from "../model/format";
import { SignatoryTrace } from "./SignatoryTrace";
import { RunRating } from "../../feedback/ui/RunRating";

const EXAMPLE = "Кто подписывает агентский договор для ООО «Альфа»?";
const STAGES: Record<Stage, string> = {
  routing: "Определяем параметры вопроса…",
  retrieving: "Ищем источники…",
  checking_versions: "Проверяем редакции…",
  generating: "Готовим ответ…",
};
type ReplayQuestion = { text: string; clarificationValue?: string };
type Submission = {
  message: ChatRequest;
  text: string;
  question: ReplayQuestion;
  replayClarificationId?: string;
};
type Turn = { text: string; question: ReplayQuestion; result: Result };
type SourceSelection = { id: string; asOf: string; question: ReplayQuestion };

export function ChatWorkspace({ onSessionExpired, onActivity }: {
  onSessionExpired: () => void;
  onActivity: () => void;
}) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [date, setDate] = useState("");
  const [clarificationValue, setClarificationValue] = useState("");
  const [selection, setSelection] = useState<SourceSelection | null>(null);
  const [dismissed, setDismissed] = useState<string | null>(null);
  const [pending, setPending] = useState<Submission | null>(null);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [stage, setStage] = useState<Stage | null>(null);
  const [streamedAnswer, setStreamedAnswer] = useState("");
  const [problem, setProblem] = useState("");
  const [retry, setRetry] = useState<Submission | null>(null);
  const controller = useRef<AbortController | null>(null);
  const latestTurn = turns.at(-1);
  const latest = latestTurn?.result;
  const clarification = latest?.status === "needs_clarification" && latest.run_id !== dismissed
    ? latest.clarification
    : null;

  useEffect(() => () => controller.current?.abort(), []);

  async function submit(submission: Submission) {
    if (controller.current) return;
    const request = new AbortController();
    controller.current = request;
    setPending(submission);
    setActiveRunId(null);
    setStage(null);
    setStreamedAnswer("");
    setRetry(null);
    setProblem("");
    setSelection(null);
    try {
      let result = await sendChat(
        submission.message,
        request.signal,
        setStage,
        (run) => setActiveRunId(run.run_id),
        (delta) => setStreamedAnswer((current) => current ? `${current} ${delta.text}` : delta.text),
      );
      if (request.signal.aborted) return;
      if (
        submission.replayClarificationId && submission.question.clarificationValue
        && result.status === "needs_clarification"
      ) {
        result = await sendChat({
          client_message_id: submission.replayClarificationId,
          conversation_id: result.conversation_id,
          clarification_id: result.clarification.id,
          value: submission.question.clarificationValue,
        }, request.signal, setStage, (run) => setActiveRunId(run.run_id),
        (delta) => setStreamedAnswer((current) => current ? `${current} ${delta.text}` : delta.text));
      }
      if (request.signal.aborted) return;
      setProblem("");
      const turn = { text: submission.text, question: submission.question, result };
      setTurns((previous) => [...previous, turn]);
      onActivity();
      if (!submission.replayClarificationId) {
        setQuestion("");
        setClarificationValue("");
      }
    } catch (error) {
      if (request.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) {
        onSessionExpired();
        return;
      }
      setProblem(errorText(error));
      if (error instanceof ApiError && error.status >= 500) onActivity();
      if (!(error instanceof ApiError) || error.status >= 500 || error.code === "RUN_IN_PROGRESS") {
        const retrySubmission = error instanceof ApiError && error.runId && error.code !== "RUN_IN_PROGRESS"
          ? {
              ...submission,
              message: { ...submission.message, client_message_id: crypto.randomUUID() },
              ...(submission.replayClarificationId
                ? { replayClarificationId: crypto.randomUUID() }
                : {}),
            }
          : submission;
        setRetry(retrySubmission);
      }
    } finally {
      controller.current = null;
      setPending(null);
      setActiveRunId(null);
      setStage(null);
      setStreamedAnswer("");
    }
  }

  async function stopRun() {
    const request = controller.current;
    if (!request || !activeRunId) return;
    try {
      const snapshot = await cancelChatRun(activeRunId);
      if (snapshot.status === "cancelled") {
        request.abort();
        setPending(null);
        setActiveRunId(null);
        setStage(null);
        setRetry(null);
        setProblem("Выполнение запроса остановлено.");
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        onSessionExpired();
        return;
      }
      setProblem(errorText(error));
    }
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const client_message_id = crypto.randomUUID();
    if (clarification && latestTurn) {
      const value = clarificationValue.trim();
      if (value) void submit({
        text: value,
        question: { text: latestTurn.question.text, clarificationValue: value },
        message: {
          client_message_id,
          conversation_id: latestTurn.result.conversation_id,
          clarification_id: clarification.id,
          value,
        },
      });
      return;
    }
    const text = question.trim();
    if (text) void submit({
      text,
      question: { text },
      message: {
        client_message_id,
        text,
        ...(date ? { as_of: date } : {}),
        ...(latest ? { conversation_id: latest.conversation_id } : {}),
      },
    });
  }

  function showSource(source: SourceSelection) {
    setSelection(source);
    if (window.matchMedia("(max-width: 850px)").matches) {
      document.getElementById("source-panel")?.scrollIntoView({ block: "start" });
    }
  }

  function repeatQuestion(source: ReplayQuestion, asOf: string) {
    void submit({
      text: source.text,
      question: source,
      message: { client_message_id: crypto.randomUUID(), text: source.text, as_of: asOf },
      replayClarificationId: crypto.randomUUID(),
    });
  }

  function startNewConversation() {
    if (controller.current) return;
    setTurns([]);
    setQuestion("");
    setDate("");
    setClarificationValue("");
    setSelection(null);
    setDismissed(null);
    setProblem("");
    setRetry(null);
  }

  function choosePrompt(value: string, asOf?: string) {
    setQuestion(value);
    setDate(asOf ?? "");
    setProblem("");
    setRetry(null);
    document.getElementById("question")?.focus();
  }

  return (
    <div className="workspace">
      <section className="chat-panel panel" aria-label="Чат по документам">
        <div className="chat-panel-heading">
          <div><span className="chat-kicker">ПОИСК И ОТВЕТЫ</span><h2>Диалог по документам</h2><p>Задайте вопрос — помощник покажет ответ и проверяемые источники.</p></div>
          <button type="button" className="secondary new-chat-button" onClick={startNewConversation} disabled={!!pending || turns.length === 0}>Новый диалог</button>
        </div>
        <div className="transcript" aria-live="polite">
          {turns.length === 0 && !pending && (
            <div className="empty-chat">
              <p>С чего начнём?</p>
              <span className="muted">Попробуйте один из примеров или сформулируйте свой вопрос.</span>
              <div className="prompt-suggestions" aria-label="Примеры вопросов">
                <button type="button" onClick={() => choosePrompt(EXAMPLE, "2026-11-15")}>Заполнить пример · подписант договора</button>
                <button type="button" onClick={() => choosePrompt("Какая редакция регламента действовала на 15 ноября 2026 года?", "2026-11-15")}>Проверить редакцию на дату</button>
                <button type="button" onClick={() => choosePrompt("Что делать при просрочке согласования?", "2026-11-15")}>Просрочка согласования · Р-28</button>
                <button type="button" onClick={() => choosePrompt("Какой срок передачи проекта в архив по регламенту Р-33, пункт 2.2?", "2026-11-15")}>Срок передачи в архив · Р-33</button>
                <button type="button" onClick={() => choosePrompt("Что нужно передать бухгалтерии для выставления счета по регламенту Р-25, пункт 2.4?", "2026-11-15")}>Документы для счета · Р-25</button>
                <button type="button" onClick={() => choosePrompt("Что указано в пункте 4.2 регламента Р-12 об агентском договоре?", "2026-11-15")}>Пункт регламента · Р-12</button>
              </div>
            </div>
          )}
          {turns.map(({ text, question: origin, result }) => (
            <article className="turn" key={result.run_id}>
              <p className="question-bubble">{text}</p>
              <Answer result={result} selectedId={selection?.id}
                showSource={(id) => showSource({ id, asOf: result.as_of, question: origin })} />
              {result.status !== "needs_clarification" && (
                <RunRating runId={result.run_id} onActivity={onActivity} onSessionExpired={onSessionExpired} />
              )}
            </article>
          ))}
          {pending && (
            <div className="turn">
              <p className="question-bubble">{pending.text}</p>
              {streamedAnswer ? (
                <>
                  <p className="muted" role="status">Проверенные части ответа</p>
                  <p className="answer-text" aria-live="polite">{streamedAnswer}</p>
                </>
              ) : (
                <p className="muted" role="status">{stage ? STAGES[stage] : "Отправляем запрос…"}</p>
              )}
            </div>
          )}
        </div>
        {problem && (
          <div className="chat-error" role="alert">
            <span>{problem}</span>
            {retry && <button type="button" className="secondary" onClick={() => void submit(retry)}>Повторить</button>}
          </div>
        )}
        <form className="composer" onSubmit={onSubmit}>
          {clarification ? (
            <>
              <label htmlFor="clarification-value">{clarification.field === "amount" ? "Сумма договора, ₽" : "Подразделение или процесс"}</label>
              <input
                id="clarification-value" value={clarificationValue} onChange={(event) => setClarificationValue(event.target.value)}
                placeholder={clarification.field === "amount" ? "Например, 5 млн" : "Например, Дирекция ИБ"}
                maxLength={500} required disabled={!!pending}
              />
              {!!clarification.suggested_values?.length && <div className="clarification-options" aria-label="Возможные варианты">
                {clarification.suggested_values.map((value) => <button key={value} type="button" className="secondary"
                  onClick={() => setClarificationValue(value)} disabled={!!pending}>{value}</button>)}
              </div>}
            </>
          ) : (
            <>
              <label htmlFor="question">Вопрос</label>
              <textarea
                id="question" value={question} onChange={(event) => setQuestion(event.target.value)}
                maxLength={4000} required disabled={!!pending}
                onKeyDown={(event) => {
                  if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && question.trim() && !pending) {
                    event.preventDefault();
                    event.currentTarget.form?.requestSubmit();
                  }
                }}
              />
              <div className="composer-hint"><span>Enter для новой строки · Ctrl/⌘ + Enter для отправки</span><span>{question.length}/4000</span></div>
            </>
          )}
          <div className="composer-actions">
            {!clarification && (
              <label className="date-control" htmlFor="date">
                Дата проверки <input id="date" type="date" value={date}
                  onChange={(event) => setDate(event.target.value)} disabled={!!pending} />
              </label>
            )}
            {clarification && !pending && (
              <button type="button" className="secondary" onClick={() => {
                setDismissed(latest?.run_id ?? null);
                setProblem("");
                setRetry(null);
              }}>Задать другой вопрос</button>
            )}
            {pending ? (
              <button type="button" className="secondary" onClick={() => void stopRun()}
                disabled={!activeRunId}>Остановить запрос</button>
            ) : (
              <button className="primary" type="submit">Отправить</button>
            )}
          </div>
        </form>
      </section>
      <SourcePanel
        key={selection?.id ?? "empty"}
        selection={selection}
        onSessionExpired={onSessionExpired}
        onRepeat={selection && !clarification ? (asOf) => repeatQuestion(selection.question, asOf) : undefined}
      />
    </div>
  );
}

function Answer({ result, selectedId, showSource }: {
  result: Result;
  selectedId?: string;
  showSource: (chunkId: string) => void;
}) {
  const conditions = result.applied_conditions;
  const answer = {
    insufficient_evidence: "Недостаточно доступных оснований для ответа.",
    conflicting_sources: "Есть конфликт источников. Сравните приведённые пункты и даты редакций.",
    search_only: "Найдены выдержки из документов.",
  };
  let text: string;
  if (result.status === "answered") text = result.answer.summary;
  else if (result.status === "needs_clarification") text = result.clarification.question;
  else text = answer[result.status];

  return (
    <div className="assistant-answer" data-status={result.status}>
      <p className="answer-text">{text}</p>
      {!!result.sub_results?.length && (
        <ol className="composite-results">
          {result.sub_results.map((part, index) => (
            <li key={`${index}-${part.question}`} data-status={part.status}>
              <strong>{part.question}</strong>
              <p>{part.summary || (part.status === "answered" && part.role
                ? `Договор подписывает ${part.role}.`
                : part.status === "needs_clarification"
                  ? "Для этой части требуется уточнение."
                  : part.status === "search_only"
                    ? "Найдены выдержки из документов, но подтверждённый ответ не сформирован."
                    : part.status === "conflicting_sources"
                      ? "Для этой части обнаружен конфликт источников."
                      : "Недостаточно подтверждённых оснований.")}</p>
              {!!part.citations.length && (
                <div className="citation-list">
                  {part.citations.map((citation) => (
                    <button key={citation.chunk_id} className="citation" type="button"
                      aria-pressed={selectedId === citation.chunk_id}
                      onClick={() => showSource(citation.chunk_id)}>
                      <span>{citation.document_number ?? citation.document_title}</span>
                      <span>{locatorLabel(citation.locator)}</span>
                    </button>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
      {result.escalated_for_review && (
        <p className="muted" role="status">Передали вопрос специалисту на проверку. Проверенный ответ появится после экспертного подтверждения.</p>
      )}
      <p className="answer-conditions">
        На {formatDate(result.as_of)}
        {conditions.legal_entity && " · " + conditions.legal_entity}
        {conditions.amount && " · " + formatRubles(conditions.amount)}
      </p>
      {!!result.citations.length && (
        <div className="citation-list">
          {result.citations.map((citation) => (
            <button
              key={citation.chunk_id}
              className="citation"
              type="button"
              aria-pressed={selectedId === citation.chunk_id}
              onClick={() => showSource(citation.chunk_id)}
            >
              <span>{citation.document_number ?? citation.document_title}</span>
              <span>{locatorLabel(citation.locator)}</span>
            </button>
          ))}
        </div>
      )}
      {result.status === "answered" && !!result.answer.decision_trace?.length && (
        <SignatoryTrace steps={result.answer.decision_trace} selectedId={selectedId} showSource={showSource} />
      )}
    </div>
  );
}
