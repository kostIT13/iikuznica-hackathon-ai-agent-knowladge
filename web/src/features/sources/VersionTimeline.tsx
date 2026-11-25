import { useId } from "react";
import type { DocumentVersion } from "../../shared/api/versions";
import { formatDate } from "./format";

const DAY_MS = 86_400_000;

function dayNumber(date: string): number {
  return Date.parse(date + "T00:00:00Z") / DAY_MS;
}

export function versionsOn(versions: DocumentVersion[], date: string): DocumentVersion[] {
  return versions.filter(({ effective_from, effective_to }) =>
    effective_from <= date && (effective_to === null || date < effective_to));
}

export function VersionTimeline({ versions, answerDate, date, matches, onDateChange, onRepeat }: {
  versions: DocumentVersion[];
  answerDate: string;
  date: string;
  matches: DocumentVersion[];
  onDateChange: (date: string) => void;
  onRepeat?: (date: string) => void;
}) {
  const sliderId = useId();
  const boundaries = [...new Set(versions.flatMap(({ effective_from, effective_to }) =>
    effective_to === null ? [effective_from] : [effective_from, effective_to]))].sort();
  const limits = [...boundaries, answerDate].sort();
  const min = dayNumber(limits[0]);
  const max = dayNumber(limits[limits.length - 1]);
  const selectedDate = formatDate(date);
  const status = matches.length === 0
    ? "На эту дату нет доступной редакции"
    : matches.length === 1
      ? "Редакция на выбранную дату — " + matches[0].version_id
      : "На эту дату доступны несколько редакций";

  return (
    <section className="version-timeline" aria-label="Таймлайн редакций">
      <label htmlFor={sliderId}>Дата на таймлайне <strong>{selectedDate}</strong></label>
      <input
        id={sliderId} type="range" min={min} max={max} step={1}
        value={dayNumber(date)} aria-valuetext={selectedDate} disabled={min === max}
        onChange={(event) => onDateChange(
          new Date(event.target.valueAsNumber * DAY_MS).toISOString().slice(0, 10),
        )}
      />
      <div className="timeline-boundaries" role="group" aria-label="Границы периодов">
        {boundaries.map((boundary) => (
          <button key={boundary} type="button" className="secondary"
            aria-pressed={date === boundary} onClick={() => onDateChange(boundary)}>
            {formatDate(boundary)}
          </button>
        ))}
      </div>
      <p role="status" className="muted">{status}</p>
      <button type="button" className="secondary" disabled={!onRepeat} onClick={() => onRepeat?.(date)}>
        Повторить вопрос на эту дату
      </button>
    </section>
  );
}
