import { useEffect, useState } from "react";
import { ApiError, errorText } from "../../../shared/api/http";
import {
  decideDuplicateCandidate,
  getDuplicateCandidates,
  type DuplicateCandidate,
  type DuplicateDecision,
} from "../api/duplicates";

export function DuplicateReviewWorkspace({ onSessionExpired }: { onSessionExpired: () => void }) {
  const [items, setItems] = useState<DuplicateCandidate[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    void getDuplicateCandidates(offset, 20, controller.signal).then((report) => {
      if (controller.signal.aborted) return;
      setItems(report.candidates);
      setHasMore(report.has_more);
      setSelectedId((current) => report.candidates.some((item) => item.candidate_id === current)
        ? current
        : report.candidates[0]?.candidate_id ?? null);
    }).catch((reason: unknown) => {
      if (controller.signal.aborted) return;
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired();
      else setError(errorText(reason));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [offset, refresh, onSessionExpired]);

  const selected = items.find((item) => item.candidate_id === selectedId) ?? null;
  const decide = async (decision: DuplicateDecision) => {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      await decideDuplicateCandidate(selected.candidate_id, decision, note);
      setNote("");
      setRefresh((value) => value + 1);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired();
      else setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  };

  return <section className="metadata-workspace panel" aria-labelledby="duplicate-title">
    <header className="metadata-heading"><div>
      <p className="eyebrow">Документы · provenance</p>
      <h2 id="duplicate-title">Совпадения содержимого</h2>
      <p className="muted">Совпадающий hash — сигнал для проверки. Записи и права доступа не объединяются автоматически.</p>
    </div></header>
    {error && <div className="metadata-error" role="alert"><p className="problem">{error}</p>
      <button type="button" className="secondary" onClick={() => setRefresh((value) => value + 1)}>Повторить</button>
    </div>}
    {loading ? <p className="metadata-empty muted" role="status">Загружаем совпадения…</p>
      : error ? null
      : items.length === 0 ? <p className="metadata-empty muted">В этой очереди пока нет совпадений.</p> : <div className="metadata-layout">
      <ul className="metadata-candidate-list" aria-label="Совпадения документов">
        {items.map((item) => <li key={item.candidate_id}>
          <button type="button" className="metadata-candidate-card" aria-pressed={selectedId === item.candidate_id}
            onClick={() => setSelectedId(item.candidate_id)}>
            <strong>{item.left.title}</strong><span>и {item.right.title}</span>
            <small>{new Date(item.detected_at).toLocaleString()}</small>
          </button>
        </li>)}
        <li className="metadata-pagination">
          <button type="button" className="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>Назад</button>
          <button type="button" className="secondary" disabled={!hasMore} onClick={() => setOffset(offset + 20)}>Далее</button>
        </li>
      </ul>
      {selected && <article className="metadata-detail">
        <h3>Проверка двух источников</h3>
        <p><strong>SHA-256:</strong> <code>{selected.source_sha256}</code></p>
        <div className="duplicate-pair">{[selected.left, selected.right].map((doc) => <section className="metadata-field" key={doc.version_id}>
          <h4>{doc.title}</h4><p>Документ: {doc.document_id} · редакция: {doc.version_id}</p>
          <p>Действует: {doc.effective_from}{doc.effective_to ? ` — ${doc.effective_to}` : " — без конечной даты"}</p>
          <p>Владелец: {doc.owner_id ?? "не указан"}</p>
          <p>Источник: {doc.source_system && doc.external_id ? `${doc.source_system} / ${doc.external_id}` : "внешний ID не указан"}</p>
          <p>Доступ: {doc.access_profiles.length ? doc.access_profiles.join(", ") : "нет выданных профилей"}</p>
        </section>)}</div>
        {selected.state === "pending" ? <>
          <label className="metadata-note">Комментарий проверки<textarea value={note} maxLength={1000} rows={3} onChange={(event) => setNote(event.target.value)} /></label>
          <div className="metadata-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => void decide("keep_separate")}>Оставить отдельными</button>
            <button type="button" className="primary" disabled={busy} onClick={() => void decide("same_content")}>Подтвердить совпадение</button>
          </div>
        </> : <p className="metadata-review-note muted">Проверено: {selected.state === "same_content" ? "содержимое совпадает" : "записи остаются отдельными"}{selected.decided_by ? ` · ${selected.decided_by}` : ""}{selected.decision_note ? ` · ${selected.decision_note}` : ""}</p>}
      </article>}
    </div>}
  </section>;
}
